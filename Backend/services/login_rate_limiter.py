from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from threading import Lock


@dataclass
class AttemptState:
    failures: int = 0
    blocked_until: datetime | None = None


class LoginRateLimiter:
    def __init__(self, max_failures: int = 5, block_minutes: int = 5):
        self.max_failures = max_failures
        self.block_duration = timedelta(minutes=block_minutes)
        self._states: dict[str, AttemptState] = {}
        self._lock = Lock()

    def blocked_seconds(self, key: str) -> int:
        now = datetime.now(timezone.utc)
        with self._lock:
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
            state = self._states.setdefault(key, AttemptState())
            state.failures += 1
            if state.failures >= self.max_failures:
                state.blocked_until = now + self.block_duration
                return int(self.block_duration.total_seconds())
            return 0

    def reset(self, key: str) -> None:
        with self._lock:
            self._states.pop(key, None)

