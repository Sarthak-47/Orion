"""Download voice model files into the project and verify their checksums."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

import httpx

from orion.paths import MODELS

KOKORO_DIR = MODELS / "kokoro"
WHISPER_DIR = MODELS / "whisper"

_KOKORO_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"


@dataclass(frozen=True)
class ModelFile:
    name: str
    url: str
    size: int
    sha256: str


# Sizes match the official release; hashes were recorded from the official download.
KOKORO_FILES = (
    ModelFile(
        "kokoro-v1.0.onnx",
        _KOKORO_URL + "kokoro-v1.0.onnx",
        325_532_387,
        "7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5",
    ),
    ModelFile(
        "voices-v1.0.bin",
        _KOKORO_URL + "voices-v1.0.bin",
        28_214_398,
        "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
    ),
)


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def ensure_file(spec: ModelFile, folder: Path) -> Path:
    """Download `spec` into `folder` if missing, then verify size and checksum."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / spec.name
    if not path.exists() or path.stat().st_size != spec.size:
        print(f"  Downloading {spec.name} ...")
        part = path.with_suffix(path.suffix + ".part")
        with httpx.stream("GET", spec.url, follow_redirects=True, timeout=None) as resp:
            resp.raise_for_status()
            with part.open("wb") as fh:
                for block in resp.iter_bytes(1 << 20):
                    fh.write(block)
        part.replace(path)
    if sha256_of(path) != spec.sha256:
        path.unlink()
        raise RuntimeError(f"{spec.name} failed its checksum and was deleted. Try again.")
    return path


def ensure_kokoro() -> tuple[Path, Path]:
    model, voices = (ensure_file(f, KOKORO_DIR) for f in KOKORO_FILES)
    return model, voices
