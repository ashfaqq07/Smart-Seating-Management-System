"""
Unified Engine Dispatcher for SmartSeat.
Coordinates allocation execution between compiled C engine and Python greedy fallback.
"""
import time
from typing import Optional
from .c_engine import run_c_engine_detailed, is_c_engine_compiled, DEFAULT_BIN_PATH
from .greedy_allocation import GreedyAllocator

VALID_ENGINE_MODES = ("auto", "c_engine", "python_fallback")


def normalize_engine_mode(preferred_engine: Optional[str]) -> str:
    if preferred_engine in VALID_ENGINE_MODES:
        return preferred_engine
    return "auto"


def allocate_seating(
    rows: int,
    cols: int,
    blocked_seats: list[str],
    students: list[dict],
    preferred_engine: str = "auto",
    strict: bool = False,
    binary_path: str = DEFAULT_BIN_PATH,
) -> dict:
    """
    Executes seating allocation according to preferred_engine:
    - 'auto': Try C engine first; if unavailable or fails, fall back to Python GreedyAllocator.
    - 'c_engine': Execute C engine; if strict=True and C fails/is missing, raise RuntimeError.
                  If strict=False, fall back safely while recording fallback_used/fallback_reason.
    - 'python_fallback': Execute Python GreedyAllocator directly.
    """
    mode = normalize_engine_mode(preferred_engine)
    t0 = time.perf_counter()
    result = None
    fallback_used = False
    fallback_reason = None

    if mode in ("auto", "c_engine"):
        c_result, c_error = run_c_engine_detailed(
            rows, cols, blocked_seats, students, binary_path=binary_path
        )
        if c_result is not None:
            result = c_result
        else:
            if mode == "c_engine" and strict:
                raise RuntimeError(c_error or "Compiled C seating engine failed or is unavailable")
            fallback_used = True
            fallback_reason = c_error or "Compiled C engine unavailable"

    if result is None:
        allocator = GreedyAllocator(rows, cols, blocked_seats)
        result = allocator.allocate(students)
        result["effective_engine"] = "python_fallback"

    t1 = time.perf_counter()
    result["execution_time_ms"] = round((t1 - t0) * 1000, 2)
    result["requested_engine"] = mode
    result["fallback_used"] = fallback_used
    if fallback_reason:
        result["fallback_reason"] = fallback_reason
    return result


def get_engine_diagnostics(preferred_engine: str = "auto", binary_path: str = DEFAULT_BIN_PATH) -> dict:
    mode = normalize_engine_mode(preferred_engine)
    compiled = is_c_engine_compiled(binary_path)

    if mode == "python_fallback":
        active_engine = "python_fallback"
        effective_engine = "python_fallback"
        ready = True
        status_message = "Python Greedy Fallback selected explicitly"
    elif mode == "c_engine":
        active_engine = "c_engine"
        effective_engine = "c_engine" if compiled else "unavailable"
        ready = compiled
        status_message = (
            "Compiled C Engine ready"
            if compiled
            else "C Engine selected, but binary is missing or not executable"
        )
    else:  # auto
        active_engine = "c_engine" if compiled else "python_fallback"
        effective_engine = active_engine
        ready = True
        status_message = (
            "Auto mode: using Compiled C Engine"
            if compiled
            else "Auto mode: C binary unavailable, using Python Greedy Fallback"
        )

    return {
        "c_engine_available": compiled,
        "binary_path": binary_path,
        "preferred_engine": mode,
        "active_engine": active_engine,
        "effective_engine": effective_engine,
        "ready": ready,
        "status_message": status_message,
        "algorithm": "Greedy Bipartite Section Interleaving",
        "time_complexity": "O(N log N + R × C)",
        "space_complexity": "O(R × C + N)",
    }
