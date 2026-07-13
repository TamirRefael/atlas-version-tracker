from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from threading import Lock


@dataclass
class AttemptState:
    failures: int = 0
    blocked_until: datetime | None = None
    last_failure_at: datetime | None = None


class LoginRateLimiter:
    """Blocks a client key after repeated login failures.

    Failures only count within a sliding window, so a handful of typos
    spread over months never adds up to a block, and idle entries are
    evicted so the state dict cannot grow without bound.
    """

    def __init__(
        self,
        max_failures: int = 5,
        block_minutes: int = 5,
        window_minutes: int = 15,
    ):
        self.max_failures = max_failures
        self.block_duration = timedelta(minutes=block_minutes)
        self.failure_window = timedelta(minutes=window_minutes)
        self._states: dict[str, AttemptState] = {}
        self._lock = Lock()

    def blocked_seconds(self, key: str) -> int:
        now = datetime.now(timezone.utc)
        with self._lock:
            self._evict(now)
            state = self._states.get(key)
            if not state or not state.blocked_until:
                return 0
            remaining = int((state.blocked_until - now).total_seconds())
            if remaining <= 0:
                self._states.pop(key, None)
                return 0
            return remaining

    def record_failure(self, key: str) -> int:
        now = datetime.now(timezone.utc)
        with self._lock:
            self._evict(now)
            state = self._states.setdefault(key, AttemptState())
            if (
                state.last_failure_at is not None
                and now - state.last_failure_at > self.failure_window
            ):
                state.failures = 0
            state.failures += 1
            state.last_failure_at = now
            if state.failures >= self.max_failures:
                state.blocked_until = now + self.block_duration
                return int(self.block_duration.total_seconds())
            return 0

    def reset(self, key: str) -> None:
        with self._lock:
            self._states.pop(key, None)

    def _evict(self, now: datetime) -> None:
        """Drop unblocked entries whose failures aged out of the window."""
        stale = [
            key
            for key, state in self._states.items()
            if (state.blocked_until is None or state.blocked_until <= now)
            and (
                state.last_failure_at is None
                or now - state.last_failure_at > self.failure_window
            )
        ]
        for key in stale:
            self._states.pop(key, None)
