import os
import sys


class Config:
    BASE_DIR = os.path.abspath(os.path.dirname(__file__))
    DATABASE_PATH = os.environ.get("SMARTSEAT_DB", os.path.join(BASE_DIR, "smartseat.sqlite"))
    BINARY_NAME = "seat_engine.exe" if sys.platform.startswith("win") else "seat_engine"
    C_ENGINE_PATH = os.environ.get("C_ENGINE_PATH", os.path.join(BASE_DIR, "c_engine", BINARY_NAME))
    SECRET_KEY = os.environ.get("SECRET_KEY", "smartseat-exam-secret-key-2026")
    PREFERRED_ENGINE = os.environ.get("PREFERRED_ENGINE", "auto")
    CORS_ORIGIN = os.environ.get("CORS_ORIGIN", "")
    TESTING = False
