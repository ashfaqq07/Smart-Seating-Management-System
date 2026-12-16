"""
Database module for SmartSeat using SQLite3 with robust foreign keys,
non-destructive additive migrations, and idempotent initial seeding.
"""
import json
import os
import sqlite3
from datetime import datetime, timezone
from .config import Config


def get_db_connection(db_path: str = None) -> sqlite3.Connection:
    path = db_path or Config.DATABASE_PATH
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    conn = sqlite3.connect(path, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 15000;")
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def _ensure_columns(conn: sqlite3.Connection, table_name: str, columns: dict[str, str]):
    existing_cols = {
        row["name"]
        for row in conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    }
    for col_name, col_def in columns.items():
        if col_name not in existing_cols:
            conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}")


def init_db(db_path: str = None):
    conn = get_db_connection(db_path)
    cursor = conn.cursor()

    cursor.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id TEXT PRIMARY KEY,
        email TEXT UNIQUE NOT NULL,
        name TEXT NOT NULL,
        password_hash TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'Examinations Officer',
        department TEXT DEFAULT 'Office of Academic Affairs',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS students (
        id TEXT PRIMARY KEY,
        reg_no TEXT UNIQUE NOT NULL,
        name TEXT NOT NULL,
        department TEXT NOT NULL,
        section TEXT NOT NULL,
        semester INTEGER NOT NULL DEFAULT 1,
        email TEXT,
        phone TEXT,
        dob TEXT,
        address TEXT,
        status TEXT NOT NULL DEFAULT 'Active',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS examinations (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        code TEXT NOT NULL,
        subject TEXT,
        date TEXT NOT NULL,
        start_time TEXT NOT NULL,
        end_time TEXT NOT NULL,
        duration TEXT,
        department TEXT NOT NULL,
        semester INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'scheduled',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS halls (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        building TEXT,
        location TEXT,
        rows INTEGER NOT NULL,
        cols INTEGER NOT NULL,
        capacity INTEGER NOT NULL,
        blocked_seats TEXT NOT NULL DEFAULT '[]',
        status TEXT NOT NULL DEFAULT 'Active',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );

    CREATE TABLE IF NOT EXISTS seating_arrangements (
        id TEXT PRIMARY KEY,
        exam_id TEXT NOT NULL,
        hall_id TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'complete',
        total_seats INTEGER NOT NULL,
        allocated_count INTEGER NOT NULL,
        awaiting_count INTEGER NOT NULL,
        blocked_count INTEGER NOT NULL,
        conflict_count INTEGER NOT NULL,
        completion_pct REAL NOT NULL DEFAULT 100.0,
        engine_used TEXT NOT NULL,
        execution_time_ms REAL NOT NULL,
        allocations_json TEXT NOT NULL,
        unassigned_json TEXT NOT NULL,
        is_saved INTEGER NOT NULL DEFAULT 1,
        saved_at TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (exam_id) REFERENCES examinations (id) ON DELETE CASCADE,
        FOREIGN KEY (hall_id) REFERENCES halls (id) ON DELETE CASCADE
    );

    CREATE TABLE IF NOT EXISTS app_settings (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );
    """)

    # Non-destructive additive migrations for existing SQLite databases
    _ensure_columns(conn, "students", {
        "phone": "TEXT",
        "dob": "TEXT",
        "address": "TEXT",
        "status": "TEXT NOT NULL DEFAULT 'Active'",
    })
    _ensure_columns(conn, "examinations", {
        "subject": "TEXT",
        "duration": "TEXT",
    })
    _ensure_columns(conn, "halls", {
        "location": "TEXT",
        "status": "TEXT NOT NULL DEFAULT 'Active'",
    })
    _ensure_columns(conn, "seating_arrangements", {
        "completion_pct": "REAL NOT NULL DEFAULT 100.0",
        "is_saved": "INTEGER NOT NULL DEFAULT 1",
        "saved_at": "TEXT",
    })

    conn.commit()
    conn.close()


def seed_default_data(db_path: str = None, preferred_engine: str = "auto"):
    """
    Idempotently seeds initial students, examinations, halls, and an initial
    verified arrangement ONLY when all three core tables are empty.
    Never overwrites or deletes existing SQLite records.
    """
    conn = get_db_connection(db_path)
    try:
        students_count = conn.execute("SELECT COUNT(*) FROM students").fetchone()[0]
        exams_count = conn.execute("SELECT COUNT(*) FROM examinations").fetchone()[0]
        halls_count = conn.execute("SELECT COUNT(*) FROM halls").fetchone()[0]

        conn.execute(
            "INSERT OR IGNORE INTO app_settings (key, value) VALUES (?, ?)",
            ("preferred_engine", preferred_engine or "auto"),
        )

        if students_count > 0 or exams_count > 0 or halls_count > 0:
            conn.commit()
            return False

        from .seed_data import SEED_STUDENTS, SEED_EXAMS, SEED_HALLS, normalize_department
        from .algorithms.engine import allocate_seating

        for s in SEED_STUDENTS:
            conn.execute(
                """INSERT OR IGNORE INTO students
                   (id, reg_no, name, department, section, semester, email, phone, dob, address, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    s["id"],
                    s["reg_no"].strip().upper(),
                    s["name"].strip(),
                    normalize_department(s["department"]),
                    s["section"].strip().upper(),
                    int(s["semester"]),
                    s.get("email"),
                    s.get("phone"),
                    s.get("dob"),
                    s.get("address"),
                    s.get("status", "Active"),
                ),
            )

        for e in SEED_EXAMS:
            conn.execute(
                """INSERT OR IGNORE INTO examinations
                   (id, name, code, subject, date, start_time, end_time, duration, department, semester, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    e["id"],
                    e["name"].strip(),
                    e["code"].strip().upper(),
                    e.get("subject"),
                    e["date"].strip(),
                    e["start_time"].strip(),
                    e["end_time"].strip(),
                    e.get("duration"),
                    normalize_department(e["department"]),
                    int(e["semester"]),
                    e.get("status", "scheduled"),
                ),
            )

        for h in SEED_HALLS:
            rows = int(h["rows"])
            cols = int(h["cols"])
            conn.execute(
                """INSERT OR IGNORE INTO halls
                   (id, name, building, location, rows, cols, capacity, blocked_seats, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    h["id"],
                    h["name"].strip(),
                    h.get("building", ""),
                    h.get("location", ""),
                    rows,
                    cols,
                    rows * cols,
                    json.dumps(h.get("blocked_seats", [])),
                    h.get("status", "Active"),
                ),
            )

        # Generate a genuine initial seating arrangement for exam-1 in hall-a
        arr_count = conn.execute("SELECT COUNT(*) FROM seating_arrangements").fetchone()[0]
        if arr_count == 0 and SEED_EXAMS and SEED_HALLS:
            first_exam = SEED_EXAMS[0]
            first_hall = SEED_HALLS[0]
            eligible = [
                s for s in SEED_STUDENTS
                if normalize_department(s["department"]) == normalize_department(first_exam["department"])
                and int(s["semester"]) == int(first_exam["semester"])
            ]
            if eligible:
                res = allocate_seating(
                    rows=first_hall["rows"],
                    cols=first_hall["cols"],
                    blocked_seats=first_hall.get("blocked_seats", []),
                    students=eligible,
                    preferred_engine="auto",
                    strict=False,
                )
                total_eligible = res["allocated_count"] + res["awaiting_count"]
                completion_pct = round((res["allocated_count"] / total_eligible) * 100, 1) if total_eligible > 0 else 100.0
                now_iso = datetime.now(timezone.utc).isoformat()
                conn.execute(
                    """INSERT OR IGNORE INTO seating_arrangements
                       (id, exam_id, hall_id, status, total_seats, allocated_count, awaiting_count,
                        blocked_count, conflict_count, completion_pct, engine_used, execution_time_ms,
                        allocations_json, unassigned_json, is_saved, saved_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        "arr-cse301-hall-a",
                        first_exam["id"],
                        first_hall["id"],
                        res["status"],
                        res["total_seats"],
                        res["allocated_count"],
                        res["awaiting_count"],
                        len(first_hall.get("blocked_seats", [])),
                        res["conflict_count"],
                        completion_pct,
                        res["engine_used"],
                        res["execution_time_ms"],
                        json.dumps(res["allocations"]),
                        json.dumps(res["unassigned_students"]),
                        1,
                        now_iso,
                    ),
                )

        conn.commit()
        return True
    finally:
        conn.close()
