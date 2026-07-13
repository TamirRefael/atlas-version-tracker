from __future__ import annotations

"""Shared vocabulary for the two comparison flows.

The date comparison (versions vs a selected date) and the import comparison
(versions vs an exported workbook) must return rows with an identical
schema — the UI table and the exports consume both. Keeping the schema and
the value helpers here prevents the two services from drifting apart.
"""

# Values that mean "no version" wherever a version string is expected.
EMPTY_VERSION_MARKERS = {"-", "none", "null"}

COMPARISON_ROW_KEYS = (
    "system_id",
    "system_name",
    "subsystem_name",
    "pod_name",
    "current_version",
    "current_checked_at",
    "historical_version",
    "historical_checked_at",
    "selected_date",
    "change",
    "details",
    "current_status",
    "historical_status",
    "historical_match",
)

CHANGE_KINDS = {"changed", "no_change", "missing_current", "missing_historical"}


def comparison_row(**values) -> dict:
    """Build a comparison row, enforcing the shared schema.

    Every key must be provided explicitly and `change` must be a known kind,
    so a service cannot silently add, drop or misname a column.
    """
    missing = [key for key in COMPARISON_ROW_KEYS if key not in values]
    unexpected = [key for key in values if key not in COMPARISON_ROW_KEYS]
    if missing or unexpected:
        raise ValueError(
            f"comparison row mismatch (missing: {missing}, unexpected: {unexpected})"
        )
    if values["change"] not in CHANGE_KINDS:
        raise ValueError(f"unknown change kind: {values['change']!r}")
    return {key: values[key] for key in COMPARISON_ROW_KEYS}


def is_empty_version(value) -> bool:
    if value is None:
        return True
    text = str(value).strip()
    return not text or text.lower() in EMPTY_VERSION_MARKERS


def first_non_empty_version(*values) -> str | None:
    for value in values:
        if is_empty_version(value):
            continue
        return str(value).strip()
    return None


def normalize_ids(values) -> list[int]:
    try:
        return list(dict.fromkeys(int(value) for value in values))
    except (TypeError, ValueError):
        raise ValueError("רשימת מזהים אינה חוקית")
