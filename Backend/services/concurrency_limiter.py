from __future__ import annotations

from threading import BoundedSemaphore


class ConcurrencyLimiter:
    """Caps concurrent long-running check requests.

    A synchronous full-scope check can hold a server thread for minutes
    (timeout × number of systems). Without a cap, a handful of concurrent
    checks would occupy every waitress thread and starve page loads.
    """

    def __init__(self, max_concurrent: int):
        self._semaphore = BoundedSemaphore(max(1, max_concurrent))

    def try_acquire(self) -> bool:
        return self._semaphore.acquire(blocking=False)

    def release(self) -> None:
        self._semaphore.release()
