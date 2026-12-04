"""`python -m orion --voices`: listen to ORION's voices and pick one."""

from __future__ import annotations

from orion.config import Config

SAMPLE_EN = "Good evening, sir. I'm Orion. Your systems are ready, and the weather looks clear tonight."


def _choose(prompt: str, options: list[str]) -> str | None:
    answer = input(prompt).strip()
    if not answer:
        return None
    if answer.isdigit() and 1 <= int(answer) <= len(options):
        return options[int(answer) - 1]
    return answer if answer in options else None


def pick_voice(cfg: Config) -> str | None:
    """Play every English voice, then ask which one to use. None: keep the current one."""
    from orion.audio.tts import ENGLISH_VOICES, Speaker

    print("Loading voices ...")
    speaker = Speaker(cfg.tts)
    available = set(speaker.voices())
    try:
        english: list[str] = []
        print("\nVoices (Ctrl+C to skip the rest):")
        try:
            for group, names in ENGLISH_VOICES.items():
                print(f"\n  {group}")
                for name in names:
                    if name not in available:
                        continue
                    english.append(name)
                    mark = "  <- current" if name == cfg.tts.voice_en else ""
                    print(f"   {len(english):>2}. {name}{mark}")
                    speaker.cfg.voice_en = name
                    speaker.say(SAMPLE_EN)
                    speaker.wait()
        except KeyboardInterrupt:
            speaker.stop()
            print()
        return _choose("\nNumber (or name) of the voice to use, Enter to keep current: ", english)
    finally:
        speaker.close()


def audition(cfg: Config) -> None:
    from orion.settings import save_user_settings

    pick = pick_voice(cfg)
    if pick:
        save_user_settings({"tts": {"voice_en": pick}})
        print(f"  Voice set to {pick}. Saved in data/settings.toml (only on this PC). Restart ORION to use it.")
    else:
        print("No change.")
