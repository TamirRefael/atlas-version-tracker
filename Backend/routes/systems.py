from __future__ import annotations

from flask import current_app, jsonify, request
from sqlalchemy import select

from Backend.database import get_session
from Backend.models import System
from Backend.repositories import ProcessRepository, SystemRepository
from Backend.routes.blueprint import api_bp
from Backend.routes.utils import (
    admin_required,
    clean_system_data,
    encrypt_new_secrets,
    normalize_connection_fields,
    validate_system,
)
from Backend.services.pod_result_service import PodResultService
from Backend.services.timezone_service import utc_iso
from Backend.services.version_service import VersionService


def _duplicate_system_exists(
    db,
    system_name: str,
    subsystem_name: str,
    exclude_id: int | None = None,
) -> bool:
    stmt = select(System).where(
        System.system_name == system_name,
        System.subsystem_name == subsystem_name,
    )
    if exclude_id is not None:
        stmt = stmt.where(System.id != exclude_id)
    return db.scalar(stmt) is not None


def _record_manual_check(db, system: System, message: str, notes: str | None = None) -> dict:
    """Run the manual-version provider so the change lands in run history."""
    service = VersionService(db, current_app.config)
    run = service.start_run(initiated_by="admin", notes=notes or message)
    result = service.check_system(
        system,
        execution_id=run.id,
        message_override=message,
        allow_inactive=True,
    )
    service.finish_run(run.id, [result["status"]], total=1)
    return result


@api_bp.get("/dashboard")
def dashboard():
    systems = SystemRepository(get_session()).list()
    processes = ProcessRepository(get_session()).list()
    checked = [system.last_checked_at for system in systems if system.last_checked_at]
    return jsonify({
        "systems": len([system for system in systems if system.is_active]),
        "processes": len(processes),
        "last_check": utc_iso(max(checked)) if checked else None,
    })


@api_bp.get("/systems")
def list_systems():
    db = get_session()
    systems = SystemRepository(db).list()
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
            row["is_changed"] = any(
                pod.get("is_changed") for pod in row["pod_results"]
            )
        rows.append(row)
    return jsonify(rows)


@api_bp.post("/systems")
@admin_required
def create_system():
    db = get_session()
    data = request.get_json(silent=True) or {}
    error = validate_system(data)
    if error:
        return jsonify({"error": error}), 400
    cleaned = clean_system_data(data, apply_defaults=True)
    normalize_connection_fields(cleaned)
    if _duplicate_system_exists(
        db, cleaned["system_name"], cleaned["subsystem_name"]
    ):
        return jsonify({"error": "קיימת מערכת עם אותו שם ותת-מערכת"}), 409
    encrypt_new_secrets(cleaned)
    system = System(**cleaned)
    db.add(system)
    if system.connection_type == "MANUAL_VERSION":
        # Manual systems get their initial version through the regular check
        # flow, so creation is recorded as a run + history row like updates.
        db.flush()
        _record_manual_check(db, system, "Manual version created")
        return jsonify(system.to_dict()), 201
    db.commit()
    return jsonify(system.to_dict()), 201


@api_bp.put("/systems/<int:system_id>")
@admin_required
def update_system(system_id: int):
    db = get_session()
    system = db.get(System, system_id)
    if not system:
        return jsonify({"error": "המערכת לא נמצאה"}), 404
    data = request.get_json(silent=True) or {}
    error = validate_system(data, existing=system)
    if error:
        return jsonify({"error": error}), 400
    cleaned = clean_system_data(data)
    for secret_field in ("password", "token"):
        if not cleaned.get(secret_field):
            cleaned.pop(secret_field, None)
    normalize_connection_fields(cleaned)
    if _duplicate_system_exists(
        db,
        cleaned.get("system_name", system.system_name),
        cleaned.get("subsystem_name", system.subsystem_name),
        exclude_id=system.id,
    ):
        return jsonify({"error": "קיימת מערכת עם אותו שם ותת-מערכת"}), 409
    encrypt_new_secrets(cleaned)
    previous_manual_version = system.manual_version
    for field, value in cleaned.items():
        setattr(system, field, value)
    # Record a run + history row only when the manual version actually
    # changed; resubmitting an unchanged form must not pollute history.
    should_record_manual_update = (
        system.connection_type == "MANUAL_VERSION"
        and "manual_version" in cleaned
        and cleaned["manual_version"] != previous_manual_version
    )
    if should_record_manual_update:
        db.flush()
        _record_manual_check(db, system, "Manual version updated")
        return jsonify(system.to_dict())
    db.commit()
    return jsonify(system.to_dict())


@api_bp.put("/systems/<int:system_id>/manual-version")
@admin_required
def update_manual_version(system_id: int):
    db = get_session()
    system = db.get(System, system_id)
    if not system:
        return jsonify({"error": "המערכת לא נמצאה"}), 404
    if system.connection_type != "MANUAL_VERSION":
        return jsonify({
            "error": "עדכון גרסה ידנית זמין רק למערכת בחיבור ידני"
        }), 400

    data = request.get_json(silent=True) or {}
    new_version = str(data.get("new_version") or "").strip()
    if not new_version:
        return jsonify({"error": "יש להזין גרסה חדשה"}), 400
    if len(new_version) > 255:
        return jsonify({"error": "הגרסה החדשה ארוכה מדי"}), 400
    note = str(data.get("note") or "").strip()
    if len(note) > 1000:
        return jsonify({"error": "ההערה ארוכה מדי"}), 400

    system.manual_version = new_version
    db.flush()
    message = (
        f"Manual version updated: {note}"
        if note
        else "Manual version updated"
    )
    result = _record_manual_check(
        db,
        system,
        message,
        notes=note or "Manual version updated",
    )
    return jsonify(result)


@api_bp.delete("/systems/<int:system_id>")
@admin_required
def delete_system(system_id: int):
    db = get_session()
    system = db.get(System, system_id)
    if not system:
        return jsonify({"error": "המערכת לא נמצאה"}), 404
    db.delete(system)
    db.commit()
    return "", 204
