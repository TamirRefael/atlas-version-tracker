from __future__ import annotations

import ast
import json
import re

from Backend.services.result import CheckResult
from Backend.services.version_parsing import VERSION_PATTERN


class OpenShiftService:
    VERSION_PATTERN = VERSION_PATTERN
    DEFAULT_COMMANDS = (
        ("cat /usr/src/app/package.json", "package.json"),
        ("cat /pom.xml", "pom.xml"),
    )

    def __init__(self, timeout: int = 15):
        self.timeout = timeout

    def check(self, system) -> CheckResult:
        try:
            from kubernetes import client
            from kubernetes.stream import stream

            configuration = client.Configuration()
            configuration.host = system.host or system.url
            configuration.verify_ssl = system.ssl_verify
            configuration.api_key = {"authorization": f"Bearer {system.token}"}
            configuration.connection_pool_maxsize = 4
            api = client.CoreV1Api(client.ApiClient(configuration))
            pods = api.list_namespaced_pod(
                namespace=system.namespace,
                _request_timeout=self.timeout,
            ).items
            if system.selected_pods is not None:
                selected = set(system.selected_pods)
                pods = [
                    pod for pod in pods
                    if pod.metadata.name in selected
                ]
            if not pods:
                raise ValueError("לא נמצאו Pods ב־namespace")
            pod_results = []
            raw_outputs = []
            commands = self._commands(system.command)
            for pod in pods:
                version = None
                source = None
                pod_raw_outputs = []
                for command, command_source in commands:
                    try:
                        output = stream(
                            api.connect_get_namespaced_pod_exec,
                            name=pod.metadata.name,
                            namespace=system.namespace,
                            command=["sh", "-c", command],
                            stderr=True,
                            stdin=False,
                            stdout=True,
                            tty=False,
                            _request_timeout=self.timeout,
                        )
                        pod_raw_outputs.append(
                            f"{pod.metadata.name} | {command_source or command}:\n{output}"
                        )
                        version = self._parse_command_output(
                            output,
                            command_source,
                            system.parser_type or "PLAIN",
                        )
                        source = command_source or command
                        if version:
                            break
                    except Exception as exc:
                        pod_raw_outputs.append(
                            f"{pod.metadata.name} | {command_source or command}: Error - {exc}"
                        )
                if version:
                    pod_results.append({
                        "name": pod.metadata.name,
                        "type": "pod",
                        "version": version,
                        "status": "success",
                        "source": source,
                        "message": None,
                    })
                    raw_outputs.extend(pod_raw_outputs)
                else:
                    pod_results.append({
                        "name": pod.metadata.name,
                        "type": "pod",
                        "version": None,
                        "status": "error",
                        "source": None,
                        "message": "version not found",
                    })
                    raw_outputs.extend(pod_raw_outputs or [
                        f"{pod.metadata.name} | version not found"
                    ])
            statuses = [pod["status"] for pod in pod_results]
            failed_statuses = {"failed", "error"}
            status = (
                "success"
                if all(value == "success" for value in statuses)
                else "failed"
                if all(value in failed_statuses for value in statuses)
                else "partial"
            )
            return CheckResult(
                status,
                version=None,
                versions=[],
                pod_results=pod_results,
                message="הבדיקה הושלמה",
                raw_output="\n\n".join(raw_outputs),
            )
        except Exception as exc:
            if "timeout" in type(exc).__name__.lower() or "timed out" in str(exc).lower():
                return CheckResult(
                    "failed", message="בדיקת OpenShift חרגה מזמן ההמתנה"
                )
            return CheckResult("failed", message=str(exc))

    @staticmethod
    def _commands(command: str | None) -> list[tuple[str, str | None]]:
        lines = [
            line.strip()
            for line in (command or "").splitlines()
            if line.strip()
        ]
        if not lines:
            return list(OpenShiftService.DEFAULT_COMMANDS)
        return [
            (line, OpenShiftService._source_for_command(line))
            for line in lines
        ]

    @staticmethod
    def _source_for_command(command: str) -> str | None:
        if "/usr/src/app/package.json" in command:
            return "package.json"
        if "/pom.xml" in command:
            return "pom.xml"
        return None

    @classmethod
    def _parse_command_output(
        cls,
        output: str,
        source: str | None,
        parser_type: str,
    ) -> str:
        if source == "package.json":
            return cls._parse_package_json(output)
        if source == "pom.xml":
            return cls._parse_pom_xml(output)
        return cls._parse(output, parser_type)

    @staticmethod
    def _parse_package_json(output: str) -> str:
        try:
            data = json.loads(output)
        except json.JSONDecodeError:
            data = ast.literal_eval(output)
        version = data.get("version") if isinstance(data, dict) else None
        if version:
            return str(version).strip()
        raise ValueError("version not found")

    @staticmethod
    def _parse_pom_xml(output: str) -> str:
        match = re.search(r"<version>\s*([^<]+?)\s*</version>", output)
        if match:
            return match.group(1).strip()
        raise ValueError("version not found")

    @classmethod
    def _parse(cls, output: str, parser_type: str) -> str:
        if parser_type.startswith("JSON:"):
            value = json.loads(output)
            for key in parser_type[5:].split("."):
                value = value[key]
            return str(value)
        if parser_type.startswith("REGEX:"):
            match = re.search(parser_type[6:], output)
            if not match:
                raise ValueError("לא נמצאה גרסה בפלט ה־Pod")
            return match.group(1) if match.groups() else match.group(0)
        try:
            return cls._parse_package_json(output)
        except Exception:
            pass
        try:
            return cls._parse_pom_xml(output)
        except Exception:
            pass
        match = cls.VERSION_PATTERN.search(output)
        if match:
            return match.group(1).strip()
        raise ValueError("version not found")
