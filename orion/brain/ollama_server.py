"""Run ORION's own Ollama server, with everything stored inside the project.

Project rule: nothing leaves the project folder. ORION does not use the
globally installed Ollama's model folder or settings; it starts a separate
`ollama serve` on its own port with models in ./models/ollama and Ollama's
home/app-data folders redirected into ./.cache/ollama-home.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import httpx

from orion.config import BrainConfig
from orion.paths import CACHE, LOGS, MODELS, TMP

OLLAMA_MODELS_DIR = MODELS / "ollama"
OLLAMA_HOME = CACHE / "ollama-home"
_DEFAULT_EXE = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"


def find_ollama(configured: str = "") -> Path:
    for candidate in (configured, shutil.which("ollama") or "", str(_DEFAULT_EXE)):
        if candidate and Path(candidate).is_file():
            return Path(candidate)
    raise FileNotFoundError("ollama.exe not found. Install Ollama or set brain.ollama_exe in config/orion.toml.")


def server_env(cfg: BrainConfig) -> dict[str, str]:
    """Environment for the Ollama process: every path it writes points into the project."""
    home = str(OLLAMA_HOME)
    env = dict(os.environ)
    env.update(
        {
            "OLLAMA_HOST": f"{cfg.host}:{cfg.port}",
            "OLLAMA_MODELS": str(OLLAMA_MODELS_DIR),
            "USERPROFILE": home,
            "HOME": home,
            "LOCALAPPDATA": str(OLLAMA_HOME / "appdata" / "local"),
            "APPDATA": str(OLLAMA_HOME / "appdata" / "roaming"),
            "TMP": str(TMP),
            "TEMP": str(TMP),
        }
    )
    return env


def is_running(cfg: BrainConfig) -> bool:
    try:
        return httpx.get(f"{cfg.base_url}/api/version", timeout=1.0).status_code == 200
    except httpx.HTTPError:
        return False


class OllamaServer:
    """Starts ORION's Ollama if it is not already running, and stops it on exit."""

    def __init__(self, cfg: BrainConfig) -> None:
        self.cfg = cfg
        self._proc: subprocess.Popen[bytes] | None = None

    def start(self, timeout: float = 30.0) -> None:
        if is_running(self.cfg):
            return
        for folder in (OLLAMA_MODELS_DIR, OLLAMA_HOME, LOGS):
            folder.mkdir(parents=True, exist_ok=True)
        log = (LOGS / "ollama.log").open("ab")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self._proc = subprocess.Popen(
            [str(find_ollama(self.cfg.ollama_exe)), "serve"],
            env=server_env(self.cfg),
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=flags,
        )
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if is_running(self.cfg):
                return
            if self._proc.poll() is not None:
                raise RuntimeError("Ollama exited during start-up; see logs/ollama.log")
            time.sleep(0.3)
        raise TimeoutError(f"Ollama did not start within {timeout:.0f}s; see logs/ollama.log")

    def stop(self) -> None:
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._proc.kill()
        self._proc = None

    def has_model(self, name: str = "") -> bool:
        name = name or self.cfg.model
        tags = httpx.get(f"{self.cfg.base_url}/api/tags", timeout=5.0).json()
        names = {m.get("name") for m in tags.get("models", [])}
        return name in names or f"{name}:latest" in names

    def pull_model(self, name: str = "") -> None:
        """Download a model (the brain by default) into ./models/ollama, printing progress."""
        with httpx.stream(
            "POST", f"{self.cfg.base_url}/api/pull", json={"model": name or self.cfg.model}, timeout=None
        ) as resp:
            last = ""
            for line in resp.iter_lines():
                if not line:
                    continue
                data = json.loads(line)
                if err := data.get("error"):
                    raise RuntimeError(f"Model download failed: {err}")
                status = data.get("status", "")
                total, done = data.get("total"), data.get("completed")
                msg = f"{status} {done * 100 // total}%" if total and done else status
                if msg != last:
                    print(f"\r  {msg:<60}", end="", flush=True)
                    last = msg
            print()
