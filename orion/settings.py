"""Your own settings, saved to data/settings.toml (git-ignored: never committed or pushed).

They sit on top of the shared defaults in config/orion.toml, so personal details such as your
home city or name stay on this PC.
"""

from __future__ import annotations

import json
import tomllib
from pathlib import Path
from typing import Any

from orion.config import USER_SETTINGS, Config, _fill

HEADER = "# Your own ORION settings (written by setup and --voices). Not shared: this file is git-ignored.\n"


def _value(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int | float):
        return repr(v)
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)  # a JSON string is a valid TOML basic string
    if isinstance(v, list):
        return "[" + ", ".join(_value(x) for x in v) + "]"
    raise TypeError(f"Can't save {type(v).__name__} in settings")


def dumps(data: dict[str, dict[str, Any]]) -> str:
    out = [HEADER]
    for section, values in data.items():
        out.append(f"\n[{section}]\n")
        for key, value in values.items():
            out.append(f"{key} = {_value(value)}\n")
    return "".join(out)


def save_user_settings(updates: dict[str, dict[str, Any]], path: Path | None = None) -> Path:
    """Merge `updates` ({"section": {"key": value}}) into your settings file and save it.
    Each value is checked against the settings ORION knows, so a typo can't break start-up."""
    path = path or USER_SETTINGS
    current: dict[str, dict[str, Any]] = {}
    if path.exists():
        with path.open("rb") as fh:
            current = tomllib.load(fh)
    for section, values in updates.items():
        current.setdefault(section, {}).update(values)
    defaults = Config()
    for section, values in current.items():
        if not hasattr(defaults, section):
            raise ValueError(f"Unknown settings section [{section}]")
        _fill(type(getattr(defaults, section)), values)  # raises on an unknown key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dumps(current), encoding="utf-8")
    return path
