from __future__ import annotations

import re
import socket

from Backend.services.result import CheckResult
from Backend.services.version_parsing import extract_version


class SSHService:
    def __init__(self, strict_host_keys: bool = True, timeout: int = 15):
        self.strict_host_keys = strict_host_keys
        self.timeout = timeout

    def check(self, system) -> CheckResult:
        try:
            import paramiko

            client = paramiko.SSHClient()
            if self.strict_host_keys:
                client.load_system_host_keys()
                client.set_missing_host_key_policy(paramiko.RejectPolicy())
            else:
                client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            client.connect(
                hostname=system.host,
                port=system.port or 22,
                username=system.username or None,
                password=system.password or None,
                timeout=self.timeout,
                banner_timeout=self.timeout,
                auth_timeout=self.timeout,
            )
            try:
                _stdin, stdout, stderr = client.exec_command(
                    system.command, timeout=self.timeout
                )
                output = stdout.read().decode("utf-8", errors="replace").strip()
                error = stderr.read().decode("utf-8", errors="replace").strip()
            finally:
                client.close()
            if error and not output:
                return CheckResult("failed", message=error)
            version = self._parse(output, system.parser_type or "PLAIN")
            return CheckResult(
                "success",
                version=version,
                versions=[version],
                message="הבדיקה הושלמה",
                raw_output=output,
            )
        except (TimeoutError, socket.timeout):
            return CheckResult("failed", message="החיבור ב־SSH חרג מזמן ההמתנה")
        except Exception as exc:
            return CheckResult("failed", message=str(exc))

    @staticmethod
    def _parse(output: str, parser_type: str) -> str:
        if parser_type.startswith("REGEX:"):
            match = re.search(parser_type[6:], output)
            if not match:
                raise ValueError("לא נמצאה גרסה בפלט הפקודה")
            return match.group(1) if match.groups() else match.group(0)
        if not output:
            raise ValueError("הפקודה החזירה פלט ריק")
        # PLAIN: prefer a bare version number (e.g. "Layer-v2.7.5" -> "2.7.5").
        # Outputs listing several components need a REGEX: parser to pick one.
        return extract_version(output) or output.splitlines()[0].strip()
