"""Project-local folders.

Project rule: nothing leaves the project folder. Every cache, model, temp file,
log and piece of data ORION or its libraries create is redirected here.
Call `setup_local_env()` before importing any library that downloads or caches.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".cache"
TMP = ROOT / ".tmp"
MODELS = ROOT / "models"
DATA = ROOT / "data"
OUTPUT = ROOT / "output"  # documents ORION creates for you (git-ignored)
LOGS = ROOT / "logs"
CONFIG = ROOT / "config"

# Environment variables that libraries use to decide where to write.
_ENV_DIRS = {
    "HF_HOME": CACHE / "huggingface",
    "HF_HUB_CACHE": CACHE / "huggingface" / "hub",
    "XDG_CACHE_HOME": CACHE,
    "TORCH_HOME": CACHE / "torch",
    "PIP_CACHE_DIR": CACHE / "pip",
    "TMP": TMP,
    "TEMP": TMP,
    "TMPDIR": TMP,
}


def setup_local_env() -> dict[str, str]:
    """Point every known cache/temp location into the project and create the folders.

    Returns the variables that were set, for logging and tests.
    """
    for folder in (CACHE, TMP, MODELS, DATA, LOGS):
        folder.mkdir(parents=True, exist_ok=True)
    applied: dict[str, str] = {}
    for name, folder in _ENV_DIRS.items():
        folder.mkdir(parents=True, exist_ok=True)
        os.environ[name] = str(folder)
        applied[name] = str(folder)
    # Python caches the temp dir on first use; make sure it is ours.
    tempfile.tempdir = str(TMP)
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    # Windows without Developer Mode can't make symlinks; HF falls back to copies, which is fine.
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    # The newer "xet" download method stalled on this connection; plain HTTP downloads reliably.
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
    return applied


def is_inside_project(path: str | os.PathLike[str]) -> bool:
    """True if `path` resolves to a location inside the project folder."""
    try:
        Path(path).resolve().relative_to(ROOT)
    except ValueError:
        return False
    return True
