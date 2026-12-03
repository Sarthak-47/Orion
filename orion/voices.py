"""`python -m orion --voices`: listen to ORION's voices and pick one."""

from __future__ import annotations

import re

from orion.config import Config
from orion.paths import CONFIG

SAMPLE_EN = "Good evening, sir. I'm Orion. Your systems are ready, and the weather looks clear tonight."
SAMPLE_HI = "नमस्ते सर, मैं ओरायन हूँ। आज मौसम बहुत अच्छा है।"


def set_voice_in_toml(text: str, key: str, voice: str) -> str:
    """Return the TOML text with `key = "..."` in the [tts] section set to `voice`."""
    pattern = re.compile(rf'^({re.escape(key)}\s*=\s*)"[^"]*"', re.MULTILINE)
    if pattern.search(text):
        return pattern.sub(rf'\g<1>"{voice}"', text, count=1)
    if "[tts]" in text:
        return text.replace("[tts]", f'[tts]\n{key} = "{voice}"', 1)
    return text.rstrip() + f'\n\n[tts]\n{key} = "{voice}"\n'


def _choose(prompt: str, options: list[str]) -> str | None:
    answer = input(prompt).strip()
    if not answer:
        return None
    if answer.isdigit() and 1 <= int(answer) <= len(options):
        return options[int(answer) - 1]
    return answer if answer in options else None


def audition(cfg: Config) -> None:
    from orion.audio.tts import ENGLISH_VOICES, HINDI_VOICES, Speaker

    print("Loading voices ...")
    speaker = Speaker(cfg.tts)
    available = set(speaker.voices())
    try:
        english: list[str] = []
        print("\nEnglish voices (Ctrl+C to skip the rest):")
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
        pick_en = _choose("\nNumber (or name) of the English voice to use, Enter to keep current: ", english)

        hindi = [n for n in HINDI_VOICES if n in available]
        print("\nHindi voices:")
        try:
            for i, name in enumerate(hindi, 1):
                mark = "  <- current" if name == cfg.tts.voice_hi else ""
                print(f"   {i}. {name}{mark}")
                speaker.cfg.voice_hi = name
                speaker.say(SAMPLE_HI)
                speaker.wait()
        except KeyboardInterrupt:
            speaker.stop()
            print()
        pick_hi = _choose("\nNumber of the Hindi voice to use, Enter to keep current: ", hindi)
    finally:
        speaker.close()

    path = CONFIG / "orion.toml"
    text = path.read_text(encoding="utf-8")
    for key, pick in (("voice_en", pick_en), ("voice_hi", pick_hi)):
        if pick:
            text = set_voice_in_toml(text, key, pick)
            print(f"  {key} = {pick}")
    path.write_text(text, encoding="utf-8")
    print("Saved to config/orion.toml. Restart ORION to use it.")
