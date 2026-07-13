from __future__ import annotations

import json
import re


# Matches version-like tokens such as 1.6.0, v2.7.5, 17.3.0-rc1.
VERSION_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_.])v?(\d+(?:\.\d+)+(?:[-+][A-Za-z0-9.-]+)?)",
    re.IGNORECASE,
)


def extract_version(text: str) -> str | None:
    """Return the first version-like token in the output, if any.

    Used by the PLAIN parser so that outputs like "ErezConnLayer-v2.7.5"
    yield "2.7.5" instead of the whole line, matching how the original
    check scripts reported bare version numbers.
    """
    match = VERSION_PATTERN.search(text)
    return match.group(1).strip() if match else None


def parse_with_dsl(
    output: str,
    parser_type: str,
    *,
    not_found_error: str,
) -> str | None:
    """Shared handling of the JSON:/REGEX: parser prefixes.

    Returns None for PLAIN (or empty) parser types so each connection
    service can apply its own PLAIN fallback.
    """
    parser_type = parser_type or ""
    if parser_type.startswith("JSON:"):
        return parse_json_path(output, parser_type[5:])
    if parser_type.startswith("REGEX:"):
        match = re.search(parser_type[6:], output)
        if not match:
            raise ValueError(not_found_error)
        return match.group(1) if match.groups() else match.group(0)
    return None


def parse_json_path(body: str, path: str) -> str:
    """Walk a dotted JSON path, supporting list indices (e.g. items.0.tag)."""
    try:
        value = json.loads(body)
    except json.JSONDecodeError as exc:
        raise ValueError("התשובה אינה JSON תקין") from exc
    for key in path.split("."):
        if isinstance(value, list):
            try:
                value = value[int(key)]
            except (ValueError, IndexError) as exc:
                raise ValueError(
                    f"הנתיב JSON:{path} לא נמצא בתשובה"
                ) from exc
        elif isinstance(value, dict) and key in value:
            value = value[key]
        else:
            raise ValueError(f"הנתיב JSON:{path} לא נמצא בתשובה")
    return str(value)
