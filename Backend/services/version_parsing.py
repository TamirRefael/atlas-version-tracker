from __future__ import annotations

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
