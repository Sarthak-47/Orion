"""Echo cancellation: take ORION's own voice out of the microphone, so you can talk over it (Phase 7a).

Uses WebRTC's echo canceller (AEC3) from the `livekit` package, entirely on this PC: it never
connects to anything. ORION hands it what it plays (the "far end") and what the microphone hears;
it removes the first from the second. Headphones need none of this, but it does no harm.

If the package can't load, NoEcho stands in: hands-free still works, but while ORION is speaking
through loudspeakers it can't hear you over itself (use the talk key, or headphones).
"""

from __future__ import annotations

import threading

import numpy as np

MIC_RATE = 16_000
FRAME = MIC_RATE // 100  # 10 ms


def to_16k(samples: np.ndarray, rate: int) -> np.ndarray:
    """Resample (linear) to 16 kHz: good enough for an echo reference."""
    if rate == MIC_RATE or len(samples) == 0:
        return samples.astype(np.float32)
    n = int(round(len(samples) * MIC_RATE / rate))
    x = np.linspace(0, len(samples) - 1, n)
    return np.interp(x, np.arange(len(samples)), samples).astype(np.float32)


def _int16(x: np.ndarray) -> np.ndarray:
    return (np.clip(x, -1.0, 1.0) * 32767).astype(np.int16)


class EchoCanceller:
    working = True

    def __init__(self, output_latency: float = 0.1) -> None:
        from livekit import rtc

        self._rtc = rtc
        self._apm = rtc.AudioProcessingModule(
            echo_cancellation=True, noise_suppression=True, high_pass_filter=True, auto_gain_control=False
        )
        self._lock = threading.Lock()
        self._far = np.zeros(0, np.float32)
        self._near = np.zeros(0, np.float32)
        self._out_latency = output_latency
        self._in_latency = 0.02
        self._set_delay()

    def _set_delay(self) -> None:
        # A starting hint; AEC3 also finds the delay itself.
        self._apm.set_stream_delay_ms(int((self._out_latency + self._in_latency) * 1000))

    def set_input_latency(self, seconds: float) -> None:
        with self._lock:
            self._in_latency = seconds
            self._set_delay()

    def _frame(self, x: np.ndarray):
        return self._rtc.AudioFrame(_int16(x).tobytes(), MIC_RATE, 1, FRAME)

    def played(self, samples: np.ndarray, rate: int) -> None:
        """What ORION just sent to the speakers (called by the voice)."""
        with self._lock:
            self._far = np.concatenate([self._far, to_16k(samples, rate)])
            while len(self._far) >= FRAME:
                frame, self._far = self._far[:FRAME], self._far[FRAME:]
                self._apm.process_reverse_stream(self._frame(frame))

    def clean(self, mic: np.ndarray) -> np.ndarray:
        """Microphone sound in (16 kHz), ORION's voice taken out. Returns whole 10 ms frames only."""
        out = []
        with self._lock:
            self._near = np.concatenate([self._near, mic.astype(np.float32)])
            while len(self._near) >= FRAME:
                chunk, self._near = self._near[:FRAME], self._near[FRAME:]
                frame = self._frame(chunk)
                self._apm.process_stream(frame)
                out.append(np.frombuffer(bytes(frame.data), dtype=np.int16).astype(np.float32) / 32767)
        return np.concatenate(out) if out else np.zeros(0, np.float32)


class NoEcho:
    """Stand-in when the echo canceller can't load: the microphone sound passes unchanged."""

    working = False

    def played(self, samples: np.ndarray, rate: int) -> None:
        pass

    def clean(self, mic: np.ndarray) -> np.ndarray:
        return mic

    def set_input_latency(self, seconds: float) -> None:
        pass


def make_echo(output_latency: float = 0.1):
    try:
        return EchoCanceller(output_latency)
    except Exception as exc:  # package missing or broken: hands-free still works, without talking over ORION
        print(f"  [Echo cancellation unavailable ({exc}); to interrupt ORION by voice, use headphones]")
        return NoEcho()
