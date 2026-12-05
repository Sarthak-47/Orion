"""What the status capsule shows (no Qt here, so it can be tested anywhere), and the tool icons."""

from __future__ import annotations

import math
import threading
import time

from orion.ui.presence import Look

ICONS = {
    "checking the weather": "🌦",
    "checking your PC": "🔋",
    "looking at open apps": "🪟",
    "reading your screen": "🖥",
    "reading a file": "📄",
    "looking in a folder": "📁",
    "calculating": "🧮",
    "checking the volume": "🔊",
    "adjusting the volume": "🔊",
    "opening an app": "🚀",
    "closing an app": "✖",
    "switching apps": "🔀",
    "controlling the music": "🎵",
    "setting a timer": "⏱",
    "setting a reminder": "⏰",
    "checking reminders": "⏰",
    "cancelling a reminder": "⏰",
    "typing": "⌨",
    "opening a website": "🌐",
    "searching": "🔎",
    "writing a document": "📝",
    "saving a routine": "⚙",
    "running a routine": "⚙",
    "checking routines": "⚙",
    "deleting a routine": "⚙",
    "running a self-check": "🩺",
    "may I go online?": "🌐",
    "internet on": "🌐",
    "internet off": "🚫",
}

LINGER = 4.0  # seconds the capsule stays after ORION finishes
WIDTH = 620
MAX_REPLY_CHARS = 220  # the capsule shows the latest part of a long reply


def with_icon(activity: str) -> str:
    icon = ICONS.get(activity, "")
    return f"{icon} {activity}" if icon else activity


class CapsuleModel:
    """What the capsule shows. Updated from any thread; read by the window on the Qt thread."""

    def __init__(self, clock=time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self.user = ""
        self.reply = ""
        self.activity = ""
        self._touched = -1e9
        self.version = 0  # goes up whenever the text changes, so the window re-lays it out only then

    def _touch(self) -> None:
        self._touched = self._clock()
        self.version += 1

    def new_turn(self, user_text: str) -> None:
        with self._lock:
            self.user, self.reply, self.activity = user_text, "", ""
            self._touch()

    def add_reply(self, chunk: str) -> None:
        with self._lock:
            self.reply = (self.reply + chunk)[-2000:]
            self._touch()

    def set_activity(self, activity: str) -> None:
        with self._lock:
            self.activity = with_icon(activity)
            self._touch()

    def snapshot(self) -> tuple[str, str, str]:
        with self._lock:
            reply = self.reply.strip()
            if len(reply) > MAX_REPLY_CHARS:
                reply = "…" + reply[-MAX_REPLY_CHARS:].lstrip()
            return self.user, reply, self.activity

    def should_show(self, look: Look) -> bool:
        if look in (Look.LISTENING, Look.THINKING, Look.SPEAKING, Look.CONFIRM):
            return True
        with self._lock:
            return self._clock() - self._touched < LINGER


class Glide:
    """A value that eases towards a target, by time rather than by frame (smooth at any frame rate).

    It closes `rate` of the remaining gap per second, exponentially, so it starts quick and settles
    softly, the same at 30 or 144 frames a second.
    """

    def __init__(self, value: float = 0.0, speed: float = 14.0, snap: float = 0.002) -> None:
        self.value = value
        self.target = value
        self.speed = speed
        self._snap = snap

    def step(self, dt: float) -> float:
        gap = self.target - self.value
        self.value += gap * (1.0 - math.exp(-self.speed * max(0.0, min(dt, 0.1))))
        if abs(self.target - self.value) <= self._snap * max(1.0, abs(self.target)):
            self.value = self.target
        return self.value

    @property
    def moving(self) -> bool:
        return self.value != self.target
