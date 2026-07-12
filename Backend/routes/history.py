from __future__ import annotations

from flask import current_app, jsonify, request
from sqlalchemy import select

from Backend.database import get_session
from Backend.models import VersionCheckRun
from Backend.repositories import HistoryRepository
from Backend.routes.blueprint import api_bp
from Backend.services.history_service import HistoryService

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
