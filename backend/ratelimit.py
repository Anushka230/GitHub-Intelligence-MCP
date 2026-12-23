"""A small in-memory sliding-window rate limiter.

It lives in one process, which is what this backend is (one uvicorn worker, SQLite). Behind several
workers each would count on its own, a shared store such as Redis would be needed then.
"""

import time
from collections import deque
from collections.abc import Callable


class SlidingWindowLimiter:
    def __init__(self, limit: int, window: float = 60.0, *, clock: Callable[[], float] = time.monotonic, max_keys: int = 10_000) -> None:
        self.limit = limit
        self.window = window
        self._clock = clock
        self._max_keys = max_keys
        self._hits: dict[str, deque[float]] = {}
        self._calls = 0

    @property
    def enabled(self) -> bool:
        return self.limit > 0

    def _recent(self, key: str, now: float) -> deque[float]:
        hits = self._hits.get(key)
        if hits is None:
            return deque()
        while hits and hits[0] <= now - self.window:
            hits.popleft()
        if not hits:
            del self._hits[key]
            return deque()
        return hits

    def _retry_after(self, hits: deque[float], now: float) -> float:
        return max(0.0, hits[0] + self.window - now)

    def retry_after(self, key: str) -> float | None:
        """Seconds to wait when `key` is over the limit, None when it is not. Does not count anything."""
        if not self.enabled:
            return None
        now = self._clock()
        hits = self._recent(key, now)
        return self._retry_after(hits, now) if len(hits) >= self.limit else None

    def record(self, key: str) -> None:
        """Count one event for `key`."""
        if not self.enabled:
            return
        now = self._clock()
        self._calls += 1
        if self._calls % 500 == 0 or len(self._hits) > self._max_keys:
            self._purge(now)
        self._hits.setdefault(key, deque()).append(now)

    def hit(self, key: str) -> float | None:
        """Count one request. Returns the seconds to wait when it is refused (and is then not counted), else None."""
        wait = self.retry_after(key)
        if wait is not None:
            return wait
        self.record(key)
        return None

    def _purge(self, now: float) -> None:
        for key in list(self._hits):
            self._recent(key, now)
