"""Text-to-speech with Kokoro (ONNX, on the CPU so the GPU stays free for the brain).

Sentences are synthesised on one thread and played on another through one
continuous audio stream, so the next sentence is prepared while the current
one is spoken. Every queued item carries a "generation" number; stop() bumps
it, so anything left over from an interrupted reply is silently dropped.
"""

from __future__ import annotations

import os
import queue
import threading
import time
from collections.abc import Callable

import numpy as np

from orion.audio.levels import LevelMeter, rms_level
from orion.audio.models import ensure_kokoro
from orion.config import TtsConfig
from orion.speech_text import first_clause, is_hindi

SAMPLE_RATE = 24_000  # Kokoro's output rate
_CHUNK = SAMPLE_RATE // 20  # write 50 ms at a time so stop() takes effect quickly
_FADE = int(SAMPLE_RATE * 0.005)  # 5 ms fade in/out avoids clicks between sentences
_GAP = np.zeros(int(SAMPLE_RATE * 0.12), dtype=np.float32)  # natural pause between sentences
_COMMA_GAP = np.zeros(int(SAMPLE_RATE * 0.06), dtype=np.float32)  # a shorter pause after a clause
# Inaudible hiss (about -84 dB) written while nothing is said. Pure zeros aren't enough: some Bluetooth
# earbuds treat digital silence as "nothing playing" and doze off anyway.
_AWAKE_LEVEL = 6e-5
_JOIN_GAP = np.zeros(int(SAMPLE_RATE * 0.02), dtype=np.float32)  # a sentence cut before "with", "and", ...

# Voices for the --voices audition (Kokoro v1.0), grouped by accent.
ENGLISH_VOICES = {
    "British male": ["bm_george", "bm_lewis", "bm_daniel", "bm_fable"],
    "British female": ["bf_emma", "bf_isabella", "bf_alice", "bf_lily"],
    "American male": ["am_michael", "am_fenrir", "am_onyx", "am_adam", "am_echo", "am_eric", "am_liam", "am_puck"],
    "American female": ["af_heart", "af_bella", "af_nicole", "af_sarah", "af_sky", "af_nova", "af_river"],
}
HINDI_VOICES = ["hm_omega", "hm_psi", "hf_alpha", "hf_beta"]


def voice_for(sentence: str, cfg: TtsConfig) -> tuple[str, str]:
    """Pick (voice, language) for one sentence: Hindi voice for Devanagari, English otherwise."""
    if is_hindi(sentence):
        return cfg.voice_hi, "hi"
    return cfg.voice_en, "en-gb"


def smooth_edges(samples: np.ndarray) -> np.ndarray:
    """Fade the first and last few milliseconds so sentences join without clicks."""
    out = np.asarray(samples, dtype=np.float32).copy()
    n = min(_FADE, len(out) // 2)
    if n > 0:
        ramp = np.linspace(0.0, 1.0, n, dtype=np.float32)
        out[:n] *= ramp
        out[-n:] *= ramp[::-1]
    return out


def _load_kokoro():
    """Kokoro with a capped thread count, so synthesis never starves audio playback."""
    import onnxruntime as rt
    from kokoro_onnx import Kokoro

    model_path, voices_path = ensure_kokoro()
    opts = rt.SessionOptions()
    opts.intra_op_num_threads = max(2, min(8, (os.cpu_count() or 4) // 3))
    opts.inter_op_num_threads = 1
    session = rt.InferenceSession(str(model_path), sess_options=opts, providers=["CPUExecutionProvider"])
    return Kokoro.from_session(session, str(voices_path))


class Speaker:
    def __init__(self, cfg: TtsConfig) -> None:
        import sounddevice as sd

        self._sd = sd
        self.cfg = cfg
        self._kokoro = _load_kokoro()
        self._text_q: queue.Queue[tuple[int, str, np.ndarray]] = queue.Queue()
        self._audio_q: queue.Queue[tuple[int, np.ndarray]] = queue.Queue()
        self._gen = 0
        self._pending = 0
        self._lock = threading.Lock()
        self._idle = threading.Condition(self._lock)
        self.on_first_audio: Callable[[], None] | None = None
        # Everything sent to the speakers, for the echo canceller (hands-free, orion.audio.echo).
        self.on_played: Callable[[np.ndarray, int], None] | None = None
        self.meter = LevelMeter()  # how loud the voice is right now (for the orb)
        self._heard_until = 0.0
        self._rng = np.random.default_rng()
        self._cues: dict[str, np.ndarray] = {}  # short lines made in advance, so they play instantly
        # One stream for the whole session, with a generous buffer: no stutter, no restart per sentence.
        self._stream = sd.OutputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", latency="high")
        self._stream.start()
        threading.Thread(target=self._synth_loop, daemon=True, name="tts-synth").start()
        threading.Thread(target=self._play_loop, daemon=True, name="tts-play").start()

    # -- public ------------------------------------------------------------

    def voices(self) -> list[str]:
        return self._kokoro.get_voices()

    def warm_up(self) -> None:
        self._kokoro.create("Ready.", voice=self.cfg.voice_en, speed=self.cfg.speed, lang="en-gb")

    def say(self, sentence: str) -> None:
        """Queue one sentence to be spoken.

        The first sentence of a reply is cut at its first comma when it is long, so the first words
        are heard sooner (the voice takes longer to make a long sentence than a short clause).
        """
        if not sentence.strip():
            return
        with self._lock:
            starting = self._pending == 0
            gen = self._gen
        parts = first_clause(sentence) if starting else (sentence,)
        with self._lock:
            if gen != self._gen:
                return
            self._pending += len(parts)
        for i, part in enumerate(parts):
            last = i == len(parts) - 1
            gap = _GAP if last else _COMMA_GAP if part[-1:] in ",;:—–-" else _JOIN_GAP
            self._text_q.put((gen, part, gap))

    def prepare_cues(self, lines) -> None:
        """Make these short lines now (in the background), so cue() can play them instantly."""

        def make() -> None:
            for line in lines:
                try:
                    samples, _ = self._kokoro.create(line, voice=self.cfg.voice_en, speed=self.cfg.speed, lang="en-gb")
                except Exception:  # a filler is an extra; without it ORION just stays quiet a moment longer
                    continue
                self._cues[line] = np.concatenate([smooth_edges(samples), _COMMA_GAP])

        threading.Thread(target=make, daemon=True, name="tts-cues").start()

    def cue(self, line: str) -> bool:
        """Say a short filler at once, but only if nothing is being said. True if it was queued."""
        with self._lock:
            if self._pending > 0:
                return False
            self._pending += 1
            gen = self._gen
        audio = self._cues.get(line)
        if audio is None:
            self._text_q.put((gen, line, _COMMA_GAP))  # not made yet: made now (still quick, it's short)
        else:
            self._audio_q.put((gen, audio))
        return True

    def stop(self) -> None:
        """Stop speaking now and drop everything queued."""
        with self._lock:
            self._gen += 1
            self._pending = 0
            self._idle.notify_all()
        self.meter.clear()

    def wait(self) -> None:
        """Block until everything queued has been spoken (or stopped)."""
        with self._lock:
            self._idle.wait_for(lambda: self._pending == 0)

    def close(self) -> None:
        self.cfg.keep_awake = False  # no more hiss: the play loop goes back to waiting quietly
        self.stop()
        self._stream.stop()
        self._stream.close()

    @property
    def level(self) -> float:
        """Loudness (0..1) of what is coming out of the speakers right now."""
        return self.meter.current()

    @property
    def speaking(self) -> bool:
        with self._lock:
            return self._pending > 0

    # -- worker threads ----------------------------------------------------

    def _current(self, gen: int) -> bool:
        with self._lock:
            return gen == self._gen

    def _done_one(self, gen: int) -> None:
        with self._lock:
            if gen == self._gen and self._pending > 0:
                self._pending -= 1
                if self._pending == 0:
                    self._idle.notify_all()

    def _synth_loop(self) -> None:
        while True:
            gen, sentence, gap = self._text_q.get()
            if not self._current(gen):
                continue
            voice, lang = voice_for(sentence, self.cfg)
            try:
                samples, _ = self._kokoro.create(sentence, voice=voice, speed=self.cfg.speed, lang=lang)
            except Exception as exc:  # one bad sentence must not kill the voice
                print(f"  [voice] could not say that sentence: {exc}")
                self._done_one(gen)
                continue
            self._audio_q.put((gen, np.concatenate([smooth_edges(samples), gap])))

    def _track_level(self, chunk: np.ndarray) -> None:
        # Just written into the buffer: heard after the buffer ahead of it has played.
        now = time.perf_counter()
        start = max(now + float(self._stream.latency), self._heard_until)
        seconds = len(chunk) / SAMPLE_RATE
        self._heard_until = start + seconds
        self.meter.push(rms_level(chunk), start, seconds)

    @property
    def output_latency(self) -> float:
        return float(self._stream.latency)

    def _played(self, chunk: np.ndarray) -> None:
        hook = self.on_played
        if hook is not None:
            try:
                hook(chunk, SAMPLE_RATE)
            except Exception:  # the echo canceller must never stop the voice
                self.on_played = None

    def _keep_awake(self) -> None:
        """Nothing to say right now: keep the audio device busy with an inaudible hiss.
        (The write waits while the buffer is full, so this also paces the loop.)"""
        hiss = (self._rng.standard_normal(_CHUNK) * _AWAKE_LEVEL).astype(np.float32)
        try:
            self._stream.write(hiss)
        except Exception:  # the stream was closed (ORION is stopping)
            time.sleep(0.05)
            return
        self._played(hiss)

    def _play_loop(self) -> None:
        while True:
            try:
                gen, samples = self._audio_q.get(timeout=0.04 if self.cfg.keep_awake else None)
            except queue.Empty:
                self._keep_awake()
                continue
            if not self._current(gen):
                continue
            if self.on_first_audio:
                callback, self.on_first_audio = self.on_first_audio, None
                callback()
            for start in range(0, len(samples), _CHUNK):
                if not self._current(gen):
                    break  # interrupted: stop within ~50 ms
                chunk = samples[start : start + _CHUNK]
                self._stream.write(chunk)
                self._track_level(chunk)
                self._played(chunk)
            self._done_one(gen)
