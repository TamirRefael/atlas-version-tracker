from __future__ import annotations

import ast
import json
import re
from collections.abc import Iterable


VERSION_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_.])v?(\d+(?:\.\d+)+(?:[-+][A-Za-z0-9.-]+)?)",
    re.IGNORECASE,
)


def unique_versions(values: Iterable[str]) -> list[str]:
    versions = []
    for value in values:
        normalized = str(value).strip()
        if normalized[:1].lower() == "v" and normalized[1:2].isdigit():
            normalized = normalized[1:]
        if normalized and normalized not in versions:
            versions.append(normalized)
    return versions


def versions_from_line(line: str) -> list[str]:
    return unique_versions(match.group(1) for match in VERSION_PATTERN.finditer(line))


def parse_final_version(output: str) -> str:
    for line in reversed(output.splitlines()):
        versions = versions_from_line(line)
        if versions:
            return versions[-1]
    raise ValueError("Version was not found in output")


def parse_system_a_output(output: str) -> list[str]:
    match = re.search(
        r"(?:Galaxy|SystemA)\s+Version\s*:\s*(v?\d+(?:\.\d+)+)",
        output,
        re.IGNORECASE,
    )
    return [unique_versions([match.group(1)])[0] if match else parse_final_version(output)]


def parse_system_e_output(output: str) -> list[str]:
    versions = []
    for line in output.splitlines():
        match = re.match(
            r"^\s*[^:\r\n]+:\s*(v?\d+(?:\.\d+)+(?:[-+][A-Za-z0-9.-]+)?)\s*$",
            line,
            re.IGNORECASE,
        )
        if match:
            versions.append(match.group(1))
    versions = unique_versions(versions)
    if not versions:
        raise ValueError("No successful versions were found in URL output")
    return versions


def parse_system_c_output(output: str) -> list[str]:
    return [parse_final_version(output)]


def parse_system_d1_output(output: str) -> list[str]:
    match = re.search(
        r"ErezConnLayer-v(\d+(?:\.\d+)+(?:[-+][A-Za-z0-9.-]+)?)",
        output,
        re.IGNORECASE,
    )
    return [match.group(1) if match else parse_final_version(output)]


def parse_system_d2_output(output: str) -> list[str]:
    return [parse_final_version(output)]


def parse_pod_payload(output: str) -> str:
    try:
        value = json.loads(output)
    except json.JSONDecodeError:
        try:
            value = ast.literal_eval(output)
        except (SyntaxError, ValueError):
            value = None
    if isinstance(value, dict) and value.get("version") is not None:
        return str(value["version"]).strip()

    match = re.search(r"<version>\s*([^<]+?)\s*</version>", output)
    if match:
        return match.group(1).strip()
    raise ValueError("Version was not found in pod output")


def parse_system_b_output(output: str) -> list[str]:
    versions = []
    for line in output.splitlines():
        match = re.search(
            r"\|\s*(v?\d+(?:\.\d+)+(?:[-+][A-Za-z0-9.-]+)?)\s*(?:\||$)",
            line,
            re.IGNORECASE,
        )
        if match:
            versions.append(match.group(1))
    versions = unique_versions(versions)
    if versions:
        return versions

    return [unique_versions([parse_pod_payload(output)])[0]]


def select_subsystem_versions(
    records: list[tuple[str, str]],
    subsystem_name: str | None,
) -> list[str]:
    requested = (subsystem_name or "").strip().lower().replace("_", "-")
    selected = records
    if requested:
        matching = [
            record
            for record in records
            if requested in record[0].lower().replace("_", "-")
        ]
        if matching:
            selected = matching
    return unique_versions(version for _name, version in selected)
