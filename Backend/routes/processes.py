from __future__ import annotations

from flask import jsonify, request
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from Backend.database import get_session
from Backend.models import Process
from Backend.repositories import ProcessRepository
from Backend.routes.blueprint import api_bp
from Backend.routes.utils import (
    admin_required,
    optional_text,
    parse_bool,
    set_process_systems,
)


@api_bp.get("/processes")
def list_processes():
    return jsonify([process.to_dict() for process in ProcessRepository(get_session()).list()])


@api_bp.post("/processes")
@admin_required
def create_process():
    db = get_session()
    data = request.get_json(silent=True) or {}
    name = str(data.get("process_name", "")).strip()
    if not name:
        return jsonify({"error": "יש להזין שם תהליך"}), 400
    if db.scalar(select(Process).where(Process.process_name == name)):
        return jsonify({"error": "קיים תהליך בשם זה"}), 409
    process = Process(
        process_name=name,
        description=optional_text(data.get("description")),
        is_active=parse_bool(data.get("is_active", True)),
    )
    db.add(process)
    db.flush()
    try:
        set_process_systems(
            db,
            process,
            data.get("system_ids", []),
            data.get("pod_selections"),
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    try:
        db.commit()
    except IntegrityError:
        # Two concurrent creates can both pass the existence check; the
        # unique constraint is the authoritative guard.
        db.rollback()
        return jsonify({"error": "קיים תהליך בשם זה"}), 409
    return jsonify(process.to_dict()), 201


@api_bp.put("/processes/<int:process_id>")
@admin_required
def update_process(process_id: int):
    db = get_session()
    process = db.scalar(
        select(Process).where(Process.id == process_id).options(selectinload(Process.systems))
    )
    if not process:
        return jsonify({"error": "התהליך לא נמצא"}), 404
    data = request.get_json(silent=True) or {}
    name = str(data.get("process_name", "")).strip()
    if not name:
        return jsonify({"error": "יש להזין שם תהליך"}), 400
    duplicate = db.scalar(
        select(Process).where(Process.process_name == name, Process.id != process_id)
    )
    if duplicate:
        return jsonify({"error": "קיים תהליך בשם זה"}), 409
    process.process_name = name
    process.description = optional_text(data.get("description"))
    process.is_active = parse_bool(data.get("is_active", process.is_active))
    try:
        set_process_systems(
            db,
            process,
            data.get("system_ids", []),
            data.get("pod_selections"),
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return jsonify({"error": "קיים תהליך בשם זה"}), 409
    return jsonify(process.to_dict())


@api_bp.post("/processes/<int:process_id>/duplicate")
@admin_required
def duplicate_process(process_id: int):
    db = get_session()
    source = ProcessRepository(db).get(process_id)
    if not source:
        return jsonify({"error": "התהליך לא נמצא"}), 404
    base = f"{source.process_name} - עותק"
    name, counter = base, 2
    while db.scalar(select(Process).where(Process.process_name == name)):
        name = f"{base} {counter}"
        counter += 1
    duplicate = Process(
        process_name=name,
        description=source.description,
        is_active=source.is_active,
    )
    db.add(duplicate)
    db.flush()
    source_selections: dict[str, list[str]] = {}
    for selection in source.pod_selections:
        source_selections.setdefault(
            str(selection.system_id),
            [],
        ).append(selection.pod_name)
    set_process_systems(
        db,
        duplicate,
        [system.id for system in source.systems],
        source_selections,
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return jsonify({"error": "קיים תהליך בשם זה"}), 409
    return jsonify(duplicate.to_dict()), 201


@api_bp.delete("/processes/<int:process_id>")
@admin_required
def delete_process(process_id: int):
    db = get_session()
    process = db.get(Process, process_id)
    if not process:
        return jsonify({"error": "התהליך לא נמצא"}), 404
    db.delete(process)
    db.commit()
    return "", 204
