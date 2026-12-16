import unittest
import os
import tempfile
import json

try:
    from backend.app import create_app
    from backend.config import Config
    FLASK_AVAILABLE = True
except ImportError:
    FLASK_AVAILABLE = False

class TestApiEndpoints(unittest.TestCase):
    def setUp(self):
        if not FLASK_AVAILABLE:
            self.skipTest("Flask is not installed in the test container; run pip install -r backend/requirements.txt")
        self.temp_db = tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False)
        self.temp_db.close()

        class TestConfig(Config):
            TESTING = True
            DATABASE_PATH = self.temp_db.name

        self.app = create_app(TestConfig)
        self.client = self.app.test_client()

    def tearDown(self):
        if os.path.exists(self.temp_db.name):
            os.remove(self.temp_db.name)

    def test_health(self):
        res = self.client.get("/api/health")
        self.assertEqual(res.status_code, 200)

    def test_student_crud(self):
        # Create
        res = self.client.post("/api/students", json={
            "reg_no": "2024CS001",
            "name": "Aarav Sharma",
            "department": "Computer Science",
            "section": "A",
            "semester": 4
        })
        self.assertEqual(res.status_code, 201)
        data = res.get_json()["data"]
        student_id = data["id"]

        # Read
        res2 = self.client.get(f"/api/students/{student_id}")
        self.assertEqual(res2.status_code, 200)

        # Update
        res3 = self.client.put(f"/api/students/{student_id}", json={"name": "Aarav S."})
        self.assertEqual(res3.status_code, 200)

        # Delete
        res4 = self.client.delete(f"/api/students/{student_id}")
        self.assertEqual(res4.status_code, 200)

    def test_hall_creation(self):
        res = self.client.post("/api/halls", json={
            "name": "Hall 101",
            "building": "Engineering Block",
            "rows": 6,
            "cols": 8,
            "blocked_seats": ["R1-C1"]
        })
        self.assertEqual(res.status_code, 201)
        hall = res.get_json()["data"]
        self.assertEqual(hall["capacity"], 48)

    def test_exam_creation(self):
        res = self.client.post("/api/examinations", json={
            "name": "Algorithms",
            "code": "CS401",
            "date": "2026-10-25",
            "start_time": "09:30",
            "end_time": "12:30",
            "department": "Computer Science",
            "semester": 4
        })
        self.assertEqual(res.status_code, 201)

    def test_auth_flow(self):
        reg_res = self.client.post("/api/auth/register", json={
            "name": "Exam Officer",
            "email": "officer@smartseat.edu",
            "password": "password123",
            "confirm_password": "password123"
        })
        self.assertEqual(reg_res.status_code, 201)

        login_res = self.client.post("/api/auth/login", json={
            "email": "officer@smartseat.edu",
            "password": "password123"
        })
        self.assertEqual(login_res.status_code, 200)

        me_res = self.client.get("/api/auth/me")
        self.assertEqual(me_res.status_code, 200)
        self.assertEqual(me_res.get_json()["data"]["email"], "officer@smartseat.edu")

        self.client.post("/api/auth/logout")
        me_after = self.client.get("/api/auth/me")
        self.assertEqual(me_after.status_code, 401)

    def test_engine_preference_and_status(self):
        pref_res = self.client.post("/api/engine/preference", json={"preferred_engine": "python_fallback"})
        self.assertEqual(pref_res.status_code, 200)
        self.assertEqual(pref_res.get_json()["data"]["preferred_engine"], "python_fallback")

        status_res = self.client.get("/api/engine/status")
        self.assertEqual(status_res.status_code, 200)
        self.assertEqual(status_res.get_json()["data"]["effective_engine"], "python_fallback")

        bad_res = self.client.post("/api/engine/preference", json={"preferred_engine": "invalid_mode"})
        self.assertEqual(bad_res.status_code, 400)

    def test_seating_end_to_end_and_reports(self):
        self.client.post("/api/students", json={
            "reg_no": "2024CS001", "name": "Aarav", "department": "Computer Science", "section": "A", "semester": 4
        })
        self.client.post("/api/students", json={
            "reg_no": "2024CS002", "name": "Diya", "department": "Computer Science", "section": "B", "semester": 4
        })
        hall_res = self.client.post("/api/halls", json={
            "name": "Hall Z", "building": "Main", "rows": 2, "cols": 3, "blocked_seats": ["R2-C3"]
        })
        hall_id = hall_res.get_json()["data"]["id"]

        exam_res = self.client.post("/api/examinations", json={
            "name": "Data Structures", "code": "CS201", "date": "2026-11-01",
            "start_time": "09:30 AM", "end_time": "12:30 PM",
            "department": "Computer Science", "semester": 4
        })
        exam_id = exam_res.get_json()["data"]["id"]

        gen_res = self.client.post("/api/seating/generate", json={
            "exam_id": exam_id, "hall_id": hall_id, "preferred_engine": "auto", "auto_save": False
        })
        self.assertEqual(gen_res.status_code, 200)
        arr = gen_res.get_json()["data"]
        self.assertEqual(arr["allocated_count"], 2)
        self.assertFalse(arr["is_saved"])

        # Move first occupied seat to R2-C2
        seat_keys = list(arr["allocations"].keys())
        move_res = self.client.post("/api/seating/move-swap", json={
            "exam_id": exam_id, "from_seat_key": seat_keys[0], "to_seat_key": "R2-C2"
        })
        self.assertEqual(move_res.status_code, 200)
        moved_arr = move_res.get_json()["data"]["arrangement"]
        self.assertIn("R2-C2", moved_arr["allocations"])

        # Save arrangement & reserve hall
        save_res = self.client.post("/api/seating/save", json={
            "exam_id": exam_id, "arrangement": moved_arr
        })
        self.assertEqual(save_res.status_code, 200)
        self.assertTrue(save_res.get_json()["data"]["is_saved"])

        # Reports summary & delete
        rep_res = self.client.get("/api/reports/summary")
        self.assertEqual(rep_res.status_code, 200)
        self.assertEqual(rep_res.get_json()["data"]["saved_arrangements"], 1)

        del_res = self.client.delete(f"/api/seating/arrangement/{exam_id}")
        self.assertEqual(del_res.status_code, 200)


if __name__ == "__main__":
    unittest.main()
