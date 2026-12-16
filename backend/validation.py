"""
Validation functions for SmartSeat entities and seating arrangements.
"""
import re
from typing import Tuple, Optional, Dict, Any
from .algorithms.seat_graph import SeatGraph
from .algorithms.conflict_checker import ConflictChecker


def _parse_time_to_minutes(time_str: str) -> Optional[int]:
    if not time_str or not isinstance(time_str, str):
        return None
    s = time_str.strip().upper()
    m12 = re.match(r"^(\d{1,2}):(\d{2})\s*(AM|PM)$", s)
    if m12:
        hour = int(m12.group(1))
        minute = int(m12.group(2))
        ampm = m12.group(3)
        if hour < 1 or hour > 12 or minute < 0 or minute > 59:
            return None
        if ampm == "AM":
            hour = 0 if hour == 12 else hour
        else:
            hour = 12 if hour == 12 else hour + 12
        return hour * 60 + minute

    m24 = re.match(r"^(\d{1,2}):(\d{2})$", s)
    if m24:
        hour = int(m24.group(1))
        minute = int(m24.group(2))
        if hour < 0 or hour > 23 or minute < 0 or minute > 59:
            return None
        return hour * 60 + minute

    return None


def validate_student_payload(data: dict, is_update: bool = False) -> Tuple[bool, Optional[str]]:
    if not is_update:
        if not data.get("reg_no") or not str(data["reg_no"]).strip():
            return False, "Registration number is required"
        if not data.get("name") or not str(data["name"]).strip():
            return False, "Student name is required"
        if not data.get("department") or not str(data["department"]).strip():
            return False, "Department is required"
        if not data.get("section") or not str(data["section"]).strip():
            return False, "Section is required"

    if "semester" in data and data["semester"] is not None:
        try:
            sem = int(data["semester"])
            if sem < 1 or sem > 12:
                return False, "Semester must be between 1 and 12"
        except (ValueError, TypeError):
            return False, "Semester must be a valid integer"

    return True, None


def validate_examination_payload(data: dict, is_update: bool = False) -> Tuple[bool, Optional[str]]:
    if not is_update:
        if not data.get("name") or not str(data["name"]).strip():
            return False, "Examination title is required"
        if not data.get("code") or not str(data["code"]).strip():
            return False, "Course code is required"
        if not data.get("date") or not str(data["date"]).strip():
            return False, "Date is required"
        if not data.get("start_time") or not data.get("end_time"):
            return False, "Start and end times are required"

    if data.get("start_time") and data.get("end_time"):
        start_mins = _parse_time_to_minutes(str(data["start_time"]))
        end_mins = _parse_time_to_minutes(str(data["end_time"]))
        if start_mins is not None and end_mins is not None:
            if start_mins >= end_mins:
                return False, "End time must be after start time"
        elif str(data["start_time"]) >= str(data["end_time"]):
            return False, "End time must be after start time"

    return True, None


def validate_hall_payload(data: dict, is_update: bool = False) -> Tuple[bool, Optional[str]]:
    if not is_update:
        if not data.get("name") or not str(data["name"]).strip():
            return False, "Hall name is required"

    for dim in ("rows", "cols"):
        if dim in data and data[dim] is not None:
            try:
                val = int(data[dim])
                if val < 1 or val > 50:
                    return False, f"{dim.capitalize()} must be between 1 and 50"
            except (ValueError, TypeError):
                return False, f"{dim.capitalize()} must be an integer"

    return True, None


def validate_and_recompute_allocations(
    allocations: Dict[str, Any],
    hall: Dict[str, Any]
) -> Tuple[bool, Optional[str], Dict[str, Any], int]:
    """
    Validates seat keys, hall boundaries, blocked seats, and student uniqueness,
    and recomputes orthogonal section conflicts across all allocated desks.
    Returns (is_valid, error_message, normalized_allocations, conflict_count).
    """
    if not isinstance(allocations, dict):
        return False, "Allocations payload must be a dictionary keyed by seat_id", {}, 0

    rows = int(hall["rows"])
    cols = int(hall["cols"])
    blocked = set(hall.get("blocked_seats") or [])
    graph = SeatGraph(rows, cols, list(blocked))

    seen_students = set()
    normalized: Dict[str, Any] = {}

    for seat_key, alloc in allocations.items():
        m = re.match(r"^R(\d+)-C(\d+)$", str(seat_key).strip())
        if not m:
            return False, f"Invalid seat key format: {seat_key}", {}, 0
        r, c = int(m.group(1)), int(m.group(2))
        if r < 1 or r > rows or c < 1 or c > cols:
            return False, f"Seat {seat_key} is outside hall bounds ({rows}x{cols})", {}, 0
        if seat_key in blocked:
            return False, f"Seat {seat_key} is marked as blocked in {hall['name']}", {}, 0
        if not isinstance(alloc, dict):
            return False, f"Invalid allocation object at seat {seat_key}", {}, 0

        student_id = alloc.get("student_id")
        if not student_id:
            return False, f"Allocation at {seat_key} is missing student_id", {}, 0
        if student_id in seen_students:
            return False, f"Duplicate student allocation detected for student_id {student_id}", {}, 0
        seen_students.add(student_id)

        entry = dict(alloc)
        entry["seat_id"] = seat_key
        entry["row"] = r
        entry["col"] = c
        if "student_name" not in entry:
            entry["student_name"] = entry.get("name", "")
        normalized[seat_key] = entry

    conflict_count = 0
    for seat_key, entry in normalized.items():
        has_conflict, reason = ConflictChecker.check_conflict(
            seat_key, entry.get("section", ""), normalized, graph
        )
        entry["is_conflict"] = has_conflict
        entry["conflict_reason"] = reason if has_conflict else None
        if has_conflict:
            conflict_count += 1

    return True, None, normalized, conflict_count
