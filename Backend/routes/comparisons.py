from __future__ import annotations

from flask import current_app, jsonify, request, session
from sqlalchemy import select

from Backend.database import get_session
from Backend.models import System, VersionHistory
from Backend.routes.blueprint import api_bp
from Backend.routes.utils import get_systems, pod_count_map
from Backend.services.pod_result_service import PodResultService
from Backend.services.timezone_service import utc_iso
from Backend.services.version_comparison_service import VersionComparisonService
from Backend.services.version_import_comparison_service import (
    VersionImportComparisonService,
)
from Backend.services.version_service import VersionService


def _comparison_scope(db, data: dict, entities: list[dict]):
    """Resolve the systems, pod selections and process scope of a comparison."""
    system_ids = list(dict.fromkeys(
        entity["system_id"] for entity in entities
    ))
    systems = get_systems(db, system_ids, active_only=True)
    systems_by_id = {system.id: system for system in systems}
    if len(systems) != len(system_ids):
        raise ValueError("אחת המערכות שנבחרו אינה זמינה לבדיקה")

    pod_selections: dict[int, list[str] | None] = {}
    for entity in entities:
        system = systems_by_id[entity["system_id"]]
        if system.connection_type != "OPENSHIFT_PODS":
            continue
        pod_selections.setdefault(system.id, [])
        pod_name = entity.get("pod_name")
        if pod_name and pod_name not in pod_selections[system.id]:
            pod_selections[system.id].append(pod_name)

    process_ids = (
        VersionComparisonService._normalize_ids(
            data.get("processIds") or data.get("process_ids") or []
        )
        if data.get("mode") == "processes"
        else []
    )
    process_id = process_ids[0] if len(process_ids) == 1 else None
    return systems, systems_by_id, pod_selections, process_id


@api_bp.post("/version-comparison")
def version_comparison():
    db = get_session()
    data = request.get_json(silent=True) or {}
    comparison_service = VersionComparisonService(db)
    try:
        _selected_date, entities = comparison_service.resolve(data)
        systems, systems_by_id, pod_selections, process_id = _comparison_scope(
            db, data, entities
        )
        check_results = VersionService(
            db,
            current_app.config,
        ).check_systems(
            systems,
            process_id=process_id,
            initiated_by="admin" if session.get("admin") else "user",
            notes="Version comparison",
            pod_selections=pod_selections,
        )
        execution_id = (
            check_results[0].get("execution_id")
            if check_results
            else None
        )
        current_overrides = _comparison_current_overrides(
            db,
            systems_by_id,
            entities,
            check_results,
            execution_id=execution_id,
        )
        rows = comparison_service.compare(
            data,
            current_overrides=current_overrides,
            excluded_execution_id=execution_id,
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(rows)


def _comparison_current_overrides(
    db,
    systems_by_id: dict[int, System],
    entities: list[dict],
    check_results: list[dict],
    *,
    execution_id: int | None,
) -> dict[tuple[int, str], dict]:
    results_by_id = {
        result["id"]: result
        for result in check_results
    }
    pod_states = PodResultService.map_for_systems(
        db,
        [
            system_id
            for system_id, system in systems_by_id.items()
            if system.connection_type == "OPENSHIFT_PODS"
        ],
    )
    execution_history = (
        list(db.scalars(
            select(VersionHistory).where(
                VersionHistory.execution_id == execution_id
            )
        ))
        if execution_id is not None
        else []
    )
    history_by_entity = {
        (history.system_id, history.pod_name or ""): history
        for history in execution_history
    }
    overrides: dict[tuple[int, str], dict] = {}
    for entity in entities:
        system_id = entity["system_id"]
        pod_name = entity.get("pod_name") or ""
        result = results_by_id[system_id]
        history = history_by_entity.get((system_id, pod_name))
        if not pod_name:
            status = result.get("status")
            overrides[(system_id, "")] = {
                "current_version": (
                    _first_comparison_version(
                        result,
                        history.new_version if history else None,
                        {"latest_version": systems_by_id[system_id].latest_version},
                    )
                    if not _failed_check_status(status)
                    else None
                ),
                "current_checked_at": result.get("last_checked_at"),
                "current_status": status,
                "current_details": result.get("message") or "",
            }
            continue

        fresh_pod = next(
            (
                pod for pod in result.get("pod_results", [])
                if pod.get("name") == pod_name
            ),
            None,
        )
        stored_pod = next(
            (
                pod for pod in pod_states.get(system_id, [])
                if pod.get("name") == pod_name
            ),
            None,
        )
        pod_status = (
            fresh_pod.get("status")
            if fresh_pod
            else result.get("status")
        )
        overrides[(system_id, pod_name)] = {
            "current_version": _first_comparison_version(
                fresh_pod,
                history.new_version if history else None,
                stored_pod,
            ),
            "current_checked_at": (
                stored_pod.get("last_checked_at")
                if stored_pod
                else result.get("last_checked_at")
            ),
            "current_status": pod_status,
            "current_details": (
                fresh_pod.get("message")
                if fresh_pod
                else result.get("message") or ""
            ),
        }
    return overrides


def _first_comparison_version(*sources) -> str | None:
    fields = ("current_version", "new_version", "version", "latest_version")
    for source in sources:
        values = (
            (source.get(field) for field in fields)
            if isinstance(source, dict)
            else (source,)
        )
        for value in values:
            if VersionComparisonService._is_empty_version(value):
                continue
            return str(value).strip()
    return None


def _failed_check_status(status) -> bool:
    return str(status or "").strip().lower() in {
        "failed",
        "error",
        "missing",
        "not_checked",
    }


@api_bp.post("/version-comparison/runs")
def start_version_comparison_run():
    """Start a resumable comparison run driven one system at a time.

    The per-system checks reuse POST /checks/runs/<id>/systems/<id>, so the
    browser can keep driving (and showing real progress) from any page.
    """
    db = get_session()
    data = request.get_json(silent=True) or {}
    comparison_service = VersionComparisonService(db)
    try:
        _selected_date, entities = comparison_service.resolve(data)
        systems, _systems_by_id, pod_selections, process_id = _comparison_scope(
            db, data, entities
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    run = VersionService(db, current_app.config).start_run(
        process_id,
        initiated_by="admin" if session.get("admin") else "user",
        notes="Version comparison",
    )
    current_app.extensions["check_run_coordinator"].register(
        run.id,
        process_id,
        [system.id for system in systems],
        pod_selections,
        kind="comparison",
        context={"payload": data},
    )
    pod_counts = pod_count_map(db, systems, pod_selections)
    return jsonify({
        "run_id": run.id,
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


@api_bp.post("/version-comparison/runs/<int:run_id>/finish")
def finish_version_comparison_run(run_id: int):
    coordinator = current_app.extensions["check_run_coordinator"]
    state = coordinator.get(run_id)
    if state is None or state.kind != "comparison":
        return jsonify({"error": "הרצת ההשוואה אינה פעילה"}), 404
    db = get_session()
    data = state.context.get("payload") or {}
    comparison_service = VersionComparisonService(db)
    try:
        _selected_date, entities = comparison_service.resolve(data)
        system_ids = list(dict.fromkeys(
            entity["system_id"] for entity in entities
        ))
        systems_by_id = {
            system.id: system for system in get_systems(db, system_ids)
        }
        run = VersionService(db, current_app.config).finish_run(
            run_id,
            list(state.completed.values()),
            total=len(state.system_ids),
        )
        overrides = _overrides_from_run(
            db, systems_by_id, entities, execution_id=run_id
        )
        rows = comparison_service.compare(
            data,
            current_overrides=overrides,
            excluded_execution_id=run_id,
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    coordinator.pop(run_id)
    return jsonify({
        "run": run.to_dict() if run else None,
        "rows": rows,
        "completed": len(state.completed),
        "total": len(state.system_ids),
    })


def _overrides_from_run(
    db,
    systems_by_id: dict[int, System],
    entities: list[dict],
    *,
    execution_id: int,
) -> dict[tuple[int, str], dict]:
    """Rebuild the fresh-check overrides from what the run persisted.

    The client-driven run already wrote its results to VersionHistory, the
    systems table and the pod state, so the finalize request does not need
    the in-memory check results that the single-request flow uses.
    """
    history_by_entity = {
        (history.system_id, history.pod_name or ""): history
        for history in db.scalars(
            select(VersionHistory).where(
                VersionHistory.execution_id == execution_id
            )
        )
    }
    pod_states = PodResultService.map_for_systems(
        db,
        [
            system_id
            for system_id, system in systems_by_id.items()
            if system.connection_type == "OPENSHIFT_PODS"
        ],
    )
    overrides: dict[tuple[int, str], dict] = {}
    for entity in entities:
        system_id = entity["system_id"]
        pod_name = entity.get("pod_name") or ""
        system = systems_by_id.get(system_id)
        if system is None:
            continue
        history = history_by_entity.get((system_id, pod_name))
        if not pod_name:
            status = history.status if history else system.last_status
            overrides[(system_id, "")] = {
                "current_version": (
                    _first_comparison_version(
                        history.new_version if history else None,
                        {"latest_version": system.latest_version},
                    )
                    if not _failed_check_status(status)
                    else None
                ),
                "current_checked_at": utc_iso(system.last_checked_at),
                "current_status": status,
                "current_details": (history.message if history else "") or "",
            }
            continue

        stored_pod = next(
            (
                pod for pod in pod_states.get(system_id, [])
                if pod.get("name") == pod_name
            ),
            None,
        )
        status = (
            history.status
            if history
            else (stored_pod or {}).get("status") or system.last_status
        )
        overrides[(system_id, pod_name)] = {
            "current_version": _first_comparison_version(
                history.new_version if history else None,
                stored_pod,
            ),
            "current_checked_at": (
                (stored_pod or {}).get("last_checked_at")
                or utc_iso(system.last_checked_at)
            ),
            "current_status": status,
            "current_details": (
                (history.message if history else None)
                or (stored_pod or {}).get("message")
                or ""
            ),
        }
    return overrides


@api_bp.post("/version-comparison/import/runs")
def start_import_comparison_run():
    """Start a resumable import comparison run.

    When no imported row matches a checkable system, the comparison result
    is returned immediately and no run is recorded (same as the
    single-request import endpoint).
    """
    db = get_session()
    import_service = VersionImportComparisonService(db)
    try:
        imported_rows = import_service.parse_upload(request.files.get("file"))
        systems, pod_selections = import_service.checkable_systems(
            imported_rows
        )
        if not systems:
            return jsonify({
                "run_id": None,
                "rows": import_service.compare_rows(imported_rows),
            })
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    run = VersionService(db, current_app.config).start_run(
        None,
        initiated_by="admin" if session.get("admin") else "user",
        notes="Version comparison import",
    )
    current_app.extensions["check_run_coordinator"].register(
        run.id,
        None,
        [system.id for system in systems],
        pod_selections,
        kind="comparison_import",
        context={"imported_rows": imported_rows},
    )
    pod_counts = pod_count_map(db, systems, pod_selections)
    return jsonify({
        "run_id": run.id,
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


@api_bp.post("/version-comparison/import/runs/<int:run_id>/finish")
def finish_import_comparison_run(run_id: int):
    coordinator = current_app.extensions["check_run_coordinator"]
    state = coordinator.get(run_id)
    if state is None or state.kind != "comparison_import":
        return jsonify({"error": "הרצת ההשוואה אינה פעילה"}), 404
    db = get_session()
    run = VersionService(db, current_app.config).finish_run(
        run_id,
        list(state.completed.values()),
        total=len(state.system_ids),
    )
    rows = VersionImportComparisonService(db).compare_rows(
        state.context.get("imported_rows") or []
    )
    coordinator.pop(run_id)
    return jsonify({
        "run": run.to_dict() if run else None,
        "rows": rows,
        "completed": len(state.completed),
        "total": len(state.system_ids),
    })


@api_bp.post("/version-comparison/import")
def import_version_comparison():
    db = get_session()
    import_service = VersionImportComparisonService(db)
    try:
        imported_rows = import_service.parse_upload(request.files.get("file"))
        systems, pod_selections = import_service.checkable_systems(
            imported_rows
        )
        # A run is only recorded when a real check starts; a file whose rows
        # no longer match any current system stays a read-only comparison.
        if systems:
            VersionService(db, current_app.config).check_systems(
                systems,
                initiated_by="admin" if session.get("admin") else "user",
                notes="Version comparison import",
                pod_selections=pod_selections,
            )
        rows = import_service.compare_rows(imported_rows)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(rows)
