from __future__ import annotations

from datetime import date, datetime, time, timezone

from flask import current_app, jsonify, request
from sqlalchemy import delete, func, select

from Backend.database import get_session
from Backend.models import VersionCheckRun, VersionHistory
from Backend.repositories import HistoryRepository
from Backend.routes.blueprint import api_bp
from Backend.routes.utils import admin_required
from Backend.services.history_service import HistoryService
from Backend.services.timezone_service import ISRAEL_TZ

# Hard ceiling regardless of the requested limit, so a single request can
# never serialize an unbounded table.
MAX_PAGE_LIMIT = 10_000


def page_params() -> tuple[int, int]:
    """limit/offset from the query string, clamped to sane bounds."""
    default_limit = current_app.config.get("HISTORY_PAGE_LIMIT", 1000)
    try:
        limit = int(request.args.get("limit", default_limit))
    except (TypeError, ValueError):
        limit = default_limit
    try:
        offset = int(request.args.get("offset", 0))
    except (TypeError, ValueError):
        offset = 0
    return max(1, min(limit, MAX_PAGE_LIMIT)), max(0, offset)


@api_bp.get("/history")
def list_history():
    db = get_session()
    limit, offset = page_params()
    return jsonify(
        HistoryService.rows_with_pods(
            db,
            HistoryRepository(db).list(limit=limit, offset=offset),
        )
    )


def _parse_day(value) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value).strip())
    except (TypeError, ValueError):
        raise ValueError("תאריך אינו חוקי")


def _israel_day_bounds(
    from_day: date, to_day: date
) -> tuple[datetime, datetime]:
    """UTC instants covering [from_day 00:00, to_day 23:59:59] Israel time."""
    start = (
        datetime.combine(from_day, time.min)
        .replace(tzinfo=ISRAEL_TZ)
        .astimezone(timezone.utc)
    )
    end = (
        datetime.combine(to_day, time.max)
        .replace(tzinfo=ISRAEL_TZ)
        .astimezone(timezone.utc)
    )
    return start, end


@api_bp.delete("/history")
@admin_required
def delete_history():
    """Delete history rows in a date range, optionally for one system only.

    Admin-only. Dates are interpreted as full Israel-local days.
    """
    db = get_session()
    data = request.get_json(silent=True) or {}
    try:
        from_day = _parse_day(data.get("from_date"))
        to_day = _parse_day(data.get("to_date"))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if from_day is None or to_day is None:
        return jsonify({"error": "יש לבחור תאריך התחלה ותאריך סיום"}), 400
    if from_day > to_day:
        return jsonify({"error": "תאריך ההתחלה חייב להיות לפני תאריך הסיום"}), 400

    system_id = data.get("system_id")
    if system_id not in (None, "", "all"):
        try:
            system_id = int(system_id)
        except (TypeError, ValueError):
            return jsonify({"error": "מזהה המערכת אינו חוקי"}), 400
    else:
        system_id = None

    start, end = _israel_day_bounds(from_day, to_day)
    conditions = [
        VersionHistory.checked_at >= start,
        VersionHistory.checked_at <= end,
    ]
    if system_id is not None:
        conditions.append(VersionHistory.system_id == system_id)

    deleted = db.scalar(
        select(func.count()).select_from(VersionHistory).where(*conditions)
    ) or 0
    db.execute(delete(VersionHistory).where(*conditions))
    db.commit()
    return jsonify({"deleted": int(deleted)})


@api_bp.get("/runs")
def list_runs():
    limit, offset = page_params()
    runs = list(
        get_session().scalars(
            select(VersionCheckRun)
            .order_by(VersionCheckRun.started_at.desc(), VersionCheckRun.id.desc())
            .offset(offset)
            .limit(limit)
        )
    )
    return jsonify([run.to_dict() for run in runs])
