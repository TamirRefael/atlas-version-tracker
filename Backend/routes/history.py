from __future__ import annotations

from flask import jsonify
from sqlalchemy import select

from Backend.database import get_session
from Backend.models import VersionCheckRun
from Backend.repositories import HistoryRepository
from Backend.routes.blueprint import api_bp
from Backend.services.history_service import HistoryService


@api_bp.get("/history")
def list_history():
    db = get_session()
    return jsonify(
        HistoryService.rows_with_pods(db, HistoryRepository(db).list())
    )


@api_bp.get("/runs")
def list_runs():
    runs = list(
        get_session().scalars(
            select(VersionCheckRun).order_by(VersionCheckRun.started_at.desc())
        )
    )
    return jsonify([run.to_dict() for run in runs])
