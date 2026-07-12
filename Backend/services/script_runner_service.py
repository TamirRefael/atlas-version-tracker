from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from Backend.services.result import CheckResult


class ScriptRunnerService:
    def __init__(self, scripts_dir: Path, timeout: int = 60):
        self.scripts_dir = scripts_dir.resolve()
        self.timeout = timeout

    def discover(self) -> list[str]:
        self.scripts_dir.mkdir(parents=True, exist_ok=True)
        return sorted(
            path.name for path in self.scripts_dir.glob("*.py")
            if not path.name.startswith("_")
        )

    def check(self, system) -> CheckResult:
        raw_output = ""
        try:
            script_path = self._resolve_script(system.script_path)
            env = os.environ.copy()
            env["ATLAS_SYSTEM_CONFIG"] = json.dumps(
                system.to_dict(), ensure_ascii=False
            )
            completed = subprocess.run(
                [sys.executable, str(script_path)],
                cwd=str(self.scripts_dir),
                env=env,
                capture_output=True,
                text=True,
                timeout=self.timeout,
                check=False,
            )
            raw_output = completed.stdout.strip()
            if completed.stderr.strip():
                raw_output = (
                    f"{raw_output}\n\nSTDERR:\n{completed.stderr.strip()}"
                    if raw_output
                    else completed.stderr.strip()
                )
            if not completed.stdout.strip():
                raise ValueError(completed.stderr.strip() or "הסקריפט לא החזיר JSON")
            payload = self._extract_result(completed.stdout)
            versions = self._normalize_versions(payload)
            pod_results = self._normalize_pod_results(payload)
            if (
                payload["status"] in {"success", "partial", "sa"}
                and not versions
                and not pod_results
            ):
                raise ValueError("פלט הצלחה חסר שדה version")
            payload_raw_output = str(payload.get("raw_output", "")).strip()
            if payload_raw_output:
                raw_output = payload_raw_output
            if completed.stderr.strip():
                raw_output = (
                    f"{raw_output}\n\nSTDERR:\n{completed.stderr.strip()}"
                    if raw_output
                    else completed.stderr.strip()
                )
            return CheckResult(
                payload["status"],
                version=" | ".join(versions) if versions else None,
                versions=versions,
                pod_results=pod_results,
                message=str(payload.get("message", "")),
                raw_output=raw_output,
            )
        except subprocess.TimeoutExpired:
            return CheckResult(
                "failed",
                message=f"הסקריפט חרג מזמן ההמתנה ({self.timeout} שניות)",
            )
        except Exception as exc:
            return CheckResult(
                "failed",
                message=str(exc),
                raw_output=raw_output,
            )

    @staticmethod
    def _extract_result(stdout: str) -> dict:
        """Return the last valid Atlas JSON object, tolerating legacy log lines."""
        decoder = json.JSONDecoder()
        candidates: list[tuple[int, dict]] = []
        for index, character in enumerate(stdout):
            if character != "{":
                continue
            try:
                payload, _end = decoder.raw_decode(stdout, index)
            except json.JSONDecodeError:
                continue
            if (
                isinstance(payload, dict)
                and payload.get("status") in {
                    "success", "partial", "failed", "sa"
                }
            ):
                candidates.append((index, payload))
        if not candidates:
            raise ValueError("פלט הסקריפט אינו כולל אובייקט JSON תקין של Atlas")
        return max(candidates, key=lambda item: item[0])[1]

    @staticmethod
    def _normalize_versions(payload: dict) -> list[str]:
        raw_versions = payload.get("versions")
        if not isinstance(raw_versions, list):
            raw_versions = (
                [payload["version"]]
                if payload.get("version") is not None
                else []
            )
        versions = []
        for value in raw_versions:
            version = str(value).strip()
            if version and version not in versions:
                versions.append(version)
        return versions

    @staticmethod
    def _normalize_pod_results(payload: dict) -> list[dict]:
        raw_results = payload.get("pod_results")
        if not isinstance(raw_results, list):
            return []
        results = []
        for value in raw_results:
            if not isinstance(value, dict):
                continue
            name = str(value.get("name", "")).strip()
            if not name:
                continue
            results.append({
                "name": name,
                "type": "pod",
                "version": (
                    str(value["version"]).strip()
                    if value.get("version") is not None
                    else None
                ),
                "status": str(value.get("status", "not_checked")),
                "message": str(value.get("message", "")),
            })
        return results

    def _resolve_script(self, script_path: str | None) -> Path:
        raw_path = Path((script_path or "").strip())
        if not raw_path.name:
            raise ValueError("לא הוגדר שם סקריפט")
        candidate = (
            raw_path.resolve()
            if raw_path.is_absolute()
            else (self.scripts_dir / raw_path).resolve()
        )
        if (
            not candidate.is_relative_to(self.scripts_dir)
            or candidate.suffix.lower() != ".py"
        ):
            raise ValueError("נתיב הסקריפט אינו חוקי")
        if not candidate.exists():
            raise FileNotFoundError(f"הסקריפט לא נמצא: {raw_path}")
        return candidate
