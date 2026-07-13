from __future__ import annotations

import socket
import ssl
from urllib.request import Request, urlopen

from Backend.services.result import CheckResult
from Backend.services.version_parsing import extract_version, parse_with_dsl


class URLService:
    def __init__(self, timeout: int = 15):
        self.timeout = timeout

    def check(self, system) -> CheckResult:
        try:
            request = Request(system.url, headers={"Accept": "application/json, text/plain"})
            if system.token:
                request.add_header("Authorization", f"Bearer {system.token}")
            context = (
                ssl.create_default_context()
                if system.ssl_verify
                else ssl._create_unverified_context()
            )
            with urlopen(request, timeout=self.timeout, context=context) as response:
                body = response.read().decode("utf-8", errors="replace")
            version = self._parse(body, system.parser_type or "PLAIN")
            return CheckResult(
                "success",
                version=version,
                versions=[version],
                message="הבדיקה הושלמה",
                raw_output=body,
            )
        except (TimeoutError, socket.timeout):
            return CheckResult("failed", message="בקשת ה־URL חרגה מזמן ההמתנה")
        except Exception as exc:
            return CheckResult("failed", message=str(exc))

    @staticmethod
    def _parse(body: str, parser_type: str) -> str:
        parsed = parse_with_dsl(
            body,
            parser_type,
            not_found_error="לא נמצאה גרסה בתשובת השרת",
        )
        if parsed is not None:
            return parsed
        value = body.strip()
        if not value:
            raise ValueError("השרת החזיר תשובה ריקה")
        # PLAIN: prefer a bare version number from the response body
        # (e.g. a version.html build line) over returning the whole first line.
        return extract_version(value) or value.splitlines()[0]
