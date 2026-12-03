"""Rate limits: cap how often a tool can run, to limit damage if something goes wrong."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable


class RateLimiter:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._calls: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, key: str, per_seconds: float) -> deque[float]:
        calls = self._calls[key]
        cutoff = self._clock() - per_seconds
        while calls and calls[0] <= cutoff:
            calls.popleft()
        return calls

    def allow(self, key: str, max_calls: int, per_seconds: float) -> bool:
        """True if one more call fits in the window (does not record it)."""
        with self._lock:
            return len(self._prune(key, per_seconds)) < max_calls

    def record(self, key: str) -> None:
        with self._lock:
            self._calls[key].append(self._clock())
