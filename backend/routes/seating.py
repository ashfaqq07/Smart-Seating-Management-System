import re
from datetime import datetime, timezone
from flask import Blueprint, request, current_app
from ..models import (
    ExaminationModel,
    HallModel,
    StudentModel,
    SeatingArrangementModel,
    SettingsModel,
)
from ..algorithms.engine import allocate_seating, VALID_ENGINE_MODES
from ..algorithms.c_engine import DEFAULT_BIN_PATH
from ..seed_data import normalize_department
from ..validation import validate_and_recompute_allocations
from ..api_utils import success_response, error_response

seating_bp = Blueprint("seating", __name__)


def check_hall_reservation(hall_id: str, current_exam_id: str):
    """Checks if a hall is already reserved by a saved arrangement for a different examination."""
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


@seating_bp.route("/arrangements", methods=["GET"])
def get_all_arrangements():
    return success_response(SeatingArrangementModel.get_all())


@seating_bp.route("/arrangement/<exam_id>", methods=["GET"])
def get_arrangement(exam_id):
    arr = SeatingArrangementModel.get_by_exam(exam_id)
    if not arr:
        return error_response("No seating arrangement found for this examination", 404)
    return success_response(arr)


@seating_bp.route("/generate", methods=["POST"])
def generate_seating():
    data = request.get_json() or {}
    exam_id = data.get("exam_id")
    hall_id = data.get("hall_id")

    default_mode = SettingsModel.get(
        "preferred_engine", current_app.config.get("PREFERRED_ENGINE", "auto")
    )
    preferred_engine = data.get("preferred_engine") or default_mode
    if preferred_engine not in VALID_ENGINE_MODES:
        return error_response(
            f"Invalid preferred_engine '{preferred_engine}'. Must be one of: {', '.join(VALID_ENGINE_MODES)}",
            400,
        )

    if not exam_id or not hall_id:
        return error_response("Both exam_id and hall_id are required", 400)

    exam = ExaminationModel.get_by_id(exam_id)
    if not exam:
        return error_response("Examination not found", 404)

    hall = HallModel.get_by_id(hall_id)
    if not hall:
        return error_response("Hall not found", 404)

    reservation_check = check_hall_reservation(hall_id, exam_id)
    if reservation_check["is_reserved"]:
        return error_response(reservation_check["error"], 409)

    all_students = StudentModel.get_all()
    exam_dept = normalize_department(exam["department"])
    eligible = [
        s for s in all_students
        if normalize_department(s["department"]) == exam_dept
        and (not exam.get("semester") or int(s["semester"]) == int(exam["semester"]))
    ]

    if not eligible:
        return error_response(
            f"No eligible examinees found for {exam['department']} Semester {exam.get('semester', '')}",
            400,
        )

    bin_path = current_app.config.get("C_ENGINE_PATH", DEFAULT_BIN_PATH)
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
        return error_response(f"C Engine execution failed: {exc}", 500)

    # Validate engine output against hall invariants & recompute conflicts server-side
    valid, err, normalized_allocs, recomputed_conflicts = validate_and_recompute_allocations(
        result.get("allocations", {}), hall
    )
    if not valid:
        return error_response(f"Allocation validation failed: {err}", 500)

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
    return success_response(saved, "Seating arrangement generated successfully")


@seating_bp.route("/save", methods=["POST"])
def save_seating():
    data = request.get_json() or {}
    exam_id = data.get("exam_id")
    arrangement = data.get("arrangement") or data

    if not exam_id:
        return error_response("exam_id is required", 400)

    exam = ExaminationModel.get_by_id(exam_id)
    if not exam:
        return error_response("Examination not found", 404)

    hall_id = arrangement.get("hall_id")
    if not hall_id:
        return error_response("hall_id is required in arrangement", 400)

    hall = HallModel.get_by_id(hall_id)
    if not hall:
        return error_response("Hall not found", 404)

    reservation_check = check_hall_reservation(hall_id, exam_id)
    if reservation_check["is_reserved"]:
        return error_response(reservation_check["error"], 409)

    raw_allocations = arrangement.get("allocations", {})
    valid, err, normalized_allocs, recomputed_conflicts = validate_and_recompute_allocations(
        raw_allocations, hall
    )
    if not valid:
        return error_response(err, 400)

    unassigned = arrangement.get("unassigned_students", [])
    allocated_count = len(normalized_allocs)
    awaiting_count = len(unassigned) if isinstance(unassigned, list) else int(arrangement.get("awaiting_count", 0))
    status = "complete" if awaiting_count == 0 else "partial"

    saved_payload = {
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
    }

    saved = SeatingArrangementModel.save(saved_payload)
    return success_response(saved, "Seating arrangement saved successfully and hall reserved")


@seating_bp.route("/move-swap", methods=["POST"])
def move_or_swap_seat():
    data = request.get_json() or {}
    exam_id = data.get("exam_id")
    from_key = (data.get("from_seat_key") or "").strip().upper()
    to_key = (data.get("to_seat_key") or "").strip().upper()

    if not exam_id or not from_key or not to_key:
        return error_response("exam_id, from_seat_key, and to_seat_key are required", 400)

    if from_key == to_key:
        return error_response("Source and target seats must be different", 400)

    arr = SeatingArrangementModel.get_by_exam(exam_id)
    if not arr:
        return error_response("No seating arrangement found for this examination", 404)

    hall = HallModel.get_by_id(arr["hall_id"])
    if not hall:
        return error_response("Hall not found", 404)

    rows, cols = int(hall["rows"]), int(hall["cols"])
    blocked = set(hall.get("blocked_seats") or [])

    m_to = re.match(r"^R(\d+)-C(\d+)$", to_key)
    if not m_to:
        return error_response(f"Invalid target seat coordinate: {to_key}", 400)
    tr, tc = int(m_to.group(1)), int(m_to.group(2))
    if tr < 1 or tr > rows or tc < 1 or tc > cols:
        return error_response(f"Target seat {to_key} is outside hall bounds ({rows}x{cols})", 400)
    if to_key in blocked:
        return error_response(f"Target seat {to_key} is blocked and cannot be occupied", 400)

    allocs = dict(arr.get("allocations", {}))
    source_alloc = allocs.get(from_key)
    if not source_alloc:
        return error_response(f"No student assigned at source seat {from_key}", 404)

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
        return error_response(err, 400)

    updated_payload = {
        **arr,
        "allocations": normalized_allocs,
        "allocated_count": len(normalized_allocs),
        "conflict_count": recomputed_conflicts,
        "is_saved": arr.get("is_saved", False),
        "saved_at": arr.get("saved_at"),
    }
    saved = SeatingArrangementModel.save(updated_payload)
    return success_response({
        "action": action,
        "studentMoved": student_moved_name,
        "studentTarget": student_target_name,
        "arrangement": saved,
    }, f"Student {action} successfully")


@seating_bp.route("/save-reset", methods=["POST"])
def save_reset():
    data = request.get_json() or {}
    exam_id = data.get("exam_id")
    if not exam_id:
        return error_response("exam_id is required", 400)

    SeatingArrangementModel.delete(exam_id)
    return success_response(None, "Seating arrangement reset and hall reservation released")


@seating_bp.route("/arrangement/<exam_id>", methods=["DELETE"])
def delete_arrangement(exam_id):
    deleted = SeatingArrangementModel.delete(exam_id)
    if not deleted:
        return error_response("Arrangement not found", 404)
    return success_response(None, "Seating arrangement deleted")
