"""Small shared runtime for legacy Atlas scripts.

Every external script receives its system configuration through
ATLAS_SYSTEM_CONFIG and must print exactly one JSON object.
"""
from __future__ import annotations

import json
import os
import sys


def config() -> dict:
    raw = os.environ.get("ATLAS_SYSTEM_CONFIG", "{}")
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("ATLAS_SYSTEM_CONFIG must contain a JSON object")
    return value


def success(
    system: str,
    version: str | None = None,
    *,
    versions: list[str] | None = None,
    pod_results: list[dict] | None = None,
    raw_output: str = "",
    status: str = "success",
    message: str = "",
    connection_type: str = "",
) -> None:
    normalized = []
    for value in versions or ([version] if version is not None else []):
        text = str(value).strip()
        if text and text not in normalized:
            normalized.append(text)
    payload = {
        "status": status,
        "system": system,
        "version": " | ".join(normalized) if normalized else None,
        "versions": normalized,
        "pod_results": pod_results or [],
        "success": status in {"success", "sa"},
    }
    if raw_output:
        payload["raw_output"] = str(raw_output)
    if message:
        payload["message"] = str(message)
    if connection_type:
        payload["connection_type"] = str(connection_type)
    print(json.dumps(payload, ensure_ascii=False))


def failed(system: str, message: str) -> None:
    print(json.dumps(
        {"status": "failed", "system": system, "message": str(message)},
        ensure_ascii=False,
    ))


def run(main) -> None:
    system = "Unknown"
    try:
        values = config()
        system = values.get("system_name") or system
        result = main(values)
        raw_output = ""
        if isinstance(result, dict):
            versions = result.get("versions")
            if versions is None and result.get("version") is not None:
                versions = [result["version"]]
            raw_output = str(result.get("raw_output", ""))
            pod_results = result.get("pod_results") or []
            status = str(result.get("status") or "success")
            message = str(result.get("message") or "")
            connection_type = str(result.get("connection_type") or "")
        elif isinstance(result, (list, tuple)):
            versions = list(result)
            pod_results = []
            status = "success"
            message = ""
            connection_type = ""
        else:
            versions = [result]
            pod_results = []
            status = "success"
            message = ""
            connection_type = ""
        versions = [
            str(version).strip()
            for version in versions or []
            if version is not None and str(version).strip()
        ]
        if not versions and not pod_results:
            raise ValueError("Version was not found")
        success(
            system,
            versions=versions,
            pod_results=pod_results,
            raw_output=raw_output,
            status=status,
            message=message,
            connection_type=connection_type,
        )
    except Exception as exc:
        failed(system, str(exc))
        sys.exit(1)
