"""Loudness levels for the orb: how loud your mic is, and how loud ORION's voice is right now."""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable

import numpy as np

# Speech RMS rarely goes above ~0.25; this gain maps normal speech to roughly 0.3-1.0.
_GAIN = 4.0


def rms_level(samples: np.ndarray) -> float:
    """Loudness of a chunk of audio, scaled to 0..1."""
    if len(samples) == 0:
        return 0.0
    rms = float(np.sqrt(np.mean(np.square(samples, dtype=np.float32))))
    return min(1.0, rms * _GAIN)


class LevelMeter:
    """Levels of audio written ahead into a buffer, reported when they are actually heard.

    The voice writes audio a little before the speakers play it (the stream's buffer),
    so each chunk's level is stamped with the time span in which it is audible.
    """

    def __init__(self, clock: Callable[[], float] = time.perf_counter) -> None:
        self._clock = clock
        self._spans: deque[tuple[float, float, float]] = deque()  # (start, end, level)
        self._lock = threading.Lock()

    def push(self, level: float, start: float, seconds: float) -> None:
        with self._lock:
            self._spans.append((start, start + seconds, level))

    def clear(self) -> None:
        with self._lock:
            self._spans.clear()

    def current(self) -> float:
        now = self._clock()
        with self._lock:
            while self._spans and self._spans[0][1] <= now:
                self._spans.popleft()
            if self._spans and self._spans[0][0] <= now:
                return self._spans[0][2]
            return 0.0
