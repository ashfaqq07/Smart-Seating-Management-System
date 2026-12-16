import shutil
from flask import Blueprint, request, current_app
from ..algorithms.engine import get_engine_diagnostics, VALID_ENGINE_MODES
from ..algorithms.c_engine import DEFAULT_BIN_PATH
from ..models import SettingsModel
from ..api_utils import success_response, error_response

engine_bp = Blueprint("engine", __name__)


def _build_engine_payload(preferred_engine: str) -> dict:
    bin_path = current_app.config.get("C_ENGINE_PATH", DEFAULT_BIN_PATH)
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


@engine_bp.route("/status", methods=["GET"])
def engine_status():
    default_mode = current_app.config.get("PREFERRED_ENGINE", "auto")
    preferred = SettingsModel.get("preferred_engine", default_mode)
    return success_response(_build_engine_payload(preferred))


@engine_bp.route("/preference", methods=["POST", "PUT"])
def set_engine_preference():
    data = request.get_json() or {}
    preferred = data.get("preferred_engine")
    if preferred not in VALID_ENGINE_MODES:
        return error_response(
            f"Invalid preferred_engine '{preferred}'. Must be one of: {', '.join(VALID_ENGINE_MODES)}",
            400,
        )
    SettingsModel.set("preferred_engine", preferred)
    return success_response(_build_engine_payload(preferred), f"Engine mode set to {preferred}")
