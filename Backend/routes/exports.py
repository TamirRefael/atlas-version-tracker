from __future__ import annotations

from flask import Blueprint, jsonify, request, send_file

from Backend.database import get_session
from Backend.models import System
from Backend.repositories import HistoryRepository, ProcessRepository
from Backend.services.export_service import (
    ExportConfigurationError,
    ExportService,
)
from Backend.services.history_service import HistoryService
from Backend.services.pod_result_service import PodResultService
from Backend.services.timezone_service import ISRAEL_TZ, utc_now


exports_bp = Blueprint("exports", __name__, url_prefix="/api/export")


@exports_bp.post("/<string:format_name>")
def export_versions(format_name: str):
    data = request.get_json(silent=True) or {}
    rows = data.get("rows")
    if not isinstance(rows, list):
        db = get_session()
        systems = db.query(System).all()
        pod_results = PodResultService.map_for_systems(
            db,
            [
                system.id for system in systems
                if system.connection_type == "OPENSHIFT_PODS"
            ],
        )
        rows = []
        for system in systems:
            row = system.to_dict()
            if system.connection_type == "OPENSHIFT_PODS":
                row["pod_results"] = pod_results.get(system.id, [])
            rows.append(row)
    return _export_response(format_name, rows, "versions")


@exports_bp.post("/processes/<string:format_name>")
def export_processes(format_name: str):
    data = request.get_json(silent=True) or {}
    rows = data.get("rows")
    if not isinstance(rows, list):
        rows = [
            process.to_dict()
            for process in ProcessRepository(get_session()).list()
        ]
    return _export_response(format_name, rows, "processes")


@exports_bp.post("/history/<string:format_name>")
def export_history(format_name: str):
    data = request.get_json(silent=True) or {}
    rows = data.get("rows")
    if not isinstance(rows, list):
        db = get_session()
        rows = HistoryService.rows_with_pods(db, HistoryRepository(db).list())
    return _export_response(format_name, rows, "history")


@exports_bp.post("/comparison/<string:format_name>")
def export_comparison(format_name: str):
    data = request.get_json(silent=True) or {}
    rows = data.get("rows")
    if not isinstance(rows, list):
        rows = []
    return _export_response(format_name, rows, "comparison")


def _export_response(format_name: str, rows: list[dict], export_type: str):
    if format_name not in {"excel", "pdf", "csv"}:
        return jsonify({"error": "פורמט הייצוא אינו נתמך"}), 400
    stamp = utc_now().astimezone(ISRAEL_TZ).strftime("%Y%m%d_%H%M")
    prefix = {
        "versions": "atlas_versions",
        "processes": "atlas_processes",
        "history": "atlas_history",
        "comparison": "atlas_version_comparison",
    }[export_type]
    try:
        if format_name == "excel":
            stream = ExportService.excel(rows, export_type)
            return send_file(
                stream,
                as_attachment=True,
                download_name=f"{prefix}_{stamp}.xlsx",
                mimetype=(
                    "application/vnd.openxmlformats-officedocument."
                    "spreadsheetml.sheet"
                ),
            )
        if format_name == "csv":
            stream = ExportService.csv(rows, export_type)
            return send_file(
                stream,
                as_attachment=True,
                download_name=f"{prefix}_{stamp}.csv",
                mimetype="text/csv; charset=utf-8",
            )
        stream = ExportService.pdf(rows, export_type)
        return send_file(
            stream,
            as_attachment=True,
            download_name=f"{prefix}_{stamp}.pdf",
            mimetype="application/pdf",
        )
    except ExportConfigurationError as exc:
        return jsonify({"error": str(exc)}), 503
