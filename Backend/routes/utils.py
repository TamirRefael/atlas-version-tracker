from __future__ import annotations

from functools import wraps

from flask import current_app, jsonify, session
from sqlalchemy import delete, select

from Backend.models import Process, ProcessPodSelection, ProcessSystem, System
from Backend.repositories import ProcessRepository
from Backend.services.pod_result_service import PodResultService



SYSTEM_FIELDS = {
    "system_name", "subsystem_name", "connection_type", "host", "port", "url", "local_path",
    "namespace", "username", "password", "token", "command", "parser_type", "ssl_verify",
    "description", "manual_version", "is_active",
}
CONNECTION_TYPES = {
    "SSH_COMMAND", "URL_VERSION", "LOCAL_FOLDER_VERSION", "OPENSHIFT_PODS",
    "MANUAL_VERSION",
}
# SQLite does not enforce VARCHAR lengths, so incoming values are capped
# here. Text columns get a generous cap to block megabyte payloads.
FIELD_MAX_LENGTHS = {
    "system_name": 120, "subsystem_name": 120, "connection_type": 40,
    "host": 255, "url": 500, "local_path": 500, "namespace": 120,
    "username": 120, "parser_type": 80,
    "manual_version": 255, "description": 4000, "command": 4000,
    "password": 4000, "token": 4000,
}


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("admin"):
            return jsonify({"error": "נדרשת כניסת מנהל"}), 401
        return view(*args, **kwargs)
    return wrapped


def clean_system_data(data: dict, apply_defaults: bool = False) -> dict:
    cleaned = {key: data[key] for key in SYSTEM_FIELDS if key in data}
    if apply_defaults:
        cleaned.setdefault("is_active", True)
        cleaned.setdefault("ssl_verify", True)
        cleaned.setdefault("port", 22)
    for field in ("is_active", "ssl_verify"):
        if field in cleaned:
            cleaned[field] = parse_bool(cleaned[field])
    if "port" in cleaned:
        cleaned["port"] = int(cleaned["port"] or 22)
    for key in SYSTEM_FIELDS - {"is_active", "ssl_verify", "port"}:
        if key in cleaned:
            value = str(cleaned[key]).strip()
            if key in {"system_name", "subsystem_name", "connection_type"}:
                if value:
                    cleaned[key] = value
                else:
                    # A blank core field means "keep the existing value" on
                    # update; creation rejects it in validate_system first.
                    cleaned.pop(key)
            else:
                cleaned[key] = value or None
    return cleaned


def parse_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def validate_field_shapes(data: dict) -> str | None:
    for field, limit in FIELD_MAX_LENGTHS.items():
        value = data.get(field)
        if value is None:
            continue
        if isinstance(value, (dict, list)):
            return "אחד השדות שהוזנו אינו חוקי"
        if len(str(value)) > limit:
            return f"הערך בשדה {field} ארוך מדי (עד {limit} תווים)"
    return None


def validate_system(data: dict, existing: System | None = None) -> str | None:
    shape_error = validate_field_shapes(data)
    if shape_error:
        return shape_error

    def value(field: str):
        incoming = data.get(field)
        if incoming is not None and str(incoming).strip():
            return incoming
        return getattr(existing, field, None) if existing is not None else incoming

    if not str(value("system_name") or "").strip():
        return "יש להזין שם מערכת"
    if not str(value("subsystem_name") or "").strip():
        return "יש להזין שם תת מערכת / שרת"
    connection_type = str(value("connection_type") or "")
    if connection_type not in CONNECTION_TYPES:
        return "סוג ההתחברות אינו חוקי"
    try:
        port = int(data.get("port") or 22)
    except (TypeError, ValueError):
        return "הפורט חייב להיות מספר"
    if not 1 <= port <= 65535:
        return "הפורט חייב להיות בין 1 ל־65535"
    if connection_type == "SSH_COMMAND" and not all(
        value(field) for field in ("host", "username", "password", "command")
    ):
        return "עבור חיבור SSH חובה להזין כתובת שרת, משתמש, סיסמה ופקודה."
    if connection_type == "URL_VERSION" and not value("url"):
        return "עבור חיבור URL חובה להזין כתובת URL."
    if connection_type == "LOCAL_FOLDER_VERSION" and not value("local_path"):
        return "עבור בדיקת תיקייה מקומית חובה להזין נתיב תיקייה."
    if connection_type == "OPENSHIFT_PODS" and not all(
        value(field) for field in ("host", "namespace", "token")
    ):
        return "עבור OpenShift חובה להזין שרת, Namespace ו-Token."
    manual_version = (
        data.get("manual_version")
        if "manual_version" in data
        else getattr(existing, "manual_version", None)
    )
    if (
        connection_type == "MANUAL_VERSION"
        and not str(manual_version or "").strip()
    ):
        return "עבור חיבור ידני חובה להזין גרסה ידנית."
    return None


def optional_text(value) -> str | None:
    text = str(value or "").strip()
    return text or None


def normalize_connection_fields(data: dict) -> None:
    relevant = {
        "SSH_COMMAND": {"host", "username", "password", "command", "parser_type"},
        "URL_VERSION": {"url", "token", "parser_type"},
        "LOCAL_FOLDER_VERSION": {"local_path"},
        "OPENSHIFT_PODS": {
            "host", "namespace", "token", "command", "parser_type"
        },
        "MANUAL_VERSION": {"manual_version"},
    }.get(data.get("connection_type"))
    if relevant is None:
        return
    connection_fields = {
        "host", "url", "local_path", "namespace", "username", "password",
        "token", "command", "parser_type", "manual_version",
    }
    for field in connection_fields - relevant:
        data[field] = None


def encrypt_new_secrets(data: dict) -> None:
    secret_service = current_app.extensions["atlas_secret_service"]
    for field in ("password", "token"):
        if field in data:
            data[field] = secret_service.encrypt(data[field])


def get_systems(db, ids, active_only: bool = False) -> list[System]:
    normalized = normalize_system_ids(ids)
    if not normalized:
        return []
    stmt = select(System).where(System.id.in_(normalized))
    if active_only:
        stmt = stmt.where(System.is_active.is_(True))
    systems = list(db.scalars(stmt))
    by_id = {system.id: system for system in systems}
    return [by_id[system_id] for system_id in normalized if system_id in by_id]


def resolve_check_scope(db, data: dict):
    process_id = data.get("process_id")
    if process_id:
        try:
            process_id = int(process_id)
        except (TypeError, ValueError):
            return [], None, ("מזהה התהליך אינו חוקי", 400)
        process = ProcessRepository(db).get(process_id)
        if not process:
            return [], None, ("התהליך לא נמצא", 404)
        process_systems = [
            system for system in process.systems if system.is_active
        ]
        if "system_ids" in data:
            requested_ids = normalize_system_ids(data.get("system_ids", []))
            if requested_ids is None:
                return [], process_id, ("רשימת המערכות אינה חוקית", 400)
            by_id = {system.id: system for system in process_systems}
            if any(system_id not in by_id for system_id in requested_ids):
                return [], process_id, (
                    "אחת המערכות אינה שייכת לתהליך",
                    400,
                )
            systems = [by_id[system_id] for system_id in requested_ids]
        else:
            systems = process_systems
    else:
        process_id = None
        requested_ids = normalize_system_ids(data.get("system_ids", []))
        if requested_ids is None:
            return [], None, ("רשימת המערכות אינה חוקית", 400)
        systems = get_systems(db, requested_ids)
        found_ids = {system.id for system in systems}
        # An unknown or inactive requested system is an error, not a silent
        # skip — the caller must not believe every requested system ran.
        if any(system_id not in found_ids for system_id in requested_ids):
            return [], None, ("אחת המערכות שנבחרו לא נמצאה", 404)
        if any(not system.is_active for system in systems):
            return [], None, ("אחת המערכות שנבחרו אינה פעילה", 400)
    if not systems:
        return [], process_id, ("לא נבחרו מערכות לבדיקה", 400)
    return systems, process_id, None


def resolve_pod_selections(
    db,
    systems: list[System],
    data: dict,
    process_id: int | None,
) -> dict[int, list[str] | None]:
    selections: dict[int, list[str] | None] = {}
    raw_selections = data.get("pod_selections")
    manual_selections = raw_selections is not None
    if manual_selections and not isinstance(raw_selections, dict):
        raise ValueError("בחירת הפודים אינה חוקית")

    by_id = {system.id: system for system in systems}
    for system in systems:
        if system.connection_type != "OPENSHIFT_PODS":
            continue
        selected_names = None
        if manual_selections:
            selected_names = raw_selections.get(str(system.id))
            if selected_names is None:
                selected_names = raw_selections.get(system.id)
        elif process_id:
            selected_names = PodResultService.selected_for_process(
                db,
                process_id,
                system.id,
            )
        selections[system.id] = (
            normalize_pod_names(db, system.id, selected_names)
            if selected_names is not None
            else None
        )

    if not manual_selections:
        return selections

    for raw_system_id in raw_selections:
        try:
            system_id = int(raw_system_id)
        except (TypeError, ValueError) as exc:
            raise ValueError("מזהה מערכת לבחירת פודים אינו חוקי") from exc
        system = by_id.get(system_id)
        if system is None or system.connection_type != "OPENSHIFT_PODS":
            raise ValueError("בחירת פודים מותרת רק למערכת OpenShift שנבחרה לבדיקה")
    return selections


def normalize_pod_names(db, system_id: int, raw_names) -> list[str]:
    if not isinstance(raw_names, list) or not raw_names:
        raise ValueError("יש לבחור לפחות Pod אחד")
    available = {
        pod["name"]
        for pod in PodResultService.list_for_system(db, system_id)
    }
    names = list(dict.fromkeys(
        str(name).strip() for name in raw_names if str(name).strip()
    ))
    if not names or any(name not in available for name in names):
        raise ValueError("אחד הפודים שנבחרו אינו קיים במערכת")
    return names


def pod_count_map(
    db,
    systems: list[System],
    pod_selections: dict[int, list[str] | None],
) -> dict[int, int]:
    """Expected pod count per system, so clients can weight run progress.

    A pod-scoped check counts the selected pods; an unscoped OpenShift check
    counts the stored pod list from the last check (0 when never checked).
    """
    counts: dict[int, int] = {}
    for system in systems:
        if system.connection_type != "OPENSHIFT_PODS":
            counts[system.id] = 0
            continue
        selected = pod_selections.get(system.id)
        counts[system.id] = (
            len(selected)
            if selected
            else len(PodResultService.list_for_system(db, system.id))
        )
    return counts


def run_start_payload(db, run, systems, pod_selections) -> dict:
    """The response body every run-start endpoint returns to the client."""
    pod_counts = pod_count_map(db, systems, pod_selections)
    return {
        "run_id": run.id,
        "process_id": run.process_id,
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
    }


def normalize_system_ids(ids) -> list[int] | None:
    try:
        return list(dict.fromkeys(int(value) for value in ids))
    except (TypeError, ValueError):
        return None


def set_process_systems(
    db,
    process: Process,
    ids,
    pod_selections=None,
) -> None:
    systems = get_systems(db, ids)
    process.systems = systems
    db.flush()
    order_by_id = {system.id: index for index, system in enumerate(systems)}
    links = db.scalars(
        select(ProcessSystem).where(ProcessSystem.process_id == process.id)
    )
    for link in links:
        link.display_order = order_by_id[link.system_id]
    # Selections for systems that are no longer linked must not survive:
    # they would silently re-scope checks if the system is ever re-added.
    stale = delete(ProcessPodSelection).where(
        ProcessPodSelection.process_id == process.id
    )
    if order_by_id:
        stale = stale.where(
            ProcessPodSelection.system_id.not_in(list(order_by_id))
        )
    db.execute(stale)
    if pod_selections is None:
        return
    if not isinstance(pod_selections, dict):
        raise ValueError("בחירת הפודים אינה חוקית")
    by_id = {system.id: system for system in systems}
    normalized: dict[int, list[str]] = {}
    for raw_system_id, raw_names in pod_selections.items():
        try:
            system_id = int(raw_system_id)
        except (TypeError, ValueError) as exc:
            raise ValueError("מזהה מערכת לבחירת פודים אינו חוקי") from exc
        system = by_id.get(system_id)
        if system is None or system.connection_type != "OPENSHIFT_PODS":
            raise ValueError("בחירת פודים מותרת רק למערכת OpenShift בתהליך")
        normalized[system_id] = normalize_pod_names(db, system_id, raw_names)
    PodResultService.replace_process_selections(
        db,
        process.id,
        normalized,
    )
