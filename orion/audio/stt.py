"""Microphone capture and speech-to-text (faster-whisper)."""

from __future__ import annotations

import os
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from orion.audio.levels import rms_level
from orion.audio.models import WHISPER_DIR
from orion.config import SttConfig

SAMPLE_RATE = 16_000


def _add_cuda_dlls() -> None:
    """Let ctranslate2 find the CUDA libraries installed inside the venv (Windows)."""
    if sys.platform != "win32":
        return
    nvidia = Path(sys.prefix) / "Lib" / "site-packages" / "nvidia"
    for sub in ("cublas", "cudnn", "cuda_nvrtc"):
        bin_dir = nvidia / sub / "bin"
        if bin_dir.is_dir():
            os.add_dll_directory(str(bin_dir))
            os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ.get("PATH", "")


@dataclass
class Transcript:
    text: str
    language: str
    seconds: float


class Recorder:
    """Records from the default microphone between start() and stop()."""

    def __init__(self) -> None:
        import sounddevice as sd

        self._sd = sd
        self._chunks: list[np.ndarray] = []
        self._lock = threading.Lock()
        self._stream = None
        self.level = 0.0  # loudness of the latest mic chunk, 0..1 (for the orb)

    def _callback(self, indata, frames, time, status) -> None:  # noqa: ARG002
        chunk = indata[:, 0].copy()
        self.level = rms_level(chunk)
        with self._lock:
            self._chunks.append(chunk)

    def start(self) -> None:
        with self._lock:
            self._chunks = []
        self._stream = self._sd.InputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="float32", callback=self._callback
        )
        self._stream.start()

    def stop(self) -> np.ndarray:
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None
        self.level = 0.0
        with self._lock:
            audio = np.concatenate(self._chunks) if self._chunks else np.zeros(0, np.float32)
            self._chunks = []
        return audio


def model_source(name: str) -> str:
    """A local copy in models/whisper/<name>/ (if it has model.bin) is used instead of downloading."""
    local = WHISPER_DIR / name
    return str(local) if (local / "model.bin").is_file() else name


class Transcriber:
    """Whisper on the GPU, falling back to a smaller model on the CPU."""

    def __init__(self, cfg: SttConfig) -> None:
        _add_cuda_dlls()
        from faster_whisper import WhisperModel

        WHISPER_DIR.mkdir(parents=True, exist_ok=True)
        self.device = cfg.device
        self.languages = tuple(cfg.languages)
        try:
            self._model = WhisperModel(
                model_source(cfg.model),
                device=cfg.device,
                compute_type=cfg.compute_type,
                download_root=str(WHISPER_DIR),
            )
            # Run once so CUDA problems show up now, not on the first question.
            self._model.transcribe(np.zeros(SAMPLE_RATE, np.float32), beam_size=1)
        except Exception as exc:  # GPU missing, out of memory, or CUDA libraries absent
            print(f"  Speech-to-text on GPU failed ({exc}); using CPU model '{cfg.cpu_model}'.")
            self.device = "cpu"
            self._model = WhisperModel(
                model_source(cfg.cpu_model),
                device="cpu",
                compute_type=cfg.cpu_compute_type,
                download_root=str(WHISPER_DIR),
            )

    def transcribe(self, audio: np.ndarray) -> Transcript:
        seconds = len(audio) / SAMPLE_RATE
        if seconds < 0.3:
            return Transcript("", "en", seconds)
        language = self._pick_language(audio)
        segments, _ = self._model.transcribe(
            audio,
            language=language,
            beam_size=1,
            vad_filter=True,
            # Helps Whisper with Indian names and places.
            initial_prompt="Orion, India.",
        )
        text = " ".join(s.text.strip() for s in segments).strip()
        return Transcript(text, language, seconds)

    def _pick_language(self, audio: np.ndarray) -> str:
        """Detect the language, but only choose between the ones ORION speaks."""
        if len(self.languages) == 1:
            return self.languages[0]  # English only: no detection needed (faster)
        _, _, all_probs = self._model.detect_language(audio)
        return pick_language(all_probs, self.languages)


def pick_language(probs: list[tuple[str, float]], allowed: tuple[str, ...]) -> str:
    """Most likely allowed language. Whisper often hears Hindi as Urdu (same spoken language,
    different script), so unless Urdu itself is allowed, its score counts towards Hindi."""
    scores = dict.fromkeys(allowed, 0.0)
    for lang, p in probs:
        key = "hi" if lang == "ur" and "ur" not in scores and "hi" in scores else lang
        if key in scores:
            scores[key] += p
    return max(scores, key=lambda k: scores[k])
