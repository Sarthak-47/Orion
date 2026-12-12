"""The orb's animation: a sphere of pixel points around a glowing core.

Pure numpy, no drawing: step() turns (look, loudness, time) into point positions,
colours and rings, and the Qt window just paints the result. Units are "orb radii":
the sphere has radius 1, centred on 0.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field

import numpy as np

from orion.ui.presence import Look

ICE = (78.0, 150.0, 215.0)  # a deep ice blue
AMBER = (255.0, 172.0, 60.0)
RED = (255.0, 70.0, 70.0)
SLATE = (120.0, 138.0, 160.0)


_TILT = 0.38  # the sphere leans towards you a little, so it reads as 3D


def fibonacci_sphere(n: int) -> np.ndarray:
    """n points spread evenly over a unit sphere, shape (n, 3)."""
    i = np.arange(n, dtype=np.float64) + 0.5
    y = 1.0 - 2.0 * i / n
    r = np.sqrt(1.0 - y * y)
    phi = i * math.pi * (3.0 - math.sqrt(5.0))
    return np.stack([np.cos(phi) * r, y, np.sin(phi) * r], axis=1)


@dataclass
class Frame:
    xy: np.ndarray  # (n, 2) screen position of each point, in orb radii
    depth: np.ndarray  # (n,) 0 = far side, 1 = facing you
    color: tuple[float, float, float]  # point colour
    brightness: float  # 0..1 overall glow
    rings: list[tuple[float, float]] = field(default_factory=list)  # (radius, alpha 0..1)
    core: float = 0.6  # brightness of the glowing core, 0..1
    bars: list[float] = field(default_factory=list)  # recent loudness, oldest first (waveform in the pill)
    t: float = 0.0  # animation clock, for spinners


# Per look: (spin speed rad/s, colour)
_STYLE = {
    Look.IDLE: (0.18, ICE),
    Look.LISTENING: (0.30, ICE),
    Look.THINKING: (1.40, ICE),
    Look.SPEAKING: (0.35, ICE),
    Look.CONFIRM: (0.20, AMBER),
    Look.ERROR: (0.20, RED),
    Look.QUIET: (0.06, SLATE),
}


# Ambient mood: a gentle tint of the ice blue, only while idle, listening or speaking.
_MOODS = {
    "evening": ((150.0, 150.0, 220.0), 0.22),  # a touch of violet
    "night": ((215.0, 160.0, 120.0), 0.30),  # a warmer glow
    "rain": ((50.0, 115.0, 235.0), 0.35),  # cooler, deeper blue
}


def mood_color(color: tuple[float, float, float], mood: str) -> tuple[float, float, float]:
    tint = _MOODS.get(mood)
    if tint is None or color != ICE:  # amber (confirm) and red (error) are never tinted
        return color
    return _mix(color, tint[0], tint[1])


def _approach(current: float, target: float, rate: float, dt: float) -> float:
    return current + (target - current) * (1.0 - math.exp(-rate * dt))


def _mix(a: tuple[float, ...], b: tuple[float, ...], k: float) -> tuple[float, float, float]:
    return (a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k)


class OrbAnimator:
    BARS = 9

    def __init__(self, points: int = 640) -> None:
        self.base = fibonacci_sphere(points)
        self._lat = np.arcsin(np.clip(self.base[:, 1], -1.0, 1.0))
        self.angle = 0.0
        self.speed = _STYLE[Look.IDLE][0]
        self.level = 0.0
        self.color = ICE
        self.swirl = 0.0
        self.t = 0.0
        self._rings: list[float] = []  # birth times
        self._next_ring = 0.0
        self._bars: deque[float] = deque([0.0] * self.BARS, maxlen=self.BARS)
        self._next_bar = 0.0

    def frame_interval(self, look: Look) -> float:
        """Seconds between frames: slower when nothing much is happening (saves CPU)."""
        if look is Look.QUIET:
            return 1 / 12
        if look is Look.IDLE and not self._rings:
            return 1 / 24
        return 1 / 40

    def step(self, look: Look, level: float, dt: float, mood: str = "") -> Frame:
        dt = max(0.0, min(dt, 0.1))
        self.t += dt
        t = self.t
        spin, color = _STYLE[look]
        color = mood_color(color, mood)
        self.speed = _approach(self.speed, spin, 3.0, dt)
        self.angle = (self.angle + self.speed * dt) % (2 * math.pi)
        # Loudness rises fast and falls slower, like a VU meter.
        self.level = _approach(self.level, level, 18.0 if level > self.level else 6.0, dt)
        self.color = _mix(self.color, color, 1.0 - math.exp(-6.0 * dt))
        self.swirl = _approach(self.swirl, 1.0 if look is Look.THINKING else 0.0, 3.0, dt)

        # Radius of each point: breathing, voice ripples, mic swell.
        radius = np.full(len(self.base), 1.0)
        brightness = 0.85
        if look is Look.IDLE:
            breath = math.sin(2 * math.pi * t / 4.5)
            radius += 0.018 * breath
            brightness = 0.72 + 0.18 * breath
        elif look is Look.LISTENING:
            radius += 0.10 * self.level
            brightness = 0.85 + 0.15 * self.level
        elif look is Look.SPEAKING:
            radius += self.level * (0.05 + 0.10 * np.sin(5.0 * self._lat - 9.0 * t))
            brightness = 0.80 + 0.20 * self.level
        elif look is Look.CONFIRM:
            pulse = 0.5 + 0.5 * math.sin(2 * math.pi * t / 1.1)
            radius += 0.04 * pulse
            brightness = 0.65 + 0.35 * pulse
        elif look is Look.ERROR:
            brightness = 0.55 + 0.45 * (1.0 if math.sin(2 * math.pi * t * 9) > 0 else 0.0)
        elif look is Look.QUIET:
            brightness = 0.38

        # Rotate about the vertical axis; while thinking, latitudes turn at different speeds (a swirl).
        theta = self.angle + self.swirl * 1.6 * self.base[:, 1] * math.sin(t * 1.3)
        c, s = np.cos(theta), np.sin(theta)
        x = self.base[:, 0] * c + self.base[:, 2] * s
        z = -self.base[:, 0] * s + self.base[:, 2] * c
        y = self.base[:, 1]
        ct, st = math.cos(_TILT), math.sin(_TILT)
        y, z = y * ct - z * st, y * st + z * ct
        persp = 1.0 / (1.0 - 0.18 * z)
        xy = np.stack([x * radius * persp, y * radius * persp], axis=1)
        depth = (z + 1.0) / 2.0

        # Rings while listening: one every 0.4 s, growing outward and fading.
        if look is Look.LISTENING and t >= self._next_ring:
            self._rings.append(t)
            self._next_ring = t + 0.4
        life = 1.3
        self._rings = [b for b in self._rings if t - b < life]
        rings = []
        for born in self._rings:
            k = (t - born) / life
            rings.append((1.05 + 0.6 * k, (1.0 - k) * (0.35 + 0.65 * self.level)))

        # The core breathes when idle and flares with the voice.
        core = 0.45 + 0.15 * math.sin(2 * math.pi * t / 4.5) + 0.5 * self.level
        if look is Look.THINKING:
            core = 0.55 + 0.25 * (0.5 + 0.5 * math.sin(t * 6.0))
        elif look is Look.QUIET:
            core = 0.2

        # A new waveform bar every 70 ms; a little jitter so steady sound still looks alive.
        if t >= self._next_bar:
            jitter = 0.75 + 0.25 * math.sin(t * 37.0)
            self._bars.append(min(1.0, self.level * jitter))
            self._next_bar = t + 0.07
        return Frame(
            xy,
            depth,
            self.color,
            brightness,
            rings,
            core=min(1.0, core) * brightness,
            bars=list(self._bars),
            t=t,
        )
