"""Experiment: run ORION's whole eval suite with another brain model.

    .venv\\Scripts\\python.exe experiments\\brain_compare.py <model> [global] [case ids...]

"global" uses the global Ollama on port 11434 (the owner allowed that for experiments: qwen3.5:9b and
gemma4:e4b live there); otherwise ORION's own Ollama in models/ollama. The real config is not changed.
"""

from __future__ import annotations

import runpy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import orion.config as config  # noqa: E402


def main() -> None:
    if len(sys.argv) < 2:
        print(__doc__)
        raise SystemExit(1)
    model, rest = sys.argv[1], sys.argv[2:]
    use_global = bool(rest) and rest[0] == "global"
    if use_global:
        rest = rest[1:]
    original = config.load_config

    def patched(*args, **kwargs):
        cfg = original(*args, **kwargs)
        cfg.brain.model = model
        if use_global:
            cfg.brain.port = 11434
        return cfg

    config.load_config = patched
    sys.argv = ["orion.evals", *rest]
    runpy.run_module("orion.evals", run_name="__main__")


if __name__ == "__main__":
    main()
