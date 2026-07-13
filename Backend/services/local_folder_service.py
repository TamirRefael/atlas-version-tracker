from __future__ import annotations

import re
from pathlib import Path

from Backend.services.result import CheckResult


class LocalFolderService:
    VERSION_PATTERN = re.compile(r"^\d+(?:\.\d+)+(?:[-+._a-zA-Z0-9]*)?$")

    def check(self, system) -> CheckResult:
        try:
            path = Path(system.local_path)
            if not path.exists() or not path.is_dir():
                raise FileNotFoundError(f"התיקייה אינה קיימת: {path}")
            candidates = [
                item.name for item in path.iterdir()
                if item.is_dir() and self.VERSION_PATTERN.match(item.name)
            ]
            if not candidates:
                raise ValueError("לא נמצאו תיקיות גרסה")
            latest = max(candidates, key=self._version_key)
            return CheckResult(
                "success",
                version=latest,
                versions=[latest],
                message="הבדיקה הושלמה",
            )
        except Exception as exc:
            return CheckResult("failed", message=str(exc))

    @staticmethod
    def _version_key(value: str) -> tuple:
        # Numeric parts rank above the end-of-version marker (1, 0, "") and
        # pre-release suffixes rank below it, so "1.2.0" > "1.2.0-rc1"
        # while "1.2.0.1" > "1.2.0".
        parts: list[tuple] = []
        for part in re.split(r"[.\-+_]", value):
            if part.isdigit():
                parts.append((2, int(part), ""))
            else:
                parts.append((0, 0, part.lower()))
        parts.append((1, 0, ""))
        return tuple(parts)
