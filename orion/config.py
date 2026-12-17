"""Load ORION settings from config/orion.toml."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

from orion.paths import CONFIG, DATA


@dataclass
class BrainConfig:
    model: str = "qwen3:8b"
    # Stands in for the brain while GPU memory is low (a game, a big app), and steps back when there's room.
    # "" for never. Download it with: python -m orion --get-small-brain
    small_model: str = "qwen3:4b-instruct"  # the instruct one: "qwen3:4b" always thinks out loud
    host: str = "127.0.0.1"
    port: int = 11435
    ollama_exe: str = ""
    context_tokens: int = 4096
    max_reply_tokens: int = 1500  # spoken answers are short; documents written by the brain need room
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
    voice_hi: str = "hf_beta"  # unused while ORION is English-only
    speed: float = 0.95
    # Keep the speakers awake between replies with an inaudible hiss. Bluetooth earbuds and some
    # laptop speakers doze off in silence and cut off the first word when ORION starts talking.
    keep_awake: bool = True


@dataclass
class InputConfig:
    talk_key: str = "alt_r"
    quiet_hotkey: str = "ctrl+alt+z"
    kill_hotkey: str = "ctrl+alt+k"
    type_hotkey: str = "ctrl+alt+j"
    screen_hotkey: str = "ctrl+alt+w"
    selfcheck_hotkey: str = "ctrl+alt+f11"
    debug_hotkey: str = "ctrl+alt+f12"
    toggle_hotkey: str = "ctrl+alt+b"  # show or hide the orb
    area_hotkey: str = "ctrl+alt+p"  # drag a box on screen and ask about it
    briefing_hotkey: str = "ctrl+alt+g"  # your daily briefing, any time
    desk_hotkey: str = "ctrl+alt+d"  # the Desk: your day on one screen
    memory_hotkey: str = "ctrl+alt+m"  # the memory viewer and diary
    hands_free_hotkey: str = "ctrl+alt+h"  # hands-free on/off: say "Orion" instead of holding the talk key
    pen_hotkey: str = "ctrl+alt+n"  # draw on the screen with the mouse; Esc wipes it
    list_hotkey: str = "ctrl+alt+l"  # your to-do list as a card


@dataclass
class UiConfig:
    orb: bool = True
    orb_size: int = 200  # window size in pixels; the sphere itself is a bit over half of it (always bottom-right)
    hide_from_capture: bool = True  # ORION's windows don't appear in screenshots, recordings or screen shares
    capsule: bool = True  # the status capsule at the top of the screen during a conversation
    cards: bool = True  # answer cards in the top-right corner (inbox lists, your day, saved drafts)
    circle_while_talking: bool = True  # hold the talk key and draw round something to ask about it
    cursor_mode: bool = False  # the orb rides along with the mouse pointer instead of sitting in the corner


@dataclass
class VoiceIdConfig:
    # Speaker verification: once you've enrolled (python -m orion --enroll), only your voice can make
    # ORION act or go online; other voices can still chat.
    enabled: bool = True
    threshold: float = 0.35  # how alike a voice must be to yours (0-1); higher is stricter


@dataclass
class ListenConfig:
    # Hands-free (Phase 7a): say "Orion" anywhere in a sentence instead of holding the talk key, and
    # interrupt ORION by voice. Needs your voiceprint (python -m orion --enroll): only your voice is ever
    # transcribed. Toggle any time with Ctrl+Alt+H, the tray, or "start/stop listening".
    hands_free: bool = False  # on when ORION starts
    follow_up_seconds: float = 6.0  # after an answer, go on without saying "Orion" for this long
    echo_cancellation: bool = True  # take ORION's own voice out of the microphone (talk over it)
    join_minutes: float = 30.0  # "join the conversation" ends by itself after this


@dataclass
class MemoryConfig:
    # ORION remembers what you tell it about yourself ("remember that ...") in data/memory/memory.db,
    # on this PC only. Say "what do you know about me?" or "forget that"; wipe it all with
    # python -m orion --delete-memory.
    enabled: bool = True
    save_conversations: bool = True  # past conversations, searchable ("what did I ask about the trip?")
    keep_days: int = 90  # conversations older than this are forgotten


@dataclass
class ProactiveConfig:
    # ORION speaking up on its own: the daily briefing, meeting alerts, new urgent emails, breaks,
    # a low battery and scheduled checks. It only tells you; it never acts by itself.
    enabled: bool = True
    briefing: bool = True  # on the first conversation of the day, and on "good morning" / "brief me"
    city: str = ""  # for weather and air quality in the briefing and the orb's mood; empty: left out
    quiet_hours: str = "23:00-07:00"  # nothing is said then (urgent things get a silent card); "" for none
    meeting_alert_minutes: int = 10  # 0: no meeting alerts
    break_after_hours: float = 3.0  # "you've been at it for 3 hours"; 0: never
    watch_senders: list[str] = field(default_factory=list)  # always mention new mail from these names/addresses
    mood: bool = True  # the orb's colour shifts gently with the time of day (and rain, with a city set)
    # Your day wrapped up, once each evening from this time (if you've used ORION today); "" for never.
    # "How was my day?" gives it at any time.
    evening_summary: str = "21:00"
    # Headlines in the briefing and for "what's the news?" (online: the internet switch applies).
    # Any of "google_india", "bbc", "the_hindu"; [] for no news.
    news: list[str] = field(default_factory=lambda: ["google_india", "bbc", "the_hindu"])


@dataclass
class PowerConfig:
    # On battery: speech recognition on the CPU (small model) and a slower orb, to save power.
    battery_saver: bool = True


@dataclass
class ToolsConfig:
    fast_path: bool = True  # common commands ("turn it up a bit") run instantly without the brain
    # Internet switch. Off: ORION asks before any task that needs the internet. Changed only by
    # your command ("turn on the internet" / "go offline"); the choice is saved in data/settings.toml.
    internet: bool = False
    read_folders: list[str] = field(default_factory=list)  # empty: Documents, Downloads, Desktop
    # Mail and calendar (read-only): "none", "gmail" (your Gmail and Google Calendar; sign in with
    # `python -m orion --connect-google`), or "fake" (a test inbox; also `python -m orion --fake-mail`).
    mail: str = "none"
    # Sending email (Phase 6). Off: ORION only saves drafts. On: it can prepare an email or reply, which goes
    # out only when you click Send on its confirmation card (with your PIN, if set; at most 5 an hour).
    send_email: bool = False
    # Calendar invitations (Phase 9). Off: ORION only adds tentative events with no guests. On: it can prepare
    # an invitation, which goes out only when you click Send on its confirmation card.
    send_invites: bool = False
    # Answering calendar invitations (Phase 10): yes / no / maybe, on a confirmation card; Google tells the
    # organiser only when you click there.
    answer_invites: bool = False
    # Seeing pictures, charts and diagrams on screen (Phase 7b): a small vision model in ORION's own Ollama.
    # "" turns it off. Download it with: python -m orion --get-vision
    vision_model: str = "qwen2.5vl:3b"


@dataclass
class McpConfig:
    # Outside services through MCP (Phase 9): only the official reference servers, each connected after your
    # click on a confirmation card. Their tools ask before every use unless you give a tool a tier here.
    # Example (in config/orion.toml):
    #   [[mcp.servers]]
    #   name = "time"
    #   command = "uvx"
    #   args = ["mcp-server-time", "--local-timezone=Asia/Kolkata"]
    #   tiers = { get_current_time = "read" }
    servers: list[dict] = field(default_factory=list)


@dataclass
class Config:
    brain: BrainConfig = field(default_factory=BrainConfig)
    stt: SttConfig = field(default_factory=SttConfig)
    tts: TtsConfig = field(default_factory=TtsConfig)
    input: InputConfig = field(default_factory=InputConfig)
    ui: UiConfig = field(default_factory=UiConfig)
    tools: ToolsConfig = field(default_factory=ToolsConfig)
    power: PowerConfig = field(default_factory=PowerConfig)
    voice: VoiceIdConfig = field(default_factory=VoiceIdConfig)
    listen: ListenConfig = field(default_factory=ListenConfig)
    memory: MemoryConfig = field(default_factory=MemoryConfig)
    proactive: ProactiveConfig = field(default_factory=ProactiveConfig)
    mcp: McpConfig = field(default_factory=McpConfig)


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
