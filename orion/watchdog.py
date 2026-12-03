"""Watchdog: notices when a part of ORION has died and brings it back.

Phase 1b covers the brain (Ollama). If it stops responding, the watchdog
restarts it and tells the user, instead of ORION going silent.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from enum import StrEnum


class Health(StrEnum):
    OK = "ok"
    RECOVERED = "recovered"
    FAILED = "failed"


class Watchdog:
    def __init__(
        self,
        is_healthy: Callable[[], bool],
        restart: Callable[[], None],
        on_event: Callable[[str, str], None] = lambda _status, _detail: None,
        interval: float = 5.0,
        name: str = "brain",
    ) -> None:
        self.is_healthy = is_healthy
        self.restart = restart
        self.on_event = on_event
        self.interval = interval
        self.name = name
        self._lock = threading.Lock()  # one recovery at a time
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def check_once(self) -> Health:
        """Check health; if down, restart. Safe to call from any thread."""
        with self._lock:
            if self.is_healthy():
                return Health.OK
            self.on_event("down", f"{self.name} stopped responding; restarting")
            try:
                self.restart()
            except Exception as exc:
                self.on_event("failed", f"could not restart {self.name}: {exc}")
                return Health.FAILED
            if not self.is_healthy():
                self.on_event("failed", f"{self.name} still not responding after restart")
                return Health.FAILED
            self.on_event("recovered", f"{self.name} is back")
            return Health.RECOVERED

    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name=f"watchdog-{self.name}")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        backoff = self.interval
        while not self._stop.wait(backoff):
            health = self.check_once()
            # After a failed restart, wait longer before trying again (up to a minute).
            backoff = min(60.0, backoff * 2) if health == Health.FAILED else self.interval
