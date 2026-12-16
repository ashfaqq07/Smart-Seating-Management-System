"""
C Engine Interface for SmartSeat.
Wraps the compiled native seat_engine binary via subprocess with stdin/stdout streaming.
"""
import os
import sys
import subprocess
import json
import logging
from typing import Optional

logger = logging.getLogger(__name__)

# Determine binary name based on operating system
BINARY_NAME = "seat_engine.exe" if sys.platform.startswith("win") else "seat_engine"
DEFAULT_BIN_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "c_engine", BINARY_NAME)


def is_c_engine_compiled(binary_path: str = DEFAULT_BIN_PATH) -> bool:
    return os.path.isfile(binary_path) and os.access(binary_path, os.X_OK)


def _sanitize_field(value: object, default: str = "") -> str:
    text = str(value) if value is not None else default
    return text.replace("\t", " ").replace("\r", " ").replace("\n", " ").strip()


def run_c_engine_detailed(
    rows: int,
    cols: int,
    blocked_seats: list[str],
    students: list[dict],
    binary_path: str = DEFAULT_BIN_PATH
) -> tuple[Optional[dict], Optional[str]]:
    """
    Executes the C seat_engine binary with hall parameters and student payload.
    Returns (result_dict, error_message).
    """
    if not os.path.isfile(binary_path):
        msg = f"C engine binary not found at {binary_path}"
        logger.warning(msg)
        return None, msg

    if not os.access(binary_path, os.X_OK):
        msg = f"C engine binary is not executable at {binary_path}"
        logger.warning(msg)
        return None, msg

    try:
        args = [binary_path, str(rows), str(cols)] + list(blocked_seats or [])

        # Prepare tab-delimited stdin payload:
        # <count>\n
        # <id>\t<reg_no>\t<name>\t<department>\t<section>\t<semester>\n
        lines = [f"{len(students)}"]
        for s in students:
            fields = [
                _sanitize_field(s.get("id", "")),
                _sanitize_field(s.get("reg_no", "")),
                _sanitize_field(s.get("name", "")),
                _sanitize_field(s.get("department", "")),
                _sanitize_field(s.get("section", "A") or "A"),
                _sanitize_field(s.get("semester", 4) or 4),
            ]
            lines.append("\t".join(fields))
        input_data = "\n".join(lines) + "\n"

        proc = subprocess.run(
            args,
            input=input_data,
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )

        output = proc.stdout.strip()
        if not output:
            return None, "C engine returned empty output"

        data = json.loads(output)
        if not isinstance(data, dict) or "allocations" not in data:
            return None, "C engine returned malformed allocation payload"

        # Convert allocations list to dictionary keyed by seat_id
        alloc_dict = {}
        for a in data.get("allocations", []):
            seat_id = a.get("seat_id")
            if not seat_id:
                continue
            # Normalize student_name for consistency with GreedyAllocator and React UI
            if "student_name" not in a:
                a["student_name"] = a.get("name", "")
            if "conflict_reason" not in a:
                a["conflict_reason"] = None
            alloc_dict[seat_id] = a

        unassigned_ids = set(data.get("unassigned_ids", []))
        unassigned_students = [s for s in students if s.get("id") in unassigned_ids]

        return {
            "status": data.get("status", "complete"),
            "total_seats": data.get("total_seats", rows * cols),
            "allocated_count": data.get("allocated_count", len(alloc_dict)),
            "awaiting_count": data.get("awaiting_count", len(unassigned_students)),
            "conflict_count": data.get("conflict_count", 0),
            "allocations": alloc_dict,
            "unassigned_students": unassigned_students,
            "engine_used": "C Engine (Compiled GCC)",
            "effective_engine": "c_engine",
        }, None

    except subprocess.TimeoutExpired:
        msg = "C engine execution timed out after 10 seconds"
        logger.error(msg)
        return None, msg
    except subprocess.CalledProcessError as e:
        stderr = (e.stderr or "").strip()
        msg = f"C engine exited with status {e.returncode}" + (f": {stderr}" if stderr else "")
        logger.error(msg)
        return None, msg
    except json.JSONDecodeError as e:
        msg = f"C engine returned invalid JSON: {e}"
        logger.error(msg)
        return None, msg
    except Exception as e:
        msg = f"Error running C engine: {e}"
        logger.error(msg)
        return None, msg


def run_c_engine(
    rows: int,
    cols: int,
    blocked_seats: list[str],
    students: list[dict],
    binary_path: str = DEFAULT_BIN_PATH
) -> Optional[dict]:
    """
    Executes the C seat_engine binary with hall parameters and student payload.
    Returns parsed dictionary or None if execution fails.
    """
    result, _ = run_c_engine_detailed(rows, cols, blocked_seats, students, binary_path)
    return result
