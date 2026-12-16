import os
import sqlite3
import tempfile
import unittest

from backend.algorithms.c_engine import is_c_engine_compiled, run_c_engine_detailed
from backend.algorithms.engine import allocate_seating, get_engine_diagnostics
from backend.csv_io import parse_students_csv
from backend.database import init_db, seed_default_data
from backend.models import (
    ExaminationModel,
    HallModel,
    SeatingArrangementModel,
    SettingsModel,
    StudentModel,
)
from backend.seed_data import SEED_STUDENTS, normalize_department
from backend.validation import (
    validate_and_recompute_allocations,
    validate_examination_payload,
)


class TestEngineDispatchAndCExecution(unittest.TestCase):
    def test_compiled_c_engine_executes_with_long_dept_and_special_chars(self):
        self.assertTrue(
            is_c_engine_compiled(),
            "Compiled C binary must be present (run build_c.sh on Linux or build_c.bat on Windows)",
        )
        students = [
            {
                "id": "s1",
                "reg_no": "2024CS001",
                "name": 'Aarav "Ace", Sharma',
                "department": "Computer Science & Engineering (Artificial Intelligence & Machine Learning)",
                "section": "A",
                "semester": 4,
            },
            {
                "id": "s2",
                "reg_no": "2024CS002",
                "name": "Diya, Nair",
                "department": "Computer Science & Engineering (Artificial Intelligence & Machine Learning)",
                "section": "B",
                "semester": 4,
            },
            {
                "id": "s3",
                "reg_no": "2024CS003",
                "name": "Kabir Verma",
                "department": "Computer Science & Engineering (Artificial Intelligence & Machine Learning)",
                "section": "A",
                "semester": 4,
            },
        ]
        res = allocate_seating(
            rows=2,
            cols=3,
            blocked_seats=["R1-C1"],
            students=students,
            preferred_engine="c_engine",
            strict=True,
        )
        self.assertEqual(res["effective_engine"], "c_engine")
        self.assertFalse(res["fallback_used"])
        self.assertEqual(res["allocated_count"], 3)
        self.assertEqual(res["awaiting_count"], 0)
        self.assertNotIn("R1-C1", res["allocations"])

        names = {a["student_name"] for a in res["allocations"].values()}
        self.assertIn('Aarav "Ace", Sharma', names)
        self.assertIn("Diya, Nair", names)
        for alloc in res["allocations"].values():
            self.assertIn("student_name", alloc)
            self.assertIn("conflict_reason", alloc)

    def test_c_engine_handles_188_seed_students(self):
        self.assertTrue(is_c_engine_compiled())
        res, err = run_c_engine_detailed(
            rows=15,
            cols=14,
            blocked_seats=["R1-C1", "R15-C14"],
            students=SEED_STUDENTS,
        )
        self.assertIsNone(err)
        self.assertIsNotNone(res)
        self.assertEqual(res["effective_engine"], "c_engine")
        self.assertEqual(res["allocated_count"], len(SEED_STUDENTS))
        self.assertEqual(res["awaiting_count"], 0)

    def test_python_fallback_mode_executes_explicitly(self):
        res = allocate_seating(
            rows=2,
            cols=2,
            blocked_seats=[],
            students=SEED_STUDENTS[:4],
            preferred_engine="python_fallback",
            strict=True,
        )
        self.assertEqual(res["requested_engine"], "python_fallback")
        self.assertEqual(res["effective_engine"], "python_fallback")
        self.assertFalse(res["fallback_used"])
        self.assertEqual(res["allocated_count"], 4)

    def test_auto_mode_falls_back_when_binary_missing(self):
        res = allocate_seating(
            rows=2,
            cols=2,
            blocked_seats=[],
            students=SEED_STUDENTS[:4],
            preferred_engine="auto",
            strict=True,
            binary_path="/tmp/nonexistent_smartseat_engine_binary",
        )
        self.assertEqual(res["requested_engine"], "auto")
        self.assertEqual(res["effective_engine"], "python_fallback")
        self.assertTrue(res["fallback_used"])
        self.assertTrue(res.get("fallback_reason"))
        self.assertEqual(res["allocated_count"], 4)

    def test_strict_c_engine_raises_when_binary_missing(self):
        with self.assertRaises(RuntimeError):
            allocate_seating(
                rows=2,
                cols=2,
                blocked_seats=[],
                students=SEED_STUDENTS[:4],
                preferred_engine="c_engine",
                strict=True,
                binary_path="/tmp/nonexistent_smartseat_engine_binary",
            )

    def test_engine_diagnostics_modes(self):
        diag_strict_missing = get_engine_diagnostics(
            preferred_engine="c_engine",
            binary_path="/tmp/nonexistent_smartseat_engine_binary",
        )
        self.assertFalse(diag_strict_missing["ready"])
        self.assertEqual(diag_strict_missing["effective_engine"], "unavailable")

        diag_auto_missing = get_engine_diagnostics(
            preferred_engine="auto",
            binary_path="/tmp/nonexistent_smartseat_engine_binary",
        )
        self.assertTrue(diag_auto_missing["ready"])
        self.assertEqual(diag_auto_missing["effective_engine"], "python_fallback")


class TestSQLiteMigrationsSeedingAndModels(unittest.TestCase):
    def setUp(self):
        fd, self.db_path = tempfile.mkstemp(suffix=".sqlite")
        os.close(fd)

    def tearDown(self):
        if os.path.exists(self.db_path):
            os.remove(self.db_path)

    def test_additive_migration_preserves_existing_rows(self):
        conn = sqlite3.connect(self.db_path)
        conn.executescript(
            """
            CREATE TABLE students (
                id TEXT PRIMARY KEY,
                reg_no TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                department TEXT NOT NULL,
                section TEXT NOT NULL,
                semester INTEGER NOT NULL DEFAULT 1,
                email TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE examinations (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                code TEXT NOT NULL,
                date TEXT NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                department TEXT NOT NULL,
                semester INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'scheduled',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE halls (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                building TEXT,
                rows INTEGER NOT NULL,
                cols INTEGER NOT NULL,
                capacity INTEGER NOT NULL,
                blocked_seats TEXT NOT NULL DEFAULT '[]',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE seating_arrangements (
                id TEXT PRIMARY KEY,
                exam_id TEXT NOT NULL,
                hall_id TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'complete',
                total_seats INTEGER NOT NULL,
                allocated_count INTEGER NOT NULL,
                awaiting_count INTEGER NOT NULL,
                blocked_count INTEGER NOT NULL,
                conflict_count INTEGER NOT NULL,
                engine_used TEXT NOT NULL,
                execution_time_ms REAL NOT NULL,
                allocations_json TEXT NOT NULL,
                unassigned_json TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            INSERT INTO students (id, reg_no, name, department, section, semester, email)
            VALUES ('legacy-1', '2024CS999', 'Legacy Student', 'Computer Science', 'A', 4, 'legacy@uni.edu');
            """
        )
        conn.commit()
        conn.close()

        init_db(self.db_path)
        seeded = seed_default_data(self.db_path)
        self.assertFalse(seeded, "Non-empty DB must not be overwritten by default seed data")

        students = StudentModel.get_all(self.db_path)
        self.assertEqual(len(students), 1)
        self.assertEqual(students[0]["id"], "legacy-1")
        self.assertEqual(students[0]["status"], "Active")

    def test_idempotent_seeding_and_crud_persistence(self):
        init_db(self.db_path)
        self.assertTrue(seed_default_data(self.db_path))
        self.assertFalse(seed_default_data(self.db_path))

        students = StudentModel.get_all(self.db_path)
        exams = ExaminationModel.get_all(self.db_path)
        halls = HallModel.get_all(self.db_path)
        arrangements = SeatingArrangementModel.get_all(self.db_path)

        self.assertEqual(len(students), len(SEED_STUDENTS))
        self.assertEqual(len(exams), 8)
        self.assertEqual(len(halls), 6)
        self.assertEqual(len(arrangements), 1)
        self.assertTrue(arrangements[0]["is_saved"])

        # Settings persistence
        SettingsModel.set("preferred_engine", "python_fallback", self.db_path)
        self.assertEqual(SettingsModel.get("preferred_engine", db_path=self.db_path), "python_fallback")

        # Hall resize prunes out-of-bounds blocked seats
        created_hall = HallModel.create(
            {
                "name": "Temp Hall",
                "building": "Test Block",
                "rows": 4,
                "cols": 4,
                "blocked_seats": ["R1-C1", "R4-C4", "R9-C9"],
            },
            self.db_path,
        )
        self.assertEqual(created_hall["blocked_seats"], ["R1-C1", "R4-C4"])
        resized_hall = HallModel.update(created_hall["id"], {"rows": 2, "cols": 2}, self.db_path)
        self.assertEqual(resized_hall["capacity"], 4)
        self.assertEqual(resized_hall["blocked_seats"], ["R1-C1"])

        # Arrangement persistence & deletion
        saved = SeatingArrangementModel.save(
            {
                "exam_id": exams[1]["id"],
                "hall_id": created_hall["id"],
                "status": "complete",
                "total_seats": 4,
                "allocated_count": 2,
                "awaiting_count": 0,
                "blocked_count": 1,
                "conflict_count": 0,
                "engine_used": "c_engine",
                "execution_time_ms": 1.2,
                "allocations": {},
                "unassigned_students": [],
                "is_saved": True,
            },
            self.db_path,
        )
        self.assertEqual(saved["exam_id"], exams[1]["id"])
        fetched = SeatingArrangementModel.get_by_exam(exams[1]["id"], self.db_path)
        self.assertIsNotNone(fetched)
        self.assertTrue(SeatingArrangementModel.delete(exams[1]["id"], self.db_path))
        self.assertIsNone(SeatingArrangementModel.get_by_exam(exams[1]["id"], self.db_path))

    def test_validation_and_csv_import_helpers(self):
        ok, _ = validate_examination_payload(
            {
                "name": "Systems",
                "code": "CS501",
                "date": "2026-06-01",
                "start_time": "09:30 AM",
                "end_time": "12:30 PM",
            }
        )
        self.assertTrue(ok)

        ok_bad, err_bad = validate_examination_payload(
            {
                "name": "Systems",
                "code": "CS501",
                "date": "2026-06-01",
                "start_time": "02:00 PM",
                "end_time": "10:00 AM",
            }
        )
        self.assertFalse(ok_bad)
        self.assertIn("End time", err_bad)

        hall = {"name": "Mini Hall", "rows": 2, "cols": 2, "blocked_seats": ["R2-C2"]}
        valid, err, norm, conflicts = validate_and_recompute_allocations(
            {
                "R1-C1": {"student_id": "s1", "reg_no": "2024CS001", "student_name": "A", "department": "CSE", "section": "A", "semester": 4},
                "R1-C2": {"student_id": "s2", "reg_no": "2024CS002", "student_name": "B", "department": "CSE", "section": "A", "semester": 4},
            },
            hall,
        )
        self.assertTrue(valid, err)
        self.assertEqual(conflicts, 2)
        self.assertTrue(norm["R1-C1"]["is_conflict"])

        valid_blk, err_blk, _, _ = validate_and_recompute_allocations(
            {"R2-C2": {"student_id": "s1", "section": "A"}},
            hall,
        )
        self.assertFalse(valid_blk)
        self.assertIn("blocked", err_blk)

        csv_text = "reg_no,name,department,section,semester,email\n2024EE001,Rohan Das,EEE,B,4,rohan@uni.edu\n"
        parsed, errors = parse_students_csv(csv_text)
        self.assertEqual(errors, [])
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]["email"], "rohan@uni.edu")
        self.assertEqual(parsed[0]["department"], normalize_department("EEE"))


class TestBridgeEndpoints(unittest.TestCase):
    def setUp(self):
        from backend.config import Config
        self._orig_db = Config.DATABASE_PATH
        fd, self.db_path = tempfile.mkstemp(suffix=".sqlite")
        os.close(fd)
        Config.DATABASE_PATH = self.db_path

    def tearDown(self):
        from backend.config import Config
        Config.DATABASE_PATH = self._orig_db
        for suffix in ("", "-wal", "-shm"):
            p = self.db_path + suffix
            if os.path.exists(p):
                os.remove(p)

    def test_bridge_full_flow(self):
        from backend.bridge import dispatch_request

        # Init & seed
        init_res = dispatch_request({"action": "init"})
        self.assertEqual(init_res["status"], 200)

        # Unauthenticated /api/auth/me -> 401
        me_unauth = dispatch_request({"method": "GET", "path": "/api/auth/me"})
        self.assertEqual(me_unauth["status"], 401)

        # Register + Login + Me
        reg = dispatch_request({
            "method": "POST",
            "path": "/api/auth/register",
            "body": {
                "name": "Bridge Admin",
                "email": "admin@smartseat.edu",
                "password": "password123",
                "confirm_password": "password123",
            },
        })
        self.assertEqual(reg["status"], 201)

        login = dispatch_request({
            "method": "POST",
            "path": "/api/auth/login",
            "body": {"email": "admin@smartseat.edu", "password": "password123"},
        })
        self.assertEqual(login["status"], 200)
        uid = login.get("set_session_user_id")
        self.assertTrue(uid)

        me_auth = dispatch_request({"method": "GET", "path": "/api/auth/me", "user_id": uid})
        self.assertEqual(me_auth["status"], 200)
        self.assertEqual(me_auth["payload"]["data"]["email"], "admin@smartseat.edu")

        # Seeded summary & engine status
        summary = dispatch_request({"method": "GET", "path": "/api/reports/summary"})
        self.assertEqual(summary["status"], 200)
        self.assertEqual(summary["payload"]["data"]["total_students"], len(SEED_STUDENTS))

        eng = dispatch_request({"method": "GET", "path": "/api/engine/status"})
        self.assertEqual(eng["status"], 200)
        self.assertEqual(eng["payload"]["data"]["effective_engine"], "c_engine")

        # Generate + save + delete on exam-2 in hall-b
        gen = dispatch_request({
            "method": "POST",
            "path": "/api/seating/generate",
            "body": {"exam_id": "exam-2", "hall_id": "hall-b", "preferred_engine": "auto"},
        })
        self.assertEqual(gen["status"], 200)
        arr = gen["payload"]["data"]
        self.assertGreater(arr["allocated_count"], 0)


if __name__ == "__main__":
    unittest.main()
