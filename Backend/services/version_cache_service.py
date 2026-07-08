from __future__ import annotations

from Backend.services.result import CheckResult
from Backend.services.pod_result_service import PodResultService
from Backend.services.timezone_service import as_utc, utc_now


class VersionCacheService:
    """Read-only access to values already stored on System rows."""

    def __init__(self, cache_seconds: int = 20):
        self.cache_seconds = max(0, int(cache_seconds))

    def is_recent(self, system) -> bool:
        if self.cache_seconds <= 0 or system.last_checked_at is None:
            return False
        checked_at = as_utc(system.last_checked_at)
        if checked_at is None:
            return False
        age = (utc_now() - checked_at).total_seconds()
        return 0 <= age <= self.cache_seconds

    def recent_system_ids(self, systems) -> list[int]:
        return [system.id for system in systems if self.is_recent(system)]

    @staticmethod
    def stored_results(
        systems,
        session=None,
        process_id: int | None = None,
        pod_selections: dict[int, list[str] | None] | None = None,
    ) -> list[dict]:
        results = []
        for system in systems:
            is_openshift = system.connection_type == "OPENSHIFT_PODS"
            pod_results = (
                PodResultService.list_for_system(session, system.id)
                if is_openshift and session is not None
                else []
            )
            if is_openshift and session is not None:
                selected = (
                    pod_selections.get(system.id)
                    if pod_selections is not None
                    else (
                        PodResultService.selected_for_process(
                            session,
                            process_id,
                            system.id,
                        )
                        if process_id
                        else None
                    )
                )
                if selected is not None:
                    selected_set = set(selected)
                    pod_results = [
                        pod for pod in pod_results
                        if pod["name"] in selected_set
                    ]
            result = CheckResult(
                status=system.last_status,
                version=None if is_openshift else system.latest_version,
                versions=[] if is_openshift else [
                    version.strip()
                    for version in (system.latest_version or "").split(" | ")
                    if version.strip()
                ],
                pod_results=pod_results,
                message="נעשה שימוש בתוצאות האחרונות. לא בוצעה בדיקה חדשה.",
                cached=True,
            )
            results.append({
                **system.to_dict(),
                **result.to_dict(),
                "previous_version": (
                    None if is_openshift else system.latest_version
                ),
                "is_changed": (
                    any(pod.get("is_changed") for pod in pod_results)
                    if is_openshift
                    else False
                ),
                "duration_ms": 0,
                "execution_id": None,
            })
        return results
