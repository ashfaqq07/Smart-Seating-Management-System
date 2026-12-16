"""
Pure-Python stdlib JSON bridge for SmartSeat API operations.
Allows Express (server.ts) to invoke the exact SQLite models, validators,
CSV parser, and C/Python allocation engines without requiring Flask.
"""
from datetime import datetime, timezone
import json
import os
import re
import shutil
import sys
from urllib.parse import unquote

from .algorithms.c_engine import DEFAULT_BIN_PATH
from .algorithms.engine import VALID_ENGINE_MODES, allocate_seating, get_engine_diagnostics
from .config import Config
from .csv_io import parse_students_csv
from .database import init_db, seed_default_data
from .models import (
    ExaminationModel,
    HallModel,
    SeatingArrangementModel,
    SettingsModel,
    StudentModel,
    UserModel,
)
from .seed_data import normalize_department
from .validation import (
    validate_and_recompute_allocations,
    validate_examination_payload,
    validate_hall_payload,
    validate_student_payload,
)

EMAIL_REGEX = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


def _ok(data=None, message=None, status=200, extra=None):
    payload = {"success": True, "data": data}
    if message:
        payload["message"] = message
    resp = {"status": status, "payload": payload}
    if extra:
        resp.update(extra)
    return resp


def _err(message: str, status=400, details=None):
    payload = {"success": False, "error": message}
    if details is not None:
        payload["details"] = details
    return {"status": status, "payload": payload}


def _check_hall_reservation(hall_id: str, current_exam_id: str):
    all_arrangements = SeatingArrangementModel.get_all()
    for arr in all_arrangements:
        if (
            arr.get("hall_id") == hall_id
            and arr.get("exam_id") != current_exam_id
            and arr.get("is_saved", True)
        ):
            other_exam = ExaminationModel.get_by_id(arr.get("exam_id"))
            hall = HallModel.get_by_id(hall_id)
            hall_name = hall["name"] if hall else "This hall"
            exam_name = other_exam["name"] if other_exam else "another examination"
            exam_code = other_exam["code"] if other_exam else arr.get("exam_id")
            return {
                "is_reserved": True,
                "error": (
                    f"{hall_name} is already reserved for {exam_name} ({exam_code}). "
                    "Choose another hall or clear the saved arrangement for that examination first."
                ),
            }
    return {"is_reserved": False}


def _build_engine_payload(preferred_engine: str) -> dict:
    bin_path = getattr(Config, "C_ENGINE_PATH", DEFAULT_BIN_PATH)
    diag = get_engine_diagnostics(preferred_engine=preferred_engine, binary_path=bin_path)
    compiler_found = bool(shutil.which("gcc") or shutil.which("clang"))

    if diag["effective_engine"] == "c_engine":
        label = "C Engine (Compiled GCC)"
    elif diag["effective_engine"] == "unavailable":
        label = "C Engine (Binary Unavailable)"
    else:
        label = "Python Greedy Fallback"

    return {
        **diag,
        "compiler_found": compiler_found,
        "active_engine_label": label,
        "algorithm_name": diag["algorithm"],
        "constraints_enforced": [
            "Orthogonal Section Separation",
            "Blocked Desk Exclusion",
            "Complete vs Partial Classification",
            "Hall Capacity Enforcement",
        ],
    }


def dispatch_request(req: dict) -> dict:
    action = req.get("action")
    if action == "init":
        db_path = getattr(Config, "DATABASE_PATH", None)
        init_db(db_path)
        if not getattr(Config, "TESTING", False):
            seed_default_data(
                db_path,
                preferred_engine=getattr(Config, "PREFERRED_ENGINE", "auto"),
            )
        return _ok({"initialized": True})

    method = (req.get("method") or "GET").upper()
    raw_path = (req.get("path") or "").split("?")[0].rstrip("/")
    data = req.get("body") if isinstance(req.get("body"), dict) else {}
    user_id = req.get("user_id")

    # Health check
    if method == "GET" and raw_path == "/api/health":
        return {
            "status": 200,
            "payload": {"status": "ok", "service": "SmartSeat Backend", "version": "2.4.0"},
        }

    # --- Auth routes ---
    if raw_path == "/api/auth/register" and method == "POST":
        name = (data.get("name") or "").strip()
        email = (data.get("email") or "").strip().lower()
        password = data.get("password") or ""
        confirm_password = data.get("confirm_password") or ""

        if not name:
            return _err("Full name is required", 400)
        if not email:
            return _err("Email address is required", 400)
        if not re.match(EMAIL_REGEX, email):
            return _err("Please enter a valid email address", 400)
        if not password:
            return _err("Password is required", 400)
        if len(password) < 6:
            return _err("Password must be at least 6 characters", 400)
        if password != confirm_password:
            return _err("Passwords do not match", 400)

        if UserModel.get_by_email(email):
            return _err("An account with this email address already exists", 409)

        created_user = UserModel.create({
            "name": name,
            "email": email,
            "password": password,
            "role": data.get("role", "Examinations Officer"),
            "department": data.get("department", "Office of Academic Affairs"),
        })
        return _ok(created_user, "Account created successfully", 201)

    if raw_path == "/api/auth/login" and method == "POST":
        email = (data.get("email") or "").strip().lower()
        password = data.get("password") or ""
        if not email or not password:
            return _err("Email and password are required", 400)

        user = UserModel.get_by_email(email)
        if not user or not UserModel.verify_password(user["password_hash"], password):
            return _err("Invalid email or password", 401)

        user_data = dict(user)
        user_data.pop("password_hash", None)
        return _ok(
            {"user": user_data},
            "Logged in successfully",
            200,
            extra={"set_session_user_id": user_data["id"]},
        )

    if raw_path == "/api/auth/me" and method == "GET":
        if not user_id:
            return _err("Not authenticated", 401)
        user = UserModel.get_by_id(user_id)
        if not user:
            return _err("User not found", 404)
        user.pop("password_hash", None)
        return _ok(user)

    if raw_path == "/api/auth/logout" and method == "POST":
        return _ok(None, "Logged out successfully", 200, extra={"clear_session": True})

    # --- Reports ---
    if raw_path == "/api/reports/summary" and method == "GET":
        students = StudentModel.get_all()
        exams = ExaminationModel.get_all()
        halls = HallModel.get_all()
        arrangements = SeatingArrangementModel.get_all()
        saved_arrangements = [a for a in arrangements if a.get("is_saved", True)]
        total_allocated = sum(a.get("allocated_count", 0) for a in arrangements)
        total_conflicts = sum(a.get("conflict_count", 0) for a in arrangements)
        return _ok({
            "total_students": len(students),
            "scheduled_examinations": len(exams),
            "examination_halls": len(halls),
            "allocated_seats": total_allocated,
            "seating_conflicts": total_conflicts,
            "saved_arrangements": len(saved_arrangements),
        })

    # --- Students ---
    if raw_path == "/api/students":
        if method == "GET":
            return _ok(StudentModel.get_all())
        if method == "POST":
            valid, err = validate_student_payload(data)
            if not valid:
                return _err(err, 400)
            if StudentModel.get_by_reg_no(data["reg_no"]):
                return _err(f"Student with registration number {data['reg_no']} already exists", 409)
            return _ok(StudentModel.create(data), "Student created", 201)

    if raw_path == "/api/students/import-csv" and method == "POST":
        csv_content = data.get("csv", "")
        if not csv_content:
            return _err("No CSV content provided", 400)
        parsed, errors = parse_students_csv(csv_content)
        imported = 0
        skipped = 0
        for s in parsed:
            if StudentModel.get_by_reg_no(s["reg_no"]):
                skipped += 1
                errors.append(f"Reg No {s['reg_no']} already exists.")
            else:
                StudentModel.create(s)
                imported += 1
        return _ok({"imported": imported, "skipped": skipped, "errors": errors}, "CSV import processed")

    if raw_path.startswith("/api/students/"):
        student_id = unquote(raw_path[len("/api/students/"):])
        if method == "GET":
            student = StudentModel.get_by_id(student_id)
            return _ok(student) if student else _err("Student not found", 404)
        if method == "PUT":
            valid, err = validate_student_payload(data, is_update=True)
            if not valid:
                return _err(err, 400)
            if "reg_no" in data:
                existing = StudentModel.get_by_reg_no(data["reg_no"])
                if existing and existing["id"] != student_id:
                    return _err(f"Registration number {data['reg_no']} is already assigned", 409)
            updated = StudentModel.update(student_id, data)
            return _ok(updated, "Student updated") if updated else _err("Student not found", 404)
        if method == "DELETE":
            deleted = StudentModel.delete(student_id)
            return _ok(None, "Student deleted") if deleted else _err("Student not found", 404)

    # --- Examinations ---
    if raw_path == "/api/examinations":
        if method == "GET":
            return _ok(ExaminationModel.get_all())
        if method == "POST":
            valid, err = validate_examination_payload(data)
            if not valid:
                return _err(err, 400)
            return _ok(ExaminationModel.create(data), "Examination created", 201)

    if raw_path.startswith("/api/examinations/"):
        exam_id = unquote(raw_path[len("/api/examinations/"):])
        if method == "GET":
            exam = ExaminationModel.get_by_id(exam_id)
            return _ok(exam) if exam else _err("Examination not found", 404)
        if method == "PUT":
            valid, err = validate_examination_payload(data, is_update=True)
            if not valid:
                return _err(err, 400)
            updated = ExaminationModel.update(exam_id, data)
            return _ok(updated, "Examination updated") if updated else _err("Examination not found", 404)
        if method == "DELETE":
            deleted = ExaminationModel.delete(exam_id)
            return _ok(None, "Examination deleted") if deleted else _err("Examination not found", 404)

    # --- Halls ---
    if raw_path == "/api/halls":
        if method == "GET":
            return _ok(HallModel.get_all())
        if method == "POST":
            valid, err = validate_hall_payload(data)
            if not valid:
                return _err(err, 400)
            return _ok(HallModel.create(data), "Hall created", 201)

    if raw_path.startswith("/api/halls/"):
        hall_id = unquote(raw_path[len("/api/halls/"):])
        if method == "GET":
            hall = HallModel.get_by_id(hall_id)
            return _ok(hall) if hall else _err("Hall not found", 404)
        if method == "PUT":
            valid, err = validate_hall_payload(data, is_update=True)
            if not valid:
                return _err(err, 400)
            updated = HallModel.update(hall_id, data)
            return _ok(updated, "Hall updated") if updated else _err("Hall not found", 404)
        if method == "DELETE":
            deleted = HallModel.delete(hall_id)
            return _ok(None, "Hall deleted") if deleted else _err("Hall not found", 404)

    # --- Engine ---
    if raw_path == "/api/engine/status" and method == "GET":
        default_mode = getattr(Config, "PREFERRED_ENGINE", "auto")
        preferred = SettingsModel.get("preferred_engine", default_mode)
        return _ok(_build_engine_payload(preferred))

    if raw_path == "/api/engine/preference" and method in ("POST", "PUT"):
        preferred = data.get("preferred_engine")
        if preferred not in VALID_ENGINE_MODES:
            return _err(
                f"Invalid preferred_engine '{preferred}'. Must be one of: {', '.join(VALID_ENGINE_MODES)}",
                400,
            )
        SettingsModel.set("preferred_engine", preferred)
        return _ok(_build_engine_payload(preferred), f"Engine mode set to {preferred}")

    # --- Seating ---
    if raw_path == "/api/seating/arrangements" and method == "GET":
        return _ok(SeatingArrangementModel.get_all())

    if raw_path.startswith("/api/seating/arrangement/"):
        exam_id = unquote(raw_path[len("/api/seating/arrangement/"):])
        if method == "GET":
            arr = SeatingArrangementModel.get_by_exam(exam_id)
            return _ok(arr) if arr else _err("No seating arrangement found for this examination", 404)
        if method == "DELETE":
            deleted = SeatingArrangementModel.delete(exam_id)
            return _ok(None, "Seating arrangement deleted") if deleted else _err("Arrangement not found", 404)

    if raw_path == "/api/seating/generate" and method == "POST":
        exam_id = data.get("exam_id")
        hall_id = data.get("hall_id")
        default_mode = SettingsModel.get("preferred_engine", getattr(Config, "PREFERRED_ENGINE", "auto"))
        preferred_engine = data.get("preferred_engine") or default_mode
        if preferred_engine not in VALID_ENGINE_MODES:
            return _err(
                f"Invalid preferred_engine '{preferred_engine}'. Must be one of: {', '.join(VALID_ENGINE_MODES)}",
                400,
            )
        if not exam_id or not hall_id:
            return _err("Both exam_id and hall_id are required", 400)

        exam = ExaminationModel.get_by_id(exam_id)
        if not exam:
            return _err("Examination not found", 404)
        hall = HallModel.get_by_id(hall_id)
        if not hall:
            return _err("Hall not found", 404)

        reservation = _check_hall_reservation(hall_id, exam_id)
        if reservation["is_reserved"]:
            return _err(reservation["error"], 409)

        all_students = StudentModel.get_all()
        exam_dept = normalize_department(exam["department"])
        eligible = [
            s for s in all_students
            if normalize_department(s["department"]) == exam_dept
            and (not exam.get("semester") or int(s["semester"]) == int(exam["semester"]))
        ]
        if not eligible:
            return _err(
                f"No eligible examinees found for {exam['department']} Semester {exam.get('semester', '')}",
                400,
            )

        bin_path = getattr(Config, "C_ENGINE_PATH", DEFAULT_BIN_PATH)
        try:
            result = allocate_seating(
                rows=hall["rows"],
                cols=hall["cols"],
                blocked_seats=hall["blocked_seats"],
                students=eligible,
                preferred_engine=preferred_engine,
                strict=(preferred_engine == "c_engine"),
                binary_path=bin_path,
            )
        except RuntimeError as exc:
            return _err(f"C Engine execution failed: {exc}", 500)

        valid, err, normalized_allocs, recomputed_conflicts = validate_and_recompute_allocations(
            result.get("allocations", {}), hall
        )
        if not valid:
            return _err(f"Allocation validation failed: {err}", 500)

        auto_save = bool(data.get("auto_save", False))
        saved_payload = {
            "exam_id": exam_id,
            "hall_id": hall_id,
            "status": result["status"],
            "total_seats": result["total_seats"],
            "allocated_count": len(normalized_allocs),
            "awaiting_count": result["awaiting_count"],
            "blocked_count": len(hall["blocked_seats"]),
            "conflict_count": recomputed_conflicts,
            "engine_used": result["engine_used"],
            "execution_time_ms": result["execution_time_ms"],
            "allocations": normalized_allocs,
            "unassigned_students": result["unassigned_students"],
            "is_saved": auto_save,
            "saved_at": datetime.now(timezone.utc).isoformat() if auto_save else None,
        }
        saved = SeatingArrangementModel.save(saved_payload)
        saved["requested_engine"] = result.get("requested_engine", preferred_engine)
        saved["effective_engine"] = result.get("effective_engine")
        saved["fallback_used"] = bool(result.get("fallback_used", False))
        if result.get("fallback_reason"):
            saved["fallback_reason"] = result["fallback_reason"]
        return _ok(saved, "Seating arrangement generated successfully")

    if raw_path == "/api/seating/save" and method == "POST":
        exam_id = data.get("exam_id")
        arrangement = data.get("arrangement") or data
        if not exam_id:
            return _err("exam_id is required", 400)
        exam = ExaminationModel.get_by_id(exam_id)
        if not exam:
            return _err("Examination not found", 404)
        hall_id = arrangement.get("hall_id")
        if not hall_id:
            return _err("hall_id is required in arrangement", 400)
        hall = HallModel.get_by_id(hall_id)
        if not hall:
            return _err("Hall not found", 404)

        reservation = _check_hall_reservation(hall_id, exam_id)
        if reservation["is_reserved"]:
            return _err(reservation["error"], 409)

        raw_allocations = arrangement.get("allocations", {})
        valid, err, normalized_allocs, recomputed_conflicts = validate_and_recompute_allocations(
            raw_allocations, hall
        )
        if not valid:
            return _err(err, 400)

        unassigned = arrangement.get("unassigned_students", [])
        allocated_count = len(normalized_allocs)
        awaiting_count = len(unassigned) if isinstance(unassigned, list) else int(arrangement.get("awaiting_count", 0))
        status = "complete" if awaiting_count == 0 else "partial"

        saved = SeatingArrangementModel.save({
            "exam_id": exam_id,
            "hall_id": hall_id,
            "status": status,
            "total_seats": hall["rows"] * hall["cols"],
            "allocated_count": allocated_count,
            "awaiting_count": awaiting_count,
            "blocked_count": len(hall["blocked_seats"]),
            "conflict_count": recomputed_conflicts,
            "engine_used": arrangement.get("engine_used", "Python Greedy Fallback"),
            "execution_time_ms": arrangement.get("execution_time_ms", 0.0),
            "allocations": normalized_allocs,
            "unassigned_students": unassigned,
            "is_saved": True,
            "saved_at": datetime.now(timezone.utc).isoformat(),
        })
        return _ok(saved, "Seating arrangement saved successfully and hall reserved")

    if raw_path == "/api/seating/move-swap" and method == "POST":
        exam_id = data.get("exam_id")
        from_key = (data.get("from_seat_key") or "").strip().upper()
        to_key = (data.get("to_seat_key") or "").strip().upper()
        if not exam_id or not from_key or not to_key:
            return _err("exam_id, from_seat_key, and to_seat_key are required", 400)
        if from_key == to_key:
            return _err("Source and target seats must be different", 400)

        arr = SeatingArrangementModel.get_by_exam(exam_id)
        if not arr:
            return _err("No seating arrangement found for this examination", 404)
        hall = HallModel.get_by_id(arr["hall_id"])
        if not hall:
            return _err("Hall not found", 404)

        rows, cols = int(hall["rows"]), int(hall["cols"])
        blocked = set(hall.get("blocked_seats") or [])
        m_to = re.match(r"^R(\d+)-C(\d+)$", to_key)
        if not m_to:
            return _err(f"Invalid target seat coordinate: {to_key}", 400)
        tr, tc = int(m_to.group(1)), int(m_to.group(2))
        if tr < 1 or tr > rows or tc < 1 or tc > cols:
            return _err(f"Target seat {to_key} is outside hall bounds ({rows}x{cols})", 400)
        if to_key in blocked:
            return _err(f"Target seat {to_key} is blocked and cannot be occupied", 400)

        allocs = dict(arr.get("allocations", {}))
        source_alloc = allocs.get(from_key)
        if not source_alloc:
            return _err(f"No student assigned at source seat {from_key}", 404)

        target_alloc = allocs.get(to_key)
        student_moved_name = source_alloc.get("student_name") or source_alloc.get("name") or source_alloc.get("reg_no")
        student_target_name = None

        m_from = re.match(r"^R(\d+)-C(\d+)$", from_key)
        fr, fc = (int(m_from.group(1)), int(m_from.group(2))) if m_from else (source_alloc["row"], source_alloc["col"])

        if target_alloc:
            action = "swapped"
            student_target_name = target_alloc.get("student_name") or target_alloc.get("name") or target_alloc.get("reg_no")
            allocs[to_key] = {**source_alloc, "seat_id": to_key, "row": tr, "col": tc}
            allocs[from_key] = {**target_alloc, "seat_id": from_key, "row": fr, "col": fc}
        else:
            action = "moved"
            del allocs[from_key]
            allocs[to_key] = {**source_alloc, "seat_id": to_key, "row": tr, "col": tc}

        valid, err, normalized_allocs, recomputed_conflicts = validate_and_recompute_allocations(allocs, hall)
        if not valid:
            return _err(err, 400)

        saved = SeatingArrangementModel.save({
            **arr,
            "allocations": normalized_allocs,
            "allocated_count": len(normalized_allocs),
            "conflict_count": recomputed_conflicts,
            "is_saved": arr.get("is_saved", False),
            "saved_at": arr.get("saved_at"),
        })
        return _ok({
            "action": action,
            "studentMoved": student_moved_name,
            "studentTarget": student_target_name,
            "arrangement": saved,
        }, f"Student {action} successfully")

    if raw_path == "/api/seating/save-reset" and method == "POST":
        exam_id = data.get("exam_id")
        if not exam_id:
            return _err("exam_id is required", 400)
        SeatingArrangementModel.delete(exam_id)
        return _ok(None, "Seating arrangement reset and hall reservation released")

    return _err(f"Endpoint not found: {method} {raw_path}", 404)


def main():
    raw = sys.stdin.read()
    req = json.loads(raw) if raw.strip() else {}
    resp = dispatch_request(req)
    sys.stdout.write(json.dumps(resp))


if __name__ == "__main__":
    main()
