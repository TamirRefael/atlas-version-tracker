from __future__ import annotations

from dataclasses import asdict, dataclass, field

# Check statuses. "sa" (stand-alone) marks systems whose version is managed
# manually inside Atlas rather than read from a live connection; the UI
# renders it as "SA".
STATUS_SUCCESS = "success"
STATUS_MANUAL = "sa"
STATUS_FAILED = "failed"
SUCCESS_STATUSES = frozenset({STATUS_SUCCESS, STATUS_MANUAL})


@dataclass(slots=True)
class CheckResult:
    status: str
    version: str | None = None
    versions: list[str] = field(default_factory=list)
    pod_results: list[dict] = field(default_factory=list)
    message: str = ""
    cached: bool = False
    raw_output: str = ""

    def to_dict(self) -> dict:
        return asdict(self)
