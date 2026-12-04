"""First-run setup (~30 seconds): ORION's name, how it addresses you, your city, privacy, the orb, the voice.

Runs once, the first time ORION starts in a terminal; run it again any time with
`python -m orion --setup`. Answers are saved to data/settings.toml (only on this PC, never pushed).
Every question has a default, so pressing Enter all the way through works.
"""

from __future__ import annotations

from collections.abc import Callable

from orion.config import Config
from orion.paths import DATA

SETUP_DONE = DATA / ".setup_done"
CORNERS = ["bottom-right", "bottom-left", "top-right", "top-left"]


def needs_setup() -> bool:
    return not SETUP_DONE.exists()


def mark_done() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    SETUP_DONE.write_text("Setup finished. Delete this file (or run python -m orion --setup) to run it again.\n")


def _yes(answer: str, default: bool) -> bool:
    answer = answer.strip().lower()
    if not answer:
        return default
    return answer in ("y", "yes", "yeah", "sure", "ok")


def run_wizard(
    cfg: Config,
    ask: Callable[[str], str] = input,
    say: Callable[[str], None] = print,
    pick_voice: Callable[[Config], str | None] | None = None,
) -> dict[str, dict]:
    """Ask the setup questions and return the settings to save ({"section": {"key": value}})."""
    say("\nWelcome! A few quick questions to set ORION up (about 30 seconds). Press Enter to keep a default.\n")
    updates: dict[str, dict] = {"assistant": {}, "tools": {}, "ui": {}}

    name = ask(f"1. What should I call myself? [{cfg.assistant.name}] ").strip()
    if name:
        updates["assistant"]["name"] = name[:30]
    title = ask(f"2. How should I address you (e.g. sir, ma'am, or your name)? [{cfg.assistant.user_title}] ").strip()
    if title:
        updates["assistant"]["user_title"] = title[:30]

    city = ask(
        "3. Your city, for weather (stays on this PC; Enter to skip and I'll ask when needed) "
        f"[{cfg.tools.home_city or 'none'}] "
    ).strip()
    if city:
        updates["tools"]["home_city"] = city[:60]

    weather = _yes(
        ask("4. Privacy: may I use the internet for weather? Only a city name goes out, to Open-Meteo. [Y/n] "),
        default=cfg.tools.weather,
    )
    updates["tools"]["weather"] = weather

    corner = ask(f"5. Where should the orb sit? ({', '.join(CORNERS)}) [{cfg.ui.orb_corner}] ").strip().lower()
    if corner in CORNERS:
        updates["ui"]["orb_corner"] = corner
    elif corner:
        say(f"   Unknown corner {corner!r}; keeping {cfg.ui.orb_corner}.")

    if pick_voice is not None and _yes(
        ask(f"6. Listen to the voices and pick one? (now: {cfg.tts.voice_en}) [y/N] "), False
    ):
        voice = pick_voice(cfg)
        if voice:
            updates["tts"] = {"voice_en": voice}

    return {section: values for section, values in updates.items() if values}


def main(cfg: Config) -> Config:
    """Run setup in the terminal, save the answers, and return the updated settings."""
    from orion.config import load_config
    from orion.settings import save_user_settings
    from orion.voices import pick_voice

    try:
        updates = run_wizard(cfg, pick_voice=pick_voice)
    except KeyboardInterrupt:
        # You chose to skip it: don't ask again.
        print("\nSetup skipped; ORION uses its defaults. Run python -m orion --setup any time.")
        mark_done()
        return cfg
    except EOFError:
        # No one there to answer (started from a script): ask again next time.
        print("\nSetup postponed until ORION is started in a terminal.")
        return cfg
    if updates:
        save_user_settings(updates)
    mark_done()
    cfg = load_config()
    print(f"\nAll set. I'm {cfg.assistant.name}. Saved in data/settings.toml (only on this PC).\n")
    return cfg
