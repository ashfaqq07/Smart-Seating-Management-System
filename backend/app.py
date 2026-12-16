from flask import Flask, request, make_response
from .config import Config
from .database import init_db, seed_default_data
from .routes import (
    students_bp,
    examinations_bp,
    halls_bp,
    seating_bp,
    reports_bp,
    engine_bp,
    auth_bp,
)


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    # Initialize SQLite database (non-destructive additive migrations)
    init_db(app.config["DATABASE_PATH"])

    # Seed default institutional data only if DB is empty and not in test mode
    if not app.config.get("TESTING"):
        seed_default_data(
            app.config["DATABASE_PATH"],
            preferred_engine=app.config.get("PREFERRED_ENGINE", "auto"),
        )

    @app.before_request
    def handle_preflight():
        if request.method == "OPTIONS":
            resp = make_response("", 204)
            return resp

    @app.after_request
    def apply_cors_headers(response):
        configured_origin = (app.config.get("CORS_ORIGIN") or "").strip()
        req_origin = request.headers.get("Origin")
        if configured_origin and req_origin:
            allowed = [o.strip() for o in configured_origin.split(",") if o.strip()]
            if "*" in allowed or req_origin in allowed:
                response.headers["Access-Control-Allow-Origin"] = req_origin
                response.headers["Vary"] = "Origin"
                response.headers["Access-Control-Allow-Credentials"] = "true"
                response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
                response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"
        return response

    # Register blueprints with /api prefix
    app.register_blueprint(students_bp, url_prefix="/api/students")
    app.register_blueprint(examinations_bp, url_prefix="/api/examinations")
    app.register_blueprint(halls_bp, url_prefix="/api/halls")
    app.register_blueprint(seating_bp, url_prefix="/api/seating")
    app.register_blueprint(reports_bp, url_prefix="/api/reports")
    app.register_blueprint(engine_bp, url_prefix="/api/engine")
    app.register_blueprint(auth_bp, url_prefix="/api/auth")

    @app.route("/api/health", methods=["GET"])
    def health():
        return {"status": "ok", "service": "SmartSeat Backend", "version": "2.4.0"}

    return app


if __name__ == "__main__":
    app = create_app()
    app.run(host="0.0.0.0", port=5000, debug=True)
