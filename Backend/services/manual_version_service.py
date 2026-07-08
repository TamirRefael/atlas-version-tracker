from __future__ import annotations

from Backend.services.result import CheckResult


class ManualVersionService:
    """Load a manually managed version without any external connection."""

    def check(self, system) -> CheckResult:
        version = str(system.manual_version or "").strip()
        if not version:
            return CheckResult(
                "failed",
                message="Manual version is missing",
            )
        return CheckResult(
            "sa",
            version=version,
            versions=[version],
            message="Manual version loaded from Atlas database",
            raw_output=f"Manual version: {version}",
        )
