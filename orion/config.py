"""Load ORION settings from config/orion.toml."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

from orion.paths import CONFIG, DATA


@dataclass
class AssistantConfig:
    name: str = "Orion"
    user_title: str = "sir"


@dataclass
class BrainConfig:
    model: str = "qwen3:8b"
    host: str = "127.0.0.1"
    port: int = 11435
    ollama_exe: str = ""
    context_tokens: int = 4096
    max_reply_tokens: int = 600  # about 450 words: plenty for a spoken answer
    keep_alive: int | str = "30m"
    history_turns: int = 10

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"


@dataclass
class SttConfig:
    model: str = "large-v3-turbo"
    device: str = "cuda"
    compute_type: str = "int8_float16"
    cpu_model: str = "small"
    cpu_compute_type: str = "int8"
    languages: list[str] = field(default_factory=lambda: ["en"])


@dataclass
class TtsConfig:
    voice_en: str = "bf_emma"
    voice_hi: str = "hf_beta"
    speed: float = 0.95


@dataclass
class InputConfig:
    talk_key: str = "alt_r"
    quiet_hotkey: str = "ctrl+alt+z"
    kill_hotkey: str = "ctrl+alt+k"
    type_hotkey: str = "ctrl+alt+j"
    screen_hotkey: str = "ctrl+alt+w"
    selfcheck_hotkey: str = "ctrl+alt+f11"
    debug_hotkey: str = "ctrl+alt+f12"


@dataclass
class UiConfig:
    orb: bool = True
    orb_size: int = 200  # window size in pixels; the sphere itself is a bit over half of it
    orb_corner: str = "bottom-right"  # bottom-right, bottom-left, top-right, top-left


@dataclass
class PowerConfig:
    # On battery: speech recognition on the CPU (small model) and a slower orb, to save power.
    battery_saver: bool = True


@dataclass
class ToolsConfig:
    fast_path: bool = True  # common commands ("volume badha do") run instantly without the brain
    weather: bool = True  # uses Open-Meteo over the internet (free, no key)
    home_city: str = ""  # empty: ORION asks which city
    read_folders: list[str] = field(default_factory=list)  # empty: Documents, Downloads, Desktop


@dataclass
class Config:
    assistant: AssistantConfig = field(default_factory=AssistantConfig)
    brain: BrainConfig = field(default_factory=BrainConfig)
    stt: SttConfig = field(default_factory=SttConfig)
    tts: TtsConfig = field(default_factory=TtsConfig)
    input: InputConfig = field(default_factory=InputConfig)
    ui: UiConfig = field(default_factory=UiConfig)
    tools: ToolsConfig = field(default_factory=ToolsConfig)
    power: PowerConfig = field(default_factory=PowerConfig)


def _fill(section_cls: type, values: dict[str, Any]) -> Any:
    known = {f.name for f in fields(section_cls)}
    unknown = set(values) - known
    if unknown:
        raise ValueError(f"Unknown setting(s) in [{section_cls.__name__}]: {sorted(unknown)}")
    return section_cls(**values)


USER_SETTINGS = DATA / "settings.toml"


def _read_toml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with path.open("rb") as fh:
        return tomllib.load(fh)


def load_config(path: Path | None = None, user_path: Path | None = None) -> Config:
    """Read the shared defaults (config/orion.toml, in git), then your own settings on top
    (data/settings.toml: never committed, so your city or name never reach GitHub).
    Missing sections or keys fall back to defaults; unknown ones are an error."""
    path = path or CONFIG / "orion.toml"
    raw = _read_toml(path)
    user = _read_toml(user_path if user_path is not None else USER_SETTINGS)
    for section, values in user.items():
        if isinstance(values, dict):
            raw.setdefault(section, {}).update(values)
        else:
            raw[section] = values
    cfg = Config()
    for f in fields(Config):
        if f.name in raw:
            setattr(cfg, f.name, _fill(type(getattr(cfg, f.name)), raw[f.name]))
    unknown_sections = set(raw) - {f.name for f in fields(Config)}
    if unknown_sections:
        raise ValueError(f"Unknown section(s) in {path.name}: {sorted(unknown_sections)}")
    return cfg
