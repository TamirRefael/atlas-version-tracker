from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo


ISRAEL_TZ = ZoneInfo("Asia/Jerusalem")
UTC = timezone.utc


def utc_now() -> datetime:
    return datetime.now(UTC)


def as_utc(value) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if text.endswith("Z"):
            text = f"{text[:-1]}+00:00"
        try:
            value = datetime.fromisoformat(text)
        except ValueError:
            return None
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        # SQLite strips timezone info from aware datetimes. Existing Atlas
        # records were written as UTC, so old naive DB values are UTC instants.
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def utc_iso(value) -> str | None:
    instant = as_utc(value)
    if instant is None:
        return None
    return instant.isoformat().replace("+00:00", "Z")


def format_israel(value) -> str:
    instant = as_utc(value)
    if instant is None:
        return "" if not value else str(value)
    return instant.astimezone(ISRAEL_TZ).strftime("%d/%m/%Y %H:%M")
