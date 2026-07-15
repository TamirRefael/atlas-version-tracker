from __future__ import annotations

import logging
from threading import Lock
from time import perf_counter

from Backend.models import Process, VersionCheckRun
from Backend.services.history_service import HistoryService
from Backend.services.local_folder_service import LocalFolderService
from Backend.services.manual_version_service import ManualVersionService
from Backend.services.openshift_service import OpenShiftService
from Backend.services.pod_result_service import PodResultService
from Backend.services.result import CheckResult, SUCCESS_STATUSES
from Backend.services.timezone_service import utc_now
from Backend.services.secret_service import SecretService
from Backend.services.ssh_service import SSHService
from Backend.services.system_config import SystemConfig
from Backend.services.url_service import URLService
from Backend.services.version_cache_service import VersionCacheService


logger = logging.getLogger("atlas.checks")

# Serializes checks of the same system across threads (user-driven runs vs
# the auto-check scheduler), so both cannot record history against the same
# "previous" state and duplicate change events.
_system_locks: dict[int, Lock] = {}
_locks_registry_lock = Lock()


def _lock_for_system(system_id: int) -> Lock:
    with _locks_registry_lock:
        lock = _system_locks.get(system_id)
        if lock is None:
            lock = _system_locks[system_id] = Lock()
        return lock


class VersionService:
    def __init__(self, session, config):
        self.session = session
        self.secret_service = SecretService(config["ENCRYPTION_KEY"])
        self.services = {
            "SSH_COMMAND": SSHService(
                config["SSH_STRICT_HOST_KEYS"], config["REQUEST_TIMEOUT"]
            ),
            "URL_VERSION": URLService(config["REQUEST_TIMEOUT"]),
            "LOCAL_FOLDER_VERSION": LocalFolderService(),
            "OPENSHIFT_PODS": OpenShiftService(config["REQUEST_TIMEOUT"]),
            "MANUAL_VERSION": ManualVersionService(),
        }

    def check_systems(
        self,
        systems,
        process_id=None,
        initiated_by: str = "user",
        notes: str | None = None,
        pod_selections: dict[int, list[str] | None] | None = None,
    ) -> list[dict]:
        run = self.start_run(process_id, initiated_by, notes)
        results: list[dict] = []
        try:
            for system in systems:
                results.append(self.check_system(
                    system,
                    execution_id=run.id,
                    process_id=process_id,
                    selected_pods=(
                        pod_selections.get(system.id)
                        if pod_selections is not None
                        else PodResultService.selected_for_process(
                            self.session,
                            process_id,
                            system.id,
                        )
                    ) if system.connection_type == "OPENSHIFT_PODS" else None,
                ))
        except Exception:
            # Provider errors are handled inside check_system; reaching here
            # means a DB-level failure. Finalize the run as partial instead
            # of leaving it "running" forever.
            try:
                self.session.rollback()
                self.finish_run(
                    run.id,
                    [result["status"] for result in results],
                    total=len(systems),
                )
            except Exception:
                logger.exception("סגירת הרצה %d לאחר כשל נכשלה", run.id)
            raise
        self.finish_run(
            run.id,
            [result["status"] for result in results],
            total=len(systems),
        )
        return results

    def start_run(
        self,
        process_id: int | None = None,
        initiated_by: str = "user",
        notes: str | None = None,
    ) -> VersionCheckRun:
        run = VersionCheckRun(
            process_id=process_id,
            status="running",
            initiated_by=initiated_by,
            notes=notes or None,
        )
        self.session.add(run)
        self.session.commit()
        return run

    def check_system(
        self,
        system,
        execution_id: int,
        process_id: int | None = None,
        selected_pods: list[str] | None = None,
        message_override: str | None = None,
        allow_inactive: bool = False,
    ) -> dict:
        if not system.is_active and not allow_inactive:
            # Same stored-values payload the cache service builds, with the
            # skip-specific fields overridden.
            payload = VersionCacheService.stored_results(
                [system], self.session
            )[0]
            payload.update({
                "status": "not_checked",
                "message": "מערכת לא פעילה",
                "is_changed": False,
                "cached": False,
                "execution_id": execution_id,
            })
            return payload

        # Serialize per system so a user-driven check and the auto-check
        # scheduler cannot interleave on the same "previous" state.
        with _lock_for_system(system.id):
            return self._check_system_locked(
                system,
                execution_id,
                process_id,
                selected_pods,
                message_override,
            )

    def _check_system_locked(
        self,
        system,
        execution_id: int,
        process_id: int | None,
        selected_pods: list[str] | None,
        message_override: str | None,
    ) -> dict:
        started = perf_counter()
        provider = self.services.get(system.connection_type)
        if provider is None:
            result = CheckResult("failed", message="סוג התחברות אינו נתמך")
        else:
            try:
                result = provider.check(
                    self._runtime_config(system, selected_pods)
                )
                if message_override is not None:
                    result.message = message_override
            except Exception as exc:
                result = CheckResult("failed", message=str(exc))
        duration_ms = max(0, round((perf_counter() - started) * 1000))
        if result.status == "failed":
            logger.warning(
                "בדיקת %s / %s נכשלה: %s",
                system.system_name,
                system.subsystem_name,
                result.message,
            )
        is_openshift = system.connection_type == "OPENSHIFT_PODS"
        pod_changed = False
        previous_pod_versions = {}
        if is_openshift:
            previous_pod_versions = {
                pod["name"]: pod.get("version")
                for pod in PodResultService.list_for_system(self.session, system.id)
            }
            result.version = None
            result.versions = []
            if not result.pod_results and result.status == "failed":
                fallback_pods = (
                    list(selected_pods)
                    if selected_pods is not None
                    else list(previous_pod_versions)
                )
                result.pod_results = [
                    {
                        "name": pod_name,
                        "type": "pod",
                        "version": previous_pod_versions.get(pod_name),
                        "status": "failed",
                        "message": result.message,
                    }
                    for pod_name in fallback_pods
                ]
            if result.pod_results:
                pod_changed = PodResultService.apply_results(
                    self.session,
                    system.id,
                    result.pod_results,
                    replace_all=selected_pods is None,
                )
                # Replace the raw provider dicts with the stored states so
                # the live payload carries per-pod is_changed flags — the UI
                # and exports read them from the response.
                stored_by_name = {
                    pod["name"]: pod
                    for pod in PodResultService.list_for_system(
                        self.session, system.id
                    )
                }
                result.pod_results = [
                    stored_by_name.get(
                        str(pod.get("name", "")).strip(), pod
                    )
                    for pod in result.pod_results
                ]
                # The overall system status must reflect *all* the system's
                # pods, not only the (possibly pod-scoped) subset checked now.
                # A run that re-checked only healthy pods must not flip a
                # system whose other pods failed earlier back to "success".
                result.status = self._aggregate_pod_status(
                    pod.get("status") for pod in stored_by_name.values()
                )
        history = HistoryService.record(
            self.session,
            system,
            result,
            execution_id=execution_id,
            duration_ms=duration_ms,
            process_id=process_id,
            previous_pod_versions=previous_pod_versions,
        )
        if is_openshift:
            system.latest_version = None
        elif result.status in SUCCESS_STATUSES:
            system.latest_version = result.version
        system.last_status = result.status
        system.last_checked_at = utc_now()
        self.session.commit()
        return self._result_payload(
            system,
            result,
            execution_id,
            duration_ms,
            previous_version=(
                None if is_openshift else history.previous_version
            ),
            # An OpenShift check changed when *any* pod changed — not when
            # the first recorded pod happened to change.
            is_changed=pod_changed if is_openshift else history.is_changed,
            pod_results=result.pod_results,
        )

    def finish_run(
        self,
        execution_id: int,
        statuses: list[str],
        total: int,
    ) -> VersionCheckRun | None:
        run = self.session.get(VersionCheckRun, execution_id)
        if run is None:
            return None
        finished_at = utc_now()
        run.finished_at = finished_at
        if len(statuses) < total:
            run.status = "partial"
        elif statuses and all(
            status in SUCCESS_STATUSES for status in statuses
        ):
            run.status = "success"
        elif statuses and all(status == "failed" for status in statuses):
            run.status = "failed"
        else:
            run.status = "partial"
        if run.process_id:
            process = self.session.get(Process, run.process_id)
            if process:
                process.last_run_at = finished_at
        self.session.commit()
        logger.info(
            "הרצת בדיקה %d הסתיימה בסטטוס %s (%d מתוך %d מערכות)",
            run.id,
            run.status,
            len(statuses),
            total,
        )
        return run

    @staticmethod
    def _aggregate_pod_status(statuses) -> str:
        """Overall OpenShift status from the full set of stored pod states.

        Mirrors OpenShiftService's per-check aggregation but is applied to
        every pod of the system: all success -> success, all failed -> failed,
        anything mixed (a healthy pod alongside a previously-failed one) ->
        partial.
        """
        values = [str(status or "not_checked") for status in statuses]
        if not values:
            return "failed"
        failed = {"failed", "error"}
        if all(value == "success" for value in values):
            return "success"
        if all(value in failed for value in values):
            return "failed"
        return "partial"

    @staticmethod
    def _result_payload(
        system,
        result: CheckResult,
        execution_id: int,
        duration_ms: int,
        previous_version: str | None,
        is_changed: bool,
        pod_results: list[dict],
    ) -> dict:
        return {
            **system.to_dict(),
            "status": result.status,
            "version": result.version,
            "versions": result.versions or (
                [result.version] if result.version else []
            ),
            "pod_results": pod_results,
            "message": result.message,
            "raw_output": result.raw_output,
            "previous_version": previous_version,
            "is_changed": is_changed,
            "duration_ms": duration_ms,
            "execution_id": execution_id,
            "cached": result.cached,
        }

    def _runtime_config(
        self,
        system,
        selected_pods: list[str] | None = None,
    ) -> SystemConfig:
        """Decrypt credentials only at the service boundary."""
        return SystemConfig(
            id=system.id,
            system_name=system.system_name,
            subsystem_name=system.subsystem_name,
            connection_type=system.connection_type,
            host=system.host,
            port=system.port or 22,
            url=system.url,
            local_path=system.local_path,
            namespace=system.namespace,
            username=system.username,
            password=self.secret_service.decrypt(system.password),
            token=self.secret_service.decrypt(system.token),
            command=system.command,
            parser_type=system.parser_type,
            description=system.description,
            manual_version=system.manual_version,
            ssl_verify=system.ssl_verify,
            selected_pods=(
                tuple(selected_pods)
                if selected_pods is not None
                else None
            ),
        )
