from __future__ import annotations

from flask import current_app, jsonify, request, session
from sqlalchemy import select

from Backend.database import get_session
from Backend.models import System, VersionCheckRun
from Backend.repositories import ProcessRepository
from Backend.routes.blueprint import api_bp
from Backend.routes.utils import (
    normalize_system_ids,
    optional_text,
    parse_bool,
    pod_count_map,
    resolve_check_scope,
    resolve_pod_selections,
)
from Backend.services.timezone_service import utc_now
from Backend.services.version_cache_service import VersionCacheService
from Backend.services.version_service import VersionService


CHECKS_BUSY_ERROR = "השרת עמוס בבדיקות פעילות — נסו שוב בעוד רגע"
NOTES_MAX_LENGTH = 1000


def limited_notes(data: dict) -> tuple[str | None, str | None]:
    """Sanitized notes value, or an error when the input is oversized."""
    notes = optional_text(data.get("notes"))
    if notes and len(notes) > NOTES_MAX_LENGTH:
        return None, f"ההערה ארוכה מדי (עד {NOTES_MAX_LENGTH} תווים)"
    return notes, None


def finalize_expired_runs(db, coordinator) -> None:
    """Close DB rows for runs the coordinator pruned for inactivity.

    A client that starts a run and disappears leaves the row "running";
    once the in-memory state expires, the row is finalized as partial.
    """
    finalized = False
    for run_id in coordinator.drain_expired():
        run = db.get(VersionCheckRun, run_id)
        if run is not None and run.finished_at is None:
            run.status = "partial"
            run.finished_at = utc_now()
            finalized = True
    if finalized:
        db.commit()


@api_bp.post("/checks")
def run_checks():
    db = get_session()
    data = request.get_json(silent=True) or {}
    systems, process_id, error = resolve_check_scope(db, data)
    if error:
        return jsonify({"error": error[0]}), error[1]
    try:
        pod_selections = resolve_pod_selections(db, systems, data, process_id)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    if parse_bool(data.get("use_cache", False)):
        return jsonify(
            VersionCacheService.stored_results(
                systems,
                db,
                process_id,
                pod_selections,
            )
        )
    notes, notes_error = limited_notes(data)
    if notes_error:
        return jsonify({"error": notes_error}), 400
    limiter = current_app.extensions["check_concurrency_limiter"]
    if not limiter.try_acquire():
        return jsonify({"error": CHECKS_BUSY_ERROR}), 429
    try:
        results = VersionService(db, current_app.config).check_systems(
            systems,
            process_id,
            initiated_by="admin" if session.get("admin") else "user",
            notes=notes,
            pod_selections=pod_selections,
        )
    finally:
        limiter.release()
    return jsonify(results)


@api_bp.post("/checks/processes")
def run_multiple_process_checks():
    db = get_session()
    data = request.get_json(silent=True) or {}
    process_ids = normalize_system_ids(data.get("process_ids", []))
    if process_ids is None or not process_ids:
        return jsonify({"error": "יש לבחור לפחות תהליך אחד"}), 400
    repository = ProcessRepository(db)
    processes = [repository.get(process_id) for process_id in process_ids]
    if any(process is None for process in processes):
        return jsonify({"error": "אחד התהליכים שנבחרו לא נמצא"}), 404
    notes, notes_error = limited_notes(data)
    if notes_error:
        return jsonify({"error": notes_error}), 400
    limiter = current_app.extensions["check_concurrency_limiter"]
    if not limiter.try_acquire():
        return jsonify({"error": CHECKS_BUSY_ERROR}), 429
    try:
        service = VersionService(db, current_app.config)
        payload = []
        for process in processes:
            systems = [
                system for system in process.systems if system.is_active
            ]
            if not systems:
                payload.append({
                    "process_id": process.id,
                    "process_name": process.process_name,
                    "results": [],
                    "error": "לא נבחרו מערכות פעילות לתהליך",
                })
                continue
            results = service.check_systems(
                systems,
                process.id,
                initiated_by="admin" if session.get("admin") else "user",
                notes=notes,
            )
            payload.append({
                "process_id": process.id,
                "process_name": process.process_name,
                "results": results,
            })
    finally:
        limiter.release()
    return jsonify(payload)


@api_bp.post("/checks/preview")
def preview_checks():
    db = get_session()
    data = request.get_json(silent=True) or {}
    systems, process_id, error = resolve_check_scope(db, data)
    if error:
        return jsonify({"error": error[0]}), error[1]
    try:
        resolve_pod_selections(db, systems, data, process_id)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    cache_service = VersionCacheService(
        current_app.config["CHECK_CACHE_SECONDS"]
    )
    recent_ids = cache_service.recent_system_ids(systems)
    recent_id_set = set(recent_ids)
    uncached_ids = [
        system.id for system in systems if system.id not in recent_id_set
    ]
    return jsonify({
        "process_id": process_id,
        "system_ids": [system.id for system in systems],
        "recent_system_ids": recent_ids,
        "uncached_system_ids": uncached_ids,
        "recent_count": len(recent_ids),
        "uncached_count": len(uncached_ids),
        "total": len(systems),
        "cache_window_seconds": cache_service.cache_seconds,
    })


@api_bp.post("/checks/cached")
def cached_check_results():
    db = get_session()
    data = request.get_json(silent=True) or {}
    systems, _process_id, error = resolve_check_scope(db, data)
    if error:
        return jsonify({"error": error[0]}), error[1]
    try:
        pod_selections = resolve_pod_selections(db, systems, data, _process_id)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(
        VersionCacheService.stored_results(
            systems,
            db,
            _process_id,
            pod_selections,
        )
    )


@api_bp.post("/checks/runs")
def start_check_run():
    db = get_session()
    data = request.get_json(silent=True) or {}
    systems, process_id, error = resolve_check_scope(db, data)
    if error:
        return jsonify({"error": error[0]}), error[1]
    try:
        pod_selections = resolve_pod_selections(db, systems, data, process_id)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    notes, notes_error = limited_notes(data)
    if notes_error:
        return jsonify({"error": notes_error}), 400
    finalize_expired_runs(db, current_app.extensions["check_run_coordinator"])
    run = VersionService(db, current_app.config).start_run(
        process_id,
        initiated_by="admin" if session.get("admin") else "user",
        notes=notes,
    )
    current_app.extensions["check_run_coordinator"].register(
        run.id,
        process_id,
        [system.id for system in systems],
        pod_selections,
    )
    pod_counts = pod_count_map(db, systems, pod_selections)
    return jsonify({
        "run_id": run.id,
        "process_id": process_id,
        "total": len(systems),
        "systems": [
            {
                "id": system.id,
                "system_name": system.system_name,
                "subsystem_name": system.subsystem_name,
                "pod_count": pod_counts[system.id],
            }
            for system in systems
        ],
    }), 201


@api_bp.get("/checks/runs/<int:run_id>")
def check_run_status(run_id: int):
    """Live progress for an active run, or the final DB state after it ended.

    Lets a page resume tracking a run by run_id after navigation or refresh.
    A DB row that says "running" while the coordinator no longer knows the
    run means the run is stale (server restart / retention timeout).
    """
    coordinator = current_app.extensions["check_run_coordinator"]
    snap = coordinator.snapshot(run_id)
    db = get_session()
    finalize_expired_runs(db, coordinator)
    if snap is None:
        run = db.get(VersionCheckRun, run_id)
        if run is None:
            return jsonify({"error": "הרצת הבדיקה לא נמצאה"}), 404
        if run.finished_at is None and run.status == "running":
            # The coordinator no longer knows this run (retention timeout or
            # restart) — finalize the row instead of reporting it live.
            run.status = "partial"
            run.finished_at = utc_now()
            db.commit()
        return jsonify({
            "run_id": run.id,
            "active": False,
            "status": run.status,
            "finished": run.finished_at is not None,
        })
    remaining_ids = snap["remaining_ids"]
    systems_by_id = {}
    if remaining_ids:
        systems_by_id = {
            system.id: system
            for system in db.scalars(
                select(System).where(System.id.in_(remaining_ids))
            )
        }
    return jsonify({
        "run_id": run_id,
        "active": True,
        "status": "running",
        "kind": snap["kind"],
        "process_id": snap["process_id"],
        "completed": len(snap["completed"]),
        "completed_ids": list(snap["completed"]),
        "total": len(snap["system_ids"]),
        "failed": sum(
            1 for status in snap["completed"].values() if status == "failed"
        ),
        "in_progress": len(snap["in_progress"]),
        "remaining_systems": [
            {
                "id": system_id,
                "system_name": systems_by_id[system_id].system_name,
                "subsystem_name": systems_by_id[system_id].subsystem_name,
            }
            for system_id in remaining_ids
            if system_id in systems_by_id
        ],
    })


@api_bp.post("/checks/runs/<int:run_id>/systems/<int:system_id>")
def check_one_system(run_id: int, system_id: int):
    coordinator = current_app.extensions["check_run_coordinator"]
    state = coordinator.get(run_id)
    if state is None:
        return jsonify({"error": "הרצת הבדיקה אינה פעילה"}), 404
    if system_id not in state.system_ids:
        return jsonify({"error": "המערכת אינה שייכת להרצה זו"}), 400
    try:
        if not coordinator.claim(run_id, system_id):
            return jsonify({"error": "המערכת כבר נבדקה בהרצה זו"}), 409
    except KeyError:
        return jsonify({"error": "הרצת הבדיקה אינה פעילה"}), 404
    db = get_session()
    system = db.get(System, system_id)
    if system is None:
        coordinator.release(run_id, system_id)
        return jsonify({"error": "המערכת לא נמצאה"}), 404
    try:
        result = VersionService(db, current_app.config).check_system(
            system,
            execution_id=run_id,
            process_id=state.process_id,
            selected_pods=state.pod_selections.get(system_id),
        )
    except Exception:
        coordinator.release(run_id, system_id)
        raise
    progress = coordinator.complete(run_id, system_id, result["status"])
    return jsonify({"result": result, "progress": progress})


@api_bp.post("/checks/runs/<int:run_id>/finish")
def finish_check_run(run_id: int):
    coordinator = current_app.extensions["check_run_coordinator"]
    snap = coordinator.snapshot(run_id)
    if snap is None:
        run = get_session().get(VersionCheckRun, run_id)
        if run and run.finished_at:
            return jsonify(run.to_dict())
        return jsonify({"error": "הרצת הבדיקה אינה פעילה"}), 404
    if snap["kind"] != "versions":
        # Comparison runs are finalized through their own endpoints, which
        # also compute and return the comparison rows.
        return jsonify({"error": "סוג ההרצה אינו מתאים לנקודת סיום זו"}), 400
    if snap["in_progress"]:
        # A finish racing an in-flight system check would strand that
        # check's coordinator.complete() on a missing run.
        return jsonify({"error": "יש בדיקות שעדיין רצות בהרצה זו"}), 409
    run = VersionService(get_session(), current_app.config).finish_run(
        run_id,
        list(snap["completed"].values()),
        total=len(snap["system_ids"]),
    )
    # Drop the in-memory state only after the DB row was finalized, so a
    # failure above leaves the run resumable instead of stranded as "running".
    coordinator.pop(run_id)
    return jsonify({
        **run.to_dict(),
        "completed": len(snap["completed"]),
        "total": len(snap["system_ids"]),
    })
