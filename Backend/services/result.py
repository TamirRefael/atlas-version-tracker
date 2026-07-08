from __future__ import annotations

from dataclasses import asdict, dataclass, field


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
