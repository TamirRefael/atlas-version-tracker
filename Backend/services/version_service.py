from __future__ import annotations

import logging
from time import perf_counter

from Backend.models import Process, VersionCheckRun
from Backend.services.history_service import HistoryService
from Backend.services.local_folder_service import LocalFolderService
from Backend.services.manual_version_service import ManualVersionService
from Backend.services.openshift_service import OpenShiftService
from Backend.services.pod_result_service import PodResultService
from Backend.services.result import CheckResult
from Backend.services.timezone_service import utc_now
from Backend.services.secret_service import SecretService
from Backend.services.ssh_service import SSHService
from Backend.services.system_config import SystemConfig
from Backend.services.url_service import URLService


logger = logging.getLogger("atlas.checks")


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
        results = [
            self.check_system(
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
            )
            for system in systems
        ]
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
            is_openshift = system.connection_type == "OPENSHIFT_PODS"
            return {
                **system.to_dict(),
                "status": "not_checked",
                "version": None if is_openshift else system.latest_version,
                "versions": [] if is_openshift else [
                    version.strip()
                    for version in (system.latest_version or "").split(" | ")
                    if version.strip()
                ],
                "pod_results": (
                    PodResultService.list_for_system(self.session, system.id)
                    if is_openshift
                    else []
                ),
                "message": "מערכת לא פעילה",
                "raw_output": "",
                "previous_version": (
                    None if is_openshift else system.latest_version
                ),
                "is_changed": False,
                "duration_ms": 0,
                "execution_id": execution_id,
                "cached": False,
            }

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
        history = HistoryService.record(
            self.session,
            system,
            result,
            execution_id=execution_id,
            duration_ms=duration_ms,
            process_id=process_id,
            is_changed_override=pod_changed if is_openshift else None,
            previous_pod_versions=previous_pod_versions,
        )
        if is_openshift:
            system.latest_version = None
        elif result.status in {"success", "sa"}:
            system.latest_version = result.version
        system.last_status = result.status
        system.last_checked_at = utc_now()
        self.session.commit()
        return self._result_payload(
            system,
            result,
            execution_id,
            duration_ms,
            previous_version=history.previous_version,
            is_changed=history.is_changed,
            pod_results=(
                result.pod_results
                if is_openshift
                else result.pod_results
            ),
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
            status in {"success", "sa"} for status in statuses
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
            script_path=system.script_path,
            description=system.description,
            manual_version=system.manual_version,
            ssl_verify=system.ssl_verify,
            selected_pods=(
                tuple(selected_pods)
                if selected_pods is not None
                else None
            ),
        )
