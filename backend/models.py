"""
Data models and database access methods for SmartSeat.
"""
import hashlib
import hmac
import json
import os
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from .database import get_db_connection
from .seed_data import normalize_department


class SettingsModel:
    @staticmethod
    def get(key: str, default: Optional[str] = None, db_path: str = None) -> Optional[str]:
        conn = get_db_connection(db_path)
        try:
            row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
            return row["value"] if row else default
        finally:
            conn.close()

    @staticmethod
    def set(key: str, value: str, db_path: str = None):
        conn = get_db_connection(db_path)
        try:
            conn.execute(
                """INSERT INTO app_settings (key, value) VALUES (?, ?)
                   ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                (key, value),
            )
            conn.commit()
        finally:
            conn.close()


class UserModel:
    @staticmethod
    def hash_password(password: str) -> str:
        salt = os.urandom(16).hex()
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), 100000)
        return f"{salt}${dk.hex()}"

    @staticmethod
    def verify_password(stored_hash: str, password: str) -> bool:
        try:
            salt, hash_hex = stored_hash.split("$")
            dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), 100000)
            return hmac.compare_digest(dk.hex(), hash_hex)
        except Exception:
            return False

    @staticmethod
    def get_by_email(email: str, db_path: str = None) -> Optional[Dict[str, Any]]:
        conn = get_db_connection(db_path)
        try:
            row = conn.execute("SELECT * FROM users WHERE LOWER(email) = LOWER(?)", (email.strip(),)).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    @staticmethod
    def get_by_id(user_id: str, db_path: str = None) -> Optional[Dict[str, Any]]:
        conn = get_db_connection(db_path)
        try:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    @staticmethod
    def create(data: Dict[str, Any], db_path: str = None) -> Dict[str, Any]:
        conn = get_db_connection(db_path)
        user_id = data.get("id") or str(uuid.uuid4())
        hashed = UserModel.hash_password(data["password"])
        role = data.get("role", "Examinations Officer")
        department = data.get("department", "Office of Academic Affairs")
        try:
            conn.execute(
                """INSERT INTO users (id, email, name, password_hash, role, department)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (user_id, data["email"].strip().lower(), data["name"].strip(), hashed, role, department),
            )
            conn.commit()
        finally:
            conn.close()
        user = UserModel.get_by_id(user_id, db_path)
        if user:
            user.pop("password_hash", None)
        return user


class StudentModel:
    @staticmethod
    def get_all(db_path: str = None) -> List[Dict[str, Any]]:
        conn = get_db_connection(db_path)
        try:
            rows = conn.execute("SELECT * FROM students ORDER BY reg_no ASC").fetchall()
            students = [dict(r) for r in rows]
        finally:
            conn.close()

        arrangements = SeatingArrangementModel.get_all(db_path)
        allocated_ids = set()
        for arr in arrangements:
            for alloc in arr.get("allocations", {}).values():
                if alloc.get("student_id"):
                    allocated_ids.add(alloc["student_id"])

        for s in students:
            s["allocated"] = s["id"] in allocated_ids
            if not s.get("status"):
                s["status"] = "Active"
        return students

    @staticmethod
    def get_by_id(student_id: str, db_path: str = None) -> Optional[Dict[str, Any]]:
        conn = get_db_connection(db_path)
        try:
            row = conn.execute("SELECT * FROM students WHERE id = ?", (student_id,)).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    @staticmethod
    def get_by_reg_no(reg_no: str, db_path: str = None) -> Optional[Dict[str, Any]]:
        conn = get_db_connection(db_path)
        try:
            row = conn.execute("SELECT * FROM students WHERE UPPER(reg_no) = UPPER(?)", (reg_no.strip(),)).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    @staticmethod
    def create(data: Dict[str, Any], db_path: str = None) -> Dict[str, Any]:
        conn = get_db_connection(db_path)
        student_id = data.get("id") or str(uuid.uuid4())
        try:
            conn.execute(
                """INSERT INTO students (id, reg_no, name, department, section, semester, email, phone, dob, address, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    student_id,
                    data["reg_no"].strip().upper(),
                    data["name"].strip(),
                    normalize_department(data["department"]),
                    data["section"].strip().upper(),
                    int(data.get("semester", 1)),
                    data.get("email"),
                    data.get("phone"),
                    data.get("dob"),
                    data.get("address"),
                    data.get("status", "Active"),
                ),
            )
            conn.commit()
        finally:
            conn.close()
        return StudentModel.get_by_id(student_id, db_path)

    @staticmethod
    def update(student_id: str, data: Dict[str, Any], db_path: str = None) -> Optional[Dict[str, Any]]:
        reg_no = data["reg_no"].strip().upper() if data.get("reg_no") is not None else None
        name = data["name"].strip() if data.get("name") is not None else None
        dept = normalize_department(data["department"]) if data.get("department") is not None else None
        section = data["section"].strip().upper() if data.get("section") is not None else None
        semester = int(data["semester"]) if data.get("semester") is not None else None

        conn = get_db_connection(db_path)
        try:
            conn.execute(
                """UPDATE students
                   SET reg_no = COALESCE(?, reg_no),
                       name = COALESCE(?, name),
                       department = COALESCE(?, department),
                       section = COALESCE(?, section),
                       semester = COALESCE(?, semester),
                       email = COALESCE(?, email),
                       phone = COALESCE(?, phone),
                       dob = COALESCE(?, dob),
                       address = COALESCE(?, address),
                       status = COALESCE(?, status)
                   WHERE id = ?""",
                (
                    reg_no,
                    name,
                    dept,
                    section,
                    semester,
                    data.get("email"),
                    data.get("phone"),
                    data.get("dob"),
                    data.get("address"),
                    data.get("status"),
                    student_id,
                ),
            )
            conn.commit()
        finally:
            conn.close()
        return StudentModel.get_by_id(student_id, db_path)

    @staticmethod
    def delete(student_id: str, db_path: str = None) -> bool:
        conn = get_db_connection(db_path)
        try:
            cur = conn.execute("DELETE FROM students WHERE id = ?", (student_id,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()


class ExaminationModel:
    @staticmethod
    def get_all(db_path: str = None) -> List[Dict[str, Any]]:
        conn = get_db_connection(db_path)
        try:
            rows = conn.execute("SELECT * FROM examinations ORDER BY date ASC, start_time ASC").fetchall()
            exams = [dict(r) for r in rows]
            student_rows = conn.execute("SELECT department, semester FROM students").fetchall()
            hall_rows = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM halls").fetchall()}
            arr_rows = conn.execute("SELECT exam_id, hall_id, is_saved FROM seating_arrangements").fetchall()
        finally:
            conn.close()

        arr_by_exam = {}
        for a in arr_rows:
            arr_by_exam[a["exam_id"]] = dict(a)

        for exam in exams:
            exam_dept = normalize_department(exam.get("department", ""))
            exam_sem = exam.get("semester")
            eligible_count = sum(
                1 for s in student_rows
                if normalize_department(s["department"]) == exam_dept
                and (not exam_sem or s["semester"] == exam_sem)
            )
            exam["eligible_count"] = eligible_count
            arr = arr_by_exam.get(exam["id"])
            if arr:
                hall_name = hall_rows.get(arr["hall_id"], "Hall")
                exam["has_arrangement"] = True
                exam["reserved_hall_id"] = arr["hall_id"] if arr["is_saved"] else None
                exam["allocated_halls"] = f"1 hall ({hall_name})" if arr["is_saved"] else f"Draft ({hall_name})"
            else:
                exam["has_arrangement"] = False
                exam["reserved_hall_id"] = None
                exam["allocated_halls"] = None
        return exams

    @staticmethod
    def get_by_id(exam_id: str, db_path: str = None) -> Optional[Dict[str, Any]]:
        conn = get_db_connection(db_path)
        try:
            row = conn.execute("SELECT * FROM examinations WHERE id = ?", (exam_id,)).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    @staticmethod
    def create(data: Dict[str, Any], db_path: str = None) -> Dict[str, Any]:
        conn = get_db_connection(db_path)
        exam_id = data.get("id") or str(uuid.uuid4())
        try:
            conn.execute(
                """INSERT INTO examinations
                   (id, name, code, subject, date, start_time, end_time, duration, department, semester, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    exam_id,
                    data["name"].strip(),
                    data["code"].strip().upper(),
                    data.get("subject"),
                    data["date"].strip(),
                    data["start_time"].strip(),
                    data["end_time"].strip(),
                    data.get("duration"),
                    normalize_department(data["department"]),
                    int(data.get("semester", 1)),
                    data.get("status", "scheduled"),
                ),
            )
            conn.commit()
        finally:
            conn.close()
        return ExaminationModel.get_by_id(exam_id, db_path)

    @staticmethod
    def update(exam_id: str, data: Dict[str, Any], db_path: str = None) -> Optional[Dict[str, Any]]:
        name = data["name"].strip() if data.get("name") is not None else None
        code = data["code"].strip().upper() if data.get("code") is not None else None
        dept = normalize_department(data["department"]) if data.get("department") is not None else None
        semester = int(data["semester"]) if data.get("semester") is not None else None

        conn = get_db_connection(db_path)
        try:
            conn.execute(
                """UPDATE examinations
                   SET name = COALESCE(?, name),
                       code = COALESCE(?, code),
                       subject = COALESCE(?, subject),
                       date = COALESCE(?, date),
                       start_time = COALESCE(?, start_time),
                       end_time = COALESCE(?, end_time),
                       duration = COALESCE(?, duration),
                       department = COALESCE(?, department),
                       semester = COALESCE(?, semester),
                       status = COALESCE(?, status)
                   WHERE id = ?""",
                (
                    name,
                    code,
                    data.get("subject"),
                    data.get("date"),
                    data.get("start_time"),
                    data.get("end_time"),
                    data.get("duration"),
                    dept,
                    semester,
                    data.get("status"),
                    exam_id,
                ),
            )
            conn.commit()
        finally:
            conn.close()
        return ExaminationModel.get_by_id(exam_id, db_path)

    @staticmethod
    def delete(exam_id: str, db_path: str = None) -> bool:
        conn = get_db_connection(db_path)
        try:
            cur = conn.execute("DELETE FROM examinations WHERE id = ?", (exam_id,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()


def _prune_blocked_seats(blocked: List[str], rows: int, cols: int) -> List[str]:
    valid = []
    seen = set()
    for seat in blocked or []:
        m = re.match(r"^R(\d+)-C(\d+)$", str(seat).strip())
        if m:
            r, c = int(m.group(1)), int(m.group(2))
            if 1 <= r <= rows and 1 <= c <= cols:
                key = f"R{r}-C{c}"
                if key not in seen:
                    seen.add(key)
                    valid.append(key)
    return valid


class HallModel:
    @staticmethod
    def get_all(db_path: str = None) -> List[Dict[str, Any]]:
        conn = get_db_connection(db_path)
        try:
            rows = conn.execute("SELECT * FROM halls ORDER BY name ASC").fetchall()
            exams_by_id = {
                r["id"]: dict(r)
                for r in conn.execute("SELECT id, name, code FROM examinations").fetchall()
            }
            arr_rows = conn.execute(
                "SELECT hall_id, exam_id, allocated_count, is_saved FROM seating_arrangements ORDER BY created_at DESC"
            ).fetchall()
        finally:
            conn.close()

        arr_by_hall = {}
        for a in arr_rows:
            if a["hall_id"] not in arr_by_hall:
                arr_by_hall[a["hall_id"]] = dict(a)

        result = []
        for r in rows:
            d = dict(r)
            d["blocked_seats"] = json.loads(d.get("blocked_seats", "[]"))
            if not d.get("status"):
                d["status"] = "Active"
            arr = arr_by_hall.get(d["id"])
            if arr:
                d["allocated_count"] = arr["allocated_count"]
                if arr["is_saved"]:
                    exam = exams_by_id.get(arr["exam_id"], {})
                    d["reserved_for_exam_id"] = arr["exam_id"]
                    d["reserved_for_exam_name"] = exam.get("name", "Scheduled Examination")
                    d["reserved_for_exam_code"] = exam.get("code", arr["exam_id"])
            else:
                d["allocated_count"] = 0
            result.append(d)
        return result

    @staticmethod
    def get_by_id(hall_id: str, db_path: str = None) -> Optional[Dict[str, Any]]:
        conn = get_db_connection(db_path)
        try:
            row = conn.execute("SELECT * FROM halls WHERE id = ?", (hall_id,)).fetchone()
            if not row:
                return None
            d = dict(row)
            d["blocked_seats"] = json.loads(d.get("blocked_seats", "[]"))
            if not d.get("status"):
                d["status"] = "Active"
            return d
        finally:
            conn.close()

    @staticmethod
    def create(data: Dict[str, Any], db_path: str = None) -> Dict[str, Any]:
        conn = get_db_connection(db_path)
        hall_id = data.get("id") or str(uuid.uuid4())
        rows = int(data["rows"])
        cols = int(data["cols"])
        blocked = json.dumps(_prune_blocked_seats(data.get("blocked_seats", []), rows, cols))
        try:
            conn.execute(
                """INSERT INTO halls (id, name, building, location, rows, cols, capacity, blocked_seats, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    hall_id,
                    data["name"].strip(),
                    data.get("building", ""),
                    data.get("location", ""),
                    rows,
                    cols,
                    rows * cols,
                    blocked,
                    data.get("status", "Active"),
                ),
            )
            conn.commit()
        finally:
            conn.close()
        return HallModel.get_by_id(hall_id, db_path)

    @staticmethod
    def update(hall_id: str, data: Dict[str, Any], db_path: str = None) -> Optional[Dict[str, Any]]:
        current = HallModel.get_by_id(hall_id, db_path)
        if not current:
            return None

        rows = int(data.get("rows", current["rows"]))
        cols = int(data.get("cols", current["cols"]))
        raw_blocked = data.get("blocked_seats", current["blocked_seats"])
        blocked = json.dumps(_prune_blocked_seats(raw_blocked, rows, cols))

        name = data["name"].strip() if data.get("name") is not None else None
        conn = get_db_connection(db_path)
        try:
            conn.execute(
                """UPDATE halls
                   SET name = COALESCE(?, name),
                       building = COALESCE(?, building),
                       location = COALESCE(?, location),
                       rows = ?,
                       cols = ?,
                       capacity = ?,
                       blocked_seats = ?,
                       status = COALESCE(?, status)
                   WHERE id = ?""",
                (
                    name,
                    data.get("building"),
                    data.get("location"),
                    rows,
                    cols,
                    rows * cols,
                    blocked,
                    data.get("status"),
                    hall_id,
                ),
            )
            conn.commit()
        finally:
            conn.close()
        return HallModel.get_by_id(hall_id, db_path)

    @staticmethod
    def delete(hall_id: str, db_path: str = None) -> bool:
        conn = get_db_connection(db_path)
        try:
            cur = conn.execute("DELETE FROM halls WHERE id = ?", (hall_id,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()


class SeatingArrangementModel:
    @staticmethod
    def _deserialize(row, exams_by_id=None, halls_by_id=None) -> Dict[str, Any]:
        d = dict(row)
        d["allocations"] = json.loads(d.get("allocations_json", "{}"))
        d["unassigned_students"] = json.loads(d.get("unassigned_json", "[]"))
        d["is_saved"] = bool(d.get("is_saved", 1))
        total_eligible = d.get("allocated_count", 0) + d.get("awaiting_count", 0)
        if d.get("completion_pct") is None:
            d["completion_pct"] = round((d["allocated_count"] / total_eligible) * 100, 1) if total_eligible > 0 else 100.0
        if exams_by_id is not None:
            d["exam_name"] = exams_by_id.get(d["exam_id"], {}).get("name", d.get("exam_name", ""))
        if halls_by_id is not None:
            d["hall_name"] = halls_by_id.get(d["hall_id"], {}).get("name", d.get("hall_name", ""))
        d.pop("allocations_json", None)
        d.pop("unassigned_json", None)
        return d

    @staticmethod
    def get_by_exam(exam_id: str, db_path: str = None) -> Optional[Dict[str, Any]]:
        conn = get_db_connection(db_path)
        try:
            row = conn.execute(
                "SELECT * FROM seating_arrangements WHERE exam_id = ? ORDER BY created_at DESC LIMIT 1",
                (exam_id,),
            ).fetchone()
            if not row:
                return None
            exams_by_id = {
                r["id"]: dict(r)
                for r in conn.execute("SELECT id, name FROM examinations WHERE id = ?", (exam_id,)).fetchall()
            }
            halls_by_id = {
                r["id"]: dict(r)
                for r in conn.execute("SELECT id, name FROM halls WHERE id = ?", (row["hall_id"],)).fetchall()
            }
            return SeatingArrangementModel._deserialize(row, exams_by_id, halls_by_id)
        finally:
            conn.close()

    @staticmethod
    def get_all(db_path: str = None) -> List[Dict[str, Any]]:
        conn = get_db_connection(db_path)
        try:
            rows = conn.execute("SELECT * FROM seating_arrangements ORDER BY created_at DESC").fetchall()
            exams_by_id = {
                r["id"]: dict(r)
                for r in conn.execute("SELECT id, name FROM examinations").fetchall()
            }
            halls_by_id = {
                r["id"]: dict(r)
                for r in conn.execute("SELECT id, name FROM halls").fetchall()
            }
            return [SeatingArrangementModel._deserialize(r, exams_by_id, halls_by_id) for r in rows]
        finally:
            conn.close()

    @staticmethod
    def save(data: Dict[str, Any], db_path: str = None) -> Dict[str, Any]:
        conn = get_db_connection(db_path)
        arr_id = data.get("id") or str(uuid.uuid4())
        allocated_count = int(data["allocated_count"])
        awaiting_count = int(data["awaiting_count"])
        total_eligible = allocated_count + awaiting_count
        completion_pct = data.get("completion_pct")
        if completion_pct is None:
            completion_pct = round((allocated_count / total_eligible) * 100, 1) if total_eligible > 0 else 100.0
        is_saved = 1 if data.get("is_saved", True) else 0
        saved_at = data.get("saved_at")
        if is_saved and not saved_at:
            saved_at = datetime.now(timezone.utc).isoformat()

        try:
            conn.execute("DELETE FROM seating_arrangements WHERE exam_id = ?", (data["exam_id"],))
            conn.execute(
                """INSERT INTO seating_arrangements
                   (id, exam_id, hall_id, status, total_seats, allocated_count, awaiting_count,
                    blocked_count, conflict_count, completion_pct, engine_used, execution_time_ms,
                    allocations_json, unassigned_json, is_saved, saved_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    arr_id,
                    data["exam_id"],
                    data["hall_id"],
                    data["status"],
                    int(data["total_seats"]),
                    allocated_count,
                    awaiting_count,
                    int(data.get("blocked_count", 0)),
                    int(data.get("conflict_count", 0)),
                    float(completion_pct),
                    data.get("engine_used", "Python Greedy Fallback"),
                    float(data.get("execution_time_ms", 0.0)),
                    json.dumps(data.get("allocations", {})),
                    json.dumps(data.get("unassigned_students", [])),
                    is_saved,
                    saved_at,
                ),
            )
            conn.commit()
        finally:
            conn.close()
        return SeatingArrangementModel.get_by_exam(data["exam_id"], db_path)

    @staticmethod
    def delete(exam_id: str, db_path: str = None) -> bool:
        conn = get_db_connection(db_path)
        try:
            cur = conn.execute("DELETE FROM seating_arrangements WHERE exam_id = ?", (exam_id,))
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()
