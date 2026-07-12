from __future__ import annotations

import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from flask import Flask, jsonify, render_template, request

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from Backend.config import BASE_DIR, Config
from Backend.database import init_database
from Backend.routes.api import api_bp
from Backend.routes.exports import exports_bp
from Backend.routes.pages import pages_bp
from Backend.services.backup_service import backup_database
from Backend.services.concurrency_limiter import ConcurrencyLimiter
from Backend.services.login_rate_limiter import LoginRateLimiter
from Backend.services.check_run_coordinator import CheckRunCoordinator
from Backend.services.secret_service import SecretService


def _backup_dir(app: Flask) -> Path | None:
    configured = str(app.config.get("BACKUP_DIR") or "").strip()
    return Path(configured) if configured else None


def _configure_file_logging(app: Flask) -> None:
    """Send application logs to a rotating file next to the database."""
    if app.config.get("TESTING"):
        return
    log_path = Path(app.config["DATABASE_PATH"]).parent / "atlas.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        log_path,
        maxBytes=2_000_000,
        backupCount=5,
        encoding="utf-8",
    )
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")
    )
    handler.setLevel(logging.INFO)
    handler._atlas_file_handler = True
    targets = (
        app.logger,
        logging.getLogger("atlas"),
        logging.getLogger("waitress"),
    )
    for target in targets:
        for existing in list(target.handlers):
            if getattr(existing, "_atlas_file_handler", False):
                target.removeHandler(existing)
        target.addHandler(handler)
        if target.level in (logging.NOTSET, logging.WARNING):
            target.setLevel(logging.INFO)


def create_app(config_object=Config) -> Flask:
    app = Flask(
        __name__,
        template_folder=str(BASE_DIR / "Frontend" / "templates"),
        static_folder=str(BASE_DIR / "Frontend" / "static"),
        instance_path=str(BASE_DIR / "instance"),
    )
    app.config.from_object(config_object)
    app.json.ensure_ascii = False
    _configure_file_logging(app)
    backup_database(
        Path(app.config["DATABASE_PATH"]),
        app.config.get("DB_BACKUP_KEEP", 0),
        _backup_dir(app),
    )
    if not app.config["ENCRYPTION_KEY"]:
        app.logger.warning(
            "ATLAS_ENCRYPTION_KEY אינו מוגדר — סיסמאות וטוקנים של מערכות "
            "יישמרו במסד הנתונים ללא הצפנה. מומלץ להגדיר מפתח לפני הוספת מערכות."
        )
    if not os.environ.get("ATLAS_SECRET_KEY"):
        app.logger.warning(
            "ATLAS_SECRET_KEY אינו מוגדר — התחברויות מנהל יתנתקו "
            "בכל הפעלה מחדש של השרת."
        )
    app.extensions["atlas_secret_service"] = SecretService(app.config["ENCRYPTION_KEY"])
    app.extensions["admin_login_limiter"] = LoginRateLimiter()
    app.extensions["check_run_coordinator"] = CheckRunCoordinator()
    app.extensions["check_concurrency_limiter"] = ConcurrencyLimiter(
        app.config.get("MAX_CONCURRENT_CHECKS", 4)
    )
    init_database(app)
    app.register_blueprint(pages_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(exports_bp)

    @app.after_request
    def add_security_headers(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; base-uri 'self'; "
            "frame-ancestors 'none'; form-action 'self'; img-src 'self' data:"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        if app.config["SESSION_COOKIE_SECURE"]:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    def _error_response(status: int, title: str, message: str):
        # API consumers get JSON; page navigation gets a real error page
        # instead of raw JSON in the browser.
        if request.path.startswith("/api/"):
            return jsonify({"error": message}), status
        return render_template(
            "error.html",
            active="",
            error_title=title,
            error_message=message,
        ), status

    @app.errorhandler(404)
    def not_found(_error):
        return _error_response(404, "הדף לא נמצא", "המשאב לא נמצא")

    @app.errorhandler(413)
    def payload_too_large(_error):
        return _error_response(413, "הבקשה גדולה מדי", "הבקשה גדולה מדי")

    @app.errorhandler(500)
    def server_error(_error):
        return _error_response(500, "שגיאה פנימית", "אירעה שגיאה פנימית")

    return app


if __name__ == "__main__":
    app = create_app()
    host = os.environ.get("ATLAS_HOST", "127.0.0.1")
    port = int(os.environ.get("ATLAS_PORT", "5000"))
    debug = os.environ.get("ATLAS_DEBUG", "").lower() == "true"

    if debug:
        # Development only: Flask dev server with reloader; the auto-check
        # scheduler is not started to avoid duplicate runs from the reloader.
        app.run(host=host, port=port, debug=True)
    else:
        if app.config.get("AUTO_CHECK_MINUTES", 0) > 0:
            from Backend.services.auto_check_service import AutoCheckScheduler

            scheduler = AutoCheckScheduler(
                app.config,
                app.config["AUTO_CHECK_MINUTES"],
            )
            scheduler.start()
        from Backend.services.backup_service import BackupScheduler

        backup_scheduler = BackupScheduler(
            Path(app.config["DATABASE_PATH"]),
            app.config.get("DB_BACKUP_KEEP", 0),
            app.config.get("DB_BACKUP_INTERVAL_HOURS", 0),
            _backup_dir(app),
        )
        backup_scheduler.start()
        try:
            from waitress import serve
        except ImportError:
            app.logger.warning(
                "חבילת waitress אינה מותקנת — עובר לשרת הפיתוח של Flask. "
                "יש להתקין את requirements.txt המעודכן."
            )
            app.run(host=host, port=port)
        else:
            app.logger.info("Atlas מאזין בכתובת http://%s:%s", host, port)
            print(f"Atlas is running on http://{host}:{port}")
            serve(
                app,
                host=host,
                port=port,
                threads=app.config.get("SERVER_THREADS", 8),
            )
