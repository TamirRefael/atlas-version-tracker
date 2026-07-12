from __future__ import annotations

from flask import Blueprint, render_template, session
from sqlalchemy import func, select

from Backend.database import get_session
from Backend.models import Process, System, VersionHistory
from Backend.services.timezone_service import format_israel


pages_bp = Blueprint("pages", __name__)


@pages_bp.get("/")
def home():
    db = get_session()
    last_check = db.scalar(select(func.max(VersionHistory.checked_at)))
    stats = {
        "systems": db.scalar(select(func.count()).select_from(System).where(System.is_active.is_(True))) or 0,
        "processes": db.scalar(select(func.count()).select_from(Process)) or 0,
        "last_check": last_check,
        "last_check_label": format_israel(last_check),
    }
    return render_template("home.html", active="home", stats=stats)


@pages_bp.get("/versions")
def versions():
    return render_template("versions.html", active="versions")


@pages_bp.get("/processes")
def processes():
    return render_template("processes.html", active="processes")


@pages_bp.get("/version-comparison")
def version_comparison():
    return render_template("version_comparison.html", active="version_comparison")


@pages_bp.get("/history")
def history():
    return render_template("history.html", active="history")


@pages_bp.get("/admin")
def admin():
    return render_template("admin.html", active="admin", admin_authenticated=session.get("admin"))
