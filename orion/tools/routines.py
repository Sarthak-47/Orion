"""Routines (Tier 1): one phrase runs several steps, e.g. "study mode" = open VS Code, volume 30, close Spotify.

Each step is an instant command ORION already understands ("open vs code", "set the volume to 30",
"pause the music", "search youtube for lofi"), so a routine can only do what you could ask for step
by step, and every step still goes through the gatekeeper and the voice check. Steps are checked
when you save a routine, so a routine never fails halfway on a step ORION doesn't know.
Saved to data/routines.json (on this PC only).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path

from orion.paths import DATA

ROUTINES_FILE = DATA / "routines.json"
MAX_STEPS = 10
MAX_ROUTINES = 30


def clean_name(name: str) -> str:
    name = re.sub(r"[^\w\s-]", "", name.strip().lower())
    name = re.sub(r"^(the|my)\s+", "", name)
    return re.sub(r"\s+(routine)$", "", re.sub(r"\s+", " ", name)).strip()


def split_steps(steps: str) -> list[str]:
    """'open vs code; set the volume to 30 and close spotify' -> three steps."""
    parts = re.split(r"\s*(?:;|\n|,\s*then\s+|\bthen\b|,\s*and\s+|\band then\b|,)\s*", steps)
    out = []
    for part in parts:
        out += [
            p
            for p in re.split(
                r"\s+and\s+(?=(?:open|close|switch|set|turn|mute|unmute|pause|play|resume|next|search|start)\b)", part
            )
            if p
        ]
    return [p.strip(" .") for p in out if p.strip(" .")]


class Routines:
    def __init__(
        self,
        path: Path = ROUTINES_FILE,
        understands: Callable[[str], bool] = lambda _step: False,
        run_step: Callable[[str], str] = lambda step: f"Can't run {step!r}.",
    ) -> None:
        self.path = path
        self.understands = understands  # set by the app: is this step an instant command?
        self.run_step = run_step  # set by the app: run one step through the gatekeeper
        self._items: dict[str, list[str]] = self._load()

    def _load(self) -> dict[str, list[str]]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return {str(k): [str(s) for s in v] for k, v in data.items()}
        except (FileNotFoundError, ValueError, AttributeError):
            return {}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self._items, indent=1, ensure_ascii=False), encoding="utf-8")

    def names(self) -> list[str]:
        return list(self._items)

    def find(self, said: str) -> str | None:
        """The routine this phrase runs ("study mode", "start study mode", "run my study mode routine")."""
        said = clean_name(
            re.sub(r"^\s*(please\s+)?(start|run|activate|begin|do|switch to|go into)\s+", "", said, flags=re.I)
        )
        return said if said in self._items else None

    # -- the tools ---------------------------------------------------------------------

    def save_routine(self, name: str, steps: str) -> str:
        """Create or replace a routine: a name and its steps, e.g. 'open vs code; set the volume to 30'."""
        key = clean_name(name)
        if not key:
            return "The routine needs a name. Ask the user."
        parts = split_steps(steps)
        if not parts:
            return "The routine needs at least one step. Ask the user what it should do."
        if len(parts) > MAX_STEPS:
            return f"A routine can have at most {MAX_STEPS} steps."
        unknown = [p for p in parts if not self.understands(p)]
        if unknown:
            return (
                "Not saved: these steps aren't things ORION can do as commands: "
                + "; ".join(repr(u) for u in unknown)
                + ". Steps can open/close/switch apps, change the volume, control music, set timers and open searches."
            )
        if key not in self._items and len(self._items) >= MAX_ROUTINES:
            return f"There are already {MAX_ROUTINES} routines; delete one first."
        self._items[key] = parts
        self._save()
        return f"Saved the {key} routine ({len(parts)} steps): " + "; ".join(parts) + f". Say '{key}' to run it."

    def run_routine(self, name: str) -> str:
        """Run a saved routine's steps in order."""
        key = self.find(name) or clean_name(name)
        steps = self._items.get(key)
        if steps is None:
            known = ", ".join(self._items) or "none yet"
            return f"No routine called {name!r}. Saved routines: {known}."
        results = [f"{step}: {self.run_step(step)}" for step in steps]
        return f"Ran the {key} routine. " + " | ".join(results)

    def list_routines(self) -> str:
        """List the saved routines and their steps."""
        if not self._items:
            return "No routines saved yet."
        return "Routines: " + " / ".join(f"{k} = {'; '.join(v)}" for k, v in self._items.items())

    def delete_routine(self, name: str) -> str:
        """Delete a saved routine."""
        key = self.find(name) or clean_name(name)
        if self._items.pop(key, None) is None:
            return f"No routine called {name!r}."
        self._save()
        return f"Deleted the {key} routine."
