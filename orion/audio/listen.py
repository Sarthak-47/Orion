"""Hands-free listening (Phase 7a): say "Orion" anywhere in a sentence, and interrupt ORION by voice.

Off until you switch it on (Ctrl+Alt+H, the tray, or [listen] hands_free in config/orion.toml), and only
once ORION knows your voice (python -m orion --enroll). While it is on, the orb shows that it's listening.

What happens to the sound, in order:
1. The microphone runs all the time. While ORION is speaking, its own voice is taken out of the
   microphone signal (echo cancellation, orion.audio.echo), so you can talk over it.
2. A small speech detector (Silero, on the CPU) cuts the sound into bits of speech.
3. Each bit is first checked against your voiceprint. Anyone else's speech (the TV, people in the
   room) is dropped right there: it is never transcribed, kept or sent anywhere. One exception: while
   ORION is talking, a short bit (one word is too little to recognise a voice) is transcribed only to
   see whether it says "stop", which cuts ORION short; nothing else is done with it.
4. Your speech is transcribed. It becomes a request only if it says "Orion" (at the start, the end,
   or anywhere), or comes right after "Hey Orion" alone ("Yes, sir?"), or within a few seconds of
   ORION's last answer (a follow-up). While ORION is talking, "stop" or "wait" also cuts it short.
Nothing is ever saved: the sound is thrown away as soon as it has been checked.
"""

from __future__ import annotations

import queue
import re
import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

SAMPLE_RATE = 16_000
FRAME = 160  # 10 ms: what the echo canceller works on
WINDOW = 512  # 32 ms: what the speech detector works on
CONTEXT = 64  # samples of the window before, which Silero v6 also looks at

# Ways Whisper writes the name. "Orion's belt" (possessive) is not ORION being called.
_NAME = r"(?:orion|o'?ryan|oreon|orian|orien|arion|o\s+ryan)(?!'s|s\b)"
_CALL = re.compile(rf"(?:^|\b)(?:(?:hey|hi|ok|okay|yo|so|and)\s*,?\s+)?{_NAME}\b[\s,.!?:;-]*", re.IGNORECASE)
_STOP = re.compile(
    r"^\s*(?:(?:ok(?:ay)?|no|hey)[\s,]+)?(?:stop|wait|hold on|quiet|shush|enough|that's enough|be quiet|shut up|"
    r"never ?mind|cancel)(?:\s+(?:it|now|please|talking))*[\s.!,]*$",
    re.IGNORECASE,
)


def split_name(text: str) -> tuple[bool, str]:
    """Was ORION called by name in this sentence? Returns (called, the request without the name)."""
    found = _CALL.search(text or "")
    if found is None:
        return False, (text or "").strip()
    before, after = text[: found.start()].rstrip(" ,;:-"), text[found.end() :].lstrip(" ,.;:-!?")
    rest = re.sub(r"\s+", " ", f"{before} {after}").strip()
    if rest and rest[-1] not in ".?!" and text.rstrip().endswith("?"):
        rest += "?"
    return True, rest


def is_stop(text: str) -> bool:
    return bool(_STOP.match(text or ""))


# -- cutting the sound into bits of speech -------------------------------------------------------


@dataclass
class Segmenter:
    """Turns speech-detector scores (one per 32 ms window) into bits of speech."""

    start_at: float = 0.5  # a score this high starts speech
    end_at: float = 0.35  # below this counts as silence
    silence_end: float = 0.55  # seconds of silence that end a bit of speech
    min_speech: float = 0.2  # shorter bits (a click) are dropped; "stop" can be this short
    max_speech: float = 12.0  # longer ones are cut here
    pre_roll: float = 0.3  # sound kept from just before speech started (the first syllable)
    _pre: deque = field(default_factory=deque)
    _buf: list = field(default_factory=list)
    _speaking: bool = False
    _silent: int = 0
    _voiced: int = 0

    def _windows(self, seconds: float) -> int:
        return max(1, round(seconds * SAMPLE_RATE / WINDOW))

    def push(self, window: np.ndarray, score: float) -> np.ndarray | None:
        """One window and its score. Returns a finished bit of speech, or None."""
        if not self._speaking:
            self._pre.append(window)
            while len(self._pre) > self._windows(self.pre_roll):
                self._pre.popleft()
            if score >= self.start_at:
                self._speaking, self._buf, self._silent, self._voiced = True, list(self._pre), 0, 1
                self._pre.clear()
            return None
        self._buf.append(window)
        if score >= self.end_at:
            self._silent = 0
            self._voiced += 1
        else:
            self._silent += 1
        if self._silent >= self._windows(self.silence_end) or len(self._buf) >= self._windows(self.max_speech):
            return self._finish()
        return None

    def _finish(self) -> np.ndarray | None:
        audio, voiced = np.concatenate(self._buf), self._voiced
        self._speaking, self._buf, self._silent, self._voiced = False, [], 0, 0
        if voiced < self._windows(self.min_speech):
            return None
        return audio

    def reset(self) -> None:
        self._pre.clear()
        self._speaking, self._buf, self._silent, self._voiced = False, [], 0, 0


class SpeechDetector:
    """Silero VAD v6 (shipped with faster-whisper), run window by window with its memory kept."""

    def __init__(self, session=None) -> None:
        if session is None:
            import onnxruntime
            from faster_whisper.utils import get_assets_path

            opts = onnxruntime.SessionOptions()
            opts.inter_op_num_threads = 1
            opts.intra_op_num_threads = 1
            opts.log_severity_level = 4
            path = Path(get_assets_path()) / "silero_vad_v6.onnx"
            session = onnxruntime.InferenceSession(str(path), providers=["CPUExecutionProvider"], sess_options=opts)
        self.session = session
        self.reset()

    def reset(self) -> None:
        self._h = np.zeros((1, 1, 128), np.float32)
        self._c = np.zeros((1, 1, 128), np.float32)
        self._context = np.zeros(CONTEXT, np.float32)

    def score(self, window: np.ndarray) -> float:
        x = np.concatenate([self._context, window.astype(np.float32)])[None, :]
        out, self._h, self._c = self.session.run(None, {"input": x, "h": self._h, "c": self._c})
        self._context = window[-CONTEXT:].astype(np.float32)
        return float(np.asarray(out).reshape(-1)[0])


# -- deciding what a bit of your speech means ------------------------------------------------------


@dataclass(frozen=True)
class Decision:
    kind: str  # "ignore", "ack" ("Yes, sir?"), "ask" (a request), "stop" (cut ORION short)
    text: str = ""


@dataclass
class HandsFree:
    """When does your speech count as a request? (Your voice only; checked before this.)"""

    follow_up: float = 6.0  # seconds after ORION's answer when you can go on without its name
    awake_for: float = 8.0  # seconds after "Hey Orion" alone
    _awake_until: float = -1e18

    def decide(self, text: str, speaking: bool, now: float) -> Decision:
        called, rest = split_name(text)
        if called and not rest:
            self._awake_until = now + self.awake_for
            return Decision("ack")
        if called:
            self._awake_until = -1e18
            return Decision("ask", rest)
        if speaking and is_stop(text):
            return Decision("stop")
        if not speaking and now <= self._awake_until and rest:
            self._awake_until = -1e18
            return Decision("ask", rest)
        return Decision("ignore")

    def answered(self, now: float) -> None:
        """ORION finished answering: a follow-up needs no name for a few seconds."""
        self._awake_until = now + self.follow_up

    def sleep(self) -> None:
        self._awake_until = -1e18


# -- the microphone ------------------------------------------------------------------------------


class MicListener:
    """The always-on microphone (only while hands-free is on). Hands bits of speech to `on_speech`."""

    def __init__(
        self,
        on_speech: Callable[[np.ndarray], None],
        echo=None,
        detector: SpeechDetector | None = None,
        segmenter: Segmenter | None = None,
    ) -> None:
        self.on_speech = on_speech
        self.echo = echo
        self.detector = detector or SpeechDetector()
        self.segmenter = segmenter or Segmenter()
        self.paused = False  # while you hold the talk key (push-to-talk takes over)
        self.level = 0.0
        self._raw: queue.Queue[np.ndarray] = queue.Queue(maxsize=400)
        self._stream = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return self._stream is not None

    def start(self) -> None:
        import sounddevice as sd

        if self._stream is not None:
            return
        self._stop.clear()
        self.detector.reset()
        self.segmenter.reset()
        self._stream = sd.InputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="float32", blocksize=FRAME, callback=self._callback
        )
        if self.echo is not None:
            self.echo.set_input_latency(float(self._stream.latency))
        self._stream.start()
        self._thread = threading.Thread(target=self._work, daemon=True, name="hands-free")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None
        self.level = 0.0

    def _callback(self, indata, frames, time, status) -> None:  # noqa: ARG002
        try:
            self._raw.put_nowait(indata[:, 0].copy())
        except queue.Full:  # the worker fell behind: drop sound rather than build up delay
            pass

    def _work(self) -> None:
        pending = np.zeros(0, np.float32)
        while not self._stop.is_set():
            try:
                chunk = self._raw.get(timeout=0.2)
            except queue.Empty:
                continue
            pending = np.concatenate([pending, self.feed(chunk)])
            while len(pending) >= WINDOW:
                window, pending = pending[:WINDOW], pending[WINDOW:]
                self.window(window)

    def feed(self, chunk: np.ndarray) -> np.ndarray:
        """Microphone sound in, the same sound with ORION's own voice taken out."""
        clean = self.echo.clean(chunk) if self.echo is not None else chunk
        self.level = float(np.sqrt(np.mean(clean**2))) if len(clean) else 0.0
        return clean

    def window(self, window: np.ndarray) -> None:
        if self.paused:
            self.segmenter.reset()
            return
        speech = self.segmenter.push(window, self.detector.score(window))
        if speech is not None:
            self.on_speech(speech)
