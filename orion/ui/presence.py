"""What the orb should show right now. Plain Python (no Qt), so it can be tested anywhere.

The voice loop sets the *mode* (listening, thinking, ...). Speaking is read from the voice
itself, so the orb ripples exactly while audio plays, and short gaps between sentences
don't make it flicker back to idle.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from enum import StrEnum


class Look(StrEnum):
    IDLE = "idle"
    LISTENING = "listening"
    THINKING = "thinking"
    SPEAKING = "speaking"
    CONFIRM = "confirm"  # waiting for your yes/no (amber pulse)
    ERROR = "error"  # brief red flicker
    QUIET = "quiet"  # Quiet mode: dim and slow


_CAPTIONS = {
    Look.IDLE: "",
    Look.LISTENING: "listening",
    Look.THINKING: "thinking",
    Look.SPEAKING: "speaking",
    Look.CONFIRM: "confirm?",
    Look.ERROR: "error",
    Look.QUIET: "quiet mode",
}

SPEAKING_HOLD = 0.45  # keep "speaking" through the pause between two sentences
ERROR_FLASH = 0.8


class Presence:
    def __init__(
        self,
        speaking: Callable[[], bool] = lambda: False,
        voice_level: Callable[[], float] = lambda: 0.0,
        mic_level: Callable[[], float] = lambda: 0.0,
        quiet: Callable[[], bool] = lambda: False,
        ears: Callable[[], bool] = lambda: False,
        listening_in: Callable[[], bool] = lambda: False,
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        self._speaking = speaking
        self._voice_level = voice_level
        self._mic_level = mic_level
        self._quiet = quiet
        self._listening_in = listening_in  # joined a conversation: others are written down (always shown)
        self._ears = ears  # hands-free is on: the microphone is always listening (always shown)
        self._clock = clock
        self._lock = threading.Lock()
        self._mode = Look.IDLE
        self.low_power = False  # on battery: the orb draws fewer frames
        self.mood = ""  # ambient mood: "day", "evening", "night" or "rain" (tints the idle colour)
        self._error_at = -1e9
        self._spoke_at = -1e9
        self._note = ""
        self._note_until = -1e9

    # -- set by the voice loop -----------------------------------------------

    def set(self, mode: Look) -> None:
        if mode is Look.ERROR:
            self.flash_error()
            return
        with self._lock:
            self._mode = mode

    def flash_error(self) -> None:
        with self._lock:
            self._error_at = self._clock()
            self._mode = Look.IDLE

    def note(self, text: str, seconds: float = 2.5) -> None:
        """Show a short message in the status pill for a while (e.g. "online", "didn't catch that")."""
        with self._lock:
            self._note = text
            self._note_until = self._clock() + seconds

    def caption(self, look: Look) -> str:
        """Text for the status pill under the orb ("" hides the pill)."""
        with self._lock:
            if self._clock() < self._note_until:
                return self._note
        if look is Look.IDLE and self._listening_in():
            return "listening in"
        if look is Look.IDLE and self._ears():
            return "hands-free"  # the microphone is on: always visible (safety rule 5)
        return _CAPTIONS[look]

    @property
    def mode(self) -> Look:
        with self._lock:
            return self._mode

    # -- read by the orb every frame --------------------------------------------

    def look(self) -> Look:
        now = self._clock()
        with self._lock:
            mode, error_at = self._mode, self._error_at
        if self._quiet():
            return Look.QUIET
        if now - error_at < ERROR_FLASH:
            return Look.ERROR
        if mode in (Look.LISTENING, Look.CONFIRM):
            return mode
        if self._speaking():
            self._spoke_at = now
            return Look.SPEAKING
        if now - self._spoke_at < SPEAKING_HOLD:
            return Look.SPEAKING
        return mode

    def level(self, look: Look) -> float:
        """Loudness that drives the animation: your mic while listening, ORION's voice while speaking."""
        if look is Look.LISTENING:
            return self._mic_level()
        if look is Look.SPEAKING:
            return self._voice_level()
        return 0.0
