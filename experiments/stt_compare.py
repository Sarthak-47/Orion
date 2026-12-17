"""Experiment: Whisper (ORION's speech recognition) against Parakeet and Gemma 4 E4B hearing audio directly.

Runs each on the same recorded sentences with known text and prints the word error rate and the time per
clip. Usage (from the project folder):

    .venv\\Scripts\\python.exe experiments\\stt_compare.py <folder with clips.tsv> [whisper] [parakeet] [gemma]

Parakeet runs through onnx-asr on the CPU, with its model in models/parakeet. Gemma 4 E4B runs in the global
Ollama (the owner allowed that for experiments), through its OpenAI-style transcription endpoint.
"""

from __future__ import annotations

import io
import os
import sys
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from orion.paths import MODELS, setup_local_env  # noqa: E402

setup_local_env()
os.environ["HF_HOME"] = str(MODELS / "huggingface")  # the Parakeet download stays with the models
os.environ["HF_HUB_CACHE"] = str(MODELS / "huggingface" / "hub")

import numpy as np  # noqa: E402

from orion.accent import load_clips, wer  # noqa: E402

PARAKEET = "nemo-parakeet-tdt-0.6b-v2"
GLOBAL_OLLAMA = "http://127.0.0.1:11434"
GEMMA = "gemma4:e4b"


def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        frames = w.readframes(w.getnframes())
        audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
        if w.getnchannels() > 1:
            audio = audio.reshape(-1, w.getnchannels()).mean(axis=1)
        if w.getframerate() != 16000:
            raise SystemExit(f"{path.name}: expected 16 kHz audio")
    return audio


def whisper_engine():
    from orion.audio.stt import Transcriber
    from orion.config import load_config

    transcriber = Transcriber(load_config().stt)
    transcriber.transcribe(np.zeros(16000, dtype=np.float32))  # warm up
    return lambda path: transcriber.transcribe(read_wav(path)).text


def parakeet_engine():
    import onnx_asr

    model = onnx_asr.load_model(PARAKEET, quantization="int8")
    return lambda path: model.recognize(str(path))


def gemma_engine():
    import httpx

    client = httpx.Client(base_url=GLOBAL_OLLAMA, timeout=120.0)

    def hear(path: Path) -> str:
        data = path.read_bytes()
        resp = client.post(
            "/v1/audio/transcriptions",
            data={"model": GEMMA, "language": "en"},
            files={"file": (path.name, io.BytesIO(data), "audio/wav")},
        )
        resp.raise_for_status()
        return resp.json().get("text", "")

    return hear


ENGINES = {"whisper": whisper_engine, "parakeet": parakeet_engine, "gemma": gemma_engine}


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    folder = Path(sys.argv[1])
    clips = load_clips(folder)
    if not clips:
        print(f"No clips in {folder}")
        return 1
    names = [a for a in sys.argv[2:] if a in ENGINES] or list(ENGINES)
    for name in names:
        try:
            hear = ENGINES[name]()
        except Exception as exc:
            print(f"{name:9s} could not start: {exc}")
            continue
        pairs, spent, failed = [], 0.0, 0
        for clip in clips:
            started = time.perf_counter()
            try:
                heard = hear(folder / clip.file)
            except Exception:
                heard, failed = "", failed + 1
            spent += time.perf_counter() - started
            pairs.append((clip.text, heard))
        print(
            f"{name:9s} WER {wer(pairs) * 100:5.1f}%   {spent / len(clips) * 1000:6.0f} ms per clip   ({failed} failed)"
        )
        for ref, heard in pairs[:3]:
            print(f"           {ref!r} -> {heard!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
