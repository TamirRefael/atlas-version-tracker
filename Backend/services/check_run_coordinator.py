from __future__ import annotations

from dataclasses import dataclass, field
from threading import Lock
from time import monotonic


@dataclass
class ActiveRun:
    run_id: int
    process_id: int | None
    system_ids: list[int]
    pod_selections: dict[int, list[str] | None] = field(default_factory=dict)
    completed: dict[int, str] = field(default_factory=dict)
    in_progress: set[int] = field(default_factory=set)
    touched_at: float = field(default_factory=monotonic)
    # What the run is for ("versions" / "comparison" / "comparison_import").
    # Comparison runs keep the data needed to finalize the comparison after
    # the per-system checks completed (the request payload / imported rows).
    kind: str = "versions"
    context: dict = field(default_factory=dict)

    def progress(self) -> dict:
        return {
            "completed": len(self.completed),
            "total": len(self.system_ids),
        }

    def remaining_ids(self) -> list[int]:
        return [
            system_id
            for system_id in self.system_ids
            if system_id not in self.completed
            and system_id not in self.in_progress
        ]


class CheckRunCoordinator:
    """Small in-memory coordinator for sequential local Flask requests."""

    def __init__(self, retention_seconds: int = 3600):
        self.retention_seconds = retention_seconds
        self._runs: dict[int, ActiveRun] = {}
        self._lock = Lock()

    def register(
        self,
        run_id: int,
        process_id: int | None,
        system_ids: list[int],
        pod_selections: dict[int, list[str] | None] | None = None,
        kind: str = "versions",
        context: dict | None = None,
    ) -> ActiveRun:
        with self._lock:
            self._prune()
            state = ActiveRun(
                run_id,
                process_id,
                list(system_ids),
                dict(pod_selections or {}),
                kind=kind,
                context=dict(context or {}),
            )
            self._runs[run_id] = state
            return state

    def get(self, run_id: int) -> ActiveRun | None:
        with self._lock:
            self._prune()
            state = self._runs.get(run_id)
            if state is not None:
                state.touched_at = monotonic()
            return state

    def claim(self, run_id: int, system_id: int) -> bool:
        """Atomically mark a system as being checked; False when already taken."""
        with self._lock:
            state = self._runs.get(run_id)
            if state is None:
                raise KeyError(run_id)
            if system_id in state.completed or system_id in state.in_progress:
                return False
            state.in_progress.add(system_id)
            state.touched_at = monotonic()
            return True

    def complete(self, run_id: int, system_id: int, status: str) -> dict:
        with self._lock:
            state = self._runs.get(run_id)
            if state is None:
                raise KeyError(run_id)
            state.in_progress.discard(system_id)
            state.completed[system_id] = status
            state.touched_at = monotonic()
            return state.progress()

    def release(self, run_id: int, system_id: int) -> None:
        """Undo a claim when the check raised before completing."""
        with self._lock:
            state = self._runs.get(run_id)
            if state is not None:
                state.in_progress.discard(system_id)

    def pop(self, run_id: int) -> ActiveRun | None:
        with self._lock:
            return self._runs.pop(run_id, None)

    def _prune(self) -> None:
        # Retention is measured from the last activity, so a long run that is
        # still making progress is never dropped mid-flight.
        cutoff = monotonic() - self.retention_seconds
        stale_ids = [
            run_id
            for run_id, state in self._runs.items()
            if state.touched_at < cutoff
        ]
        for run_id in stale_ids:
            self._runs.pop(run_id, None)
