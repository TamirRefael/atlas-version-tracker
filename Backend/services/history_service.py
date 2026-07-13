from __future__ import annotations

from Backend.models import VersionHistory
from Backend.services.result import SUCCESS_STATUSES


class HistoryService:
    @staticmethod
    def rows_with_pods(_session, history_items: list[VersionHistory]) -> list[dict]:
        # Historical rows are returned exactly as they were recorded. Legacy
        # OpenShift parent rows (pod_name is NULL) must not be expanded with
        # the pods' *current* state — that would rewrite history and hide
        # failed checks that produced no pod rows.
        return [item.to_dict() for item in history_items]

    @staticmethod
    def record(
        session,
        system,
        result,
        execution_id: int,
        duration_ms: int,
        process_id=None,
        previous_pod_versions: dict[str, str | None] | None = None,
    ) -> VersionHistory:
        is_openshift = system.connection_type == "OPENSHIFT_PODS"
        if is_openshift and result.pod_results:
            histories = []
            previous_pod_versions = previous_pod_versions or {}
            for pod in result.pod_results:
                pod_name = str(pod.get("name", "")).strip()
                if not pod_name:
                    continue
                new_version = (
                    str(pod["version"]).strip()
                    if pod.get("version") is not None
                    else None
                )
                previous = previous_pod_versions.get(pod_name)
                # Pod dicts that already passed through the stored state
                # carry the authoritative is_changed; recompute otherwise.
                changed = pod.get("is_changed")
                if changed is None:
                    changed = (
                        previous is not None
                        and new_version is not None
                        and previous != new_version
                    )
                changed = bool(changed)
                history = VersionHistory(
                    system_id=system.id,
                    process_id=process_id,
                    execution_id=execution_id,
                    previous_version=previous,
                    new_version=new_version,
                    pod_name=pod_name,
                    status=str(pod.get("status") or result.status),
                    is_changed=changed,
                    message=str(pod.get("message") or result.message or ""),
                    system_name_snapshot=system.system_name,
                    subsystem_snapshot=system.subsystem_name,
                    connection_type_snapshot=system.connection_type,
                    duration_ms=duration_ms,
                )
                session.add(history)
                histories.append(history)
            if histories:
                return histories[0]

        previous = None if is_openshift else system.latest_version
        changed = (
            result.status in SUCCESS_STATUSES
            and previous is not None
            and result.version is not None
            and previous != result.version
        )
        history = VersionHistory(
            system_id=system.id,
            process_id=process_id,
            execution_id=execution_id,
            previous_version=previous,
            new_version=None if is_openshift else result.version,
            pod_name=None,
            status=result.status,
            is_changed=changed,
            message=result.message,
            system_name_snapshot=system.system_name,
            subsystem_snapshot=system.subsystem_name,
            connection_type_snapshot=system.connection_type,
            duration_ms=duration_ms,
        )
        session.add(history)
        return history
