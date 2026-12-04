"""`python -m orion --enroll`: teach ORION your voice (about 30 seconds).

You read five short sentences aloud. ORION checks they sound like one person, then saves your
voiceprint to data/voiceprint.npy (on this PC only). `python -m orion --forget-voice` deletes it.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from itertools import combinations

import numpy as np

from orion.audio.levels import rms_level

SENTENCES = [
    "Orion, what's the weather like in the city today?",
    "Please turn the volume down a little and open my notes.",
    "Remind me to call home at seven in the evening.",
    "The quick brown fox jumps over the lazy dog.",
    "I'd like a short summary of what's on my screen.",
]
SECONDS = 5.0
MIN_CONSISTENCY = 0.45  # your own recordings should resemble each other at least this much


def consistency(embeddings: list[np.ndarray]) -> float:
    """Average similarity between the recordings (1.0 = identical)."""
    pairs = [float(a @ b) for a, b in combinations(embeddings, 2)]
    return float(np.mean(pairs)) if pairs else 0.0


def record_clip(recorder, seconds: float = SECONDS, say: Callable[[str], None] = print) -> np.ndarray:
    recorder.start()
    for left in range(int(seconds), 0, -1):
        say(f"\r   recording ... {left} ")
        time.sleep(1)
    say("\r   done.            \n")
    return recorder.stop()


def main(cfg) -> int:
    from orion.audio.stt import Recorder
    from orion.audio.voiceid import VoiceId, make_voiceprint, save_voiceprint

    print("Teaching ORION your voice (about 30 seconds).")
    print("Sit where you normally talk to ORION and speak naturally.\n")
    print("Loading the voice model ...")
    vid = VoiceId(threshold=cfg.voice.threshold)
    recorder = Recorder()
    out = lambda s: print(s, end="", flush=True)  # noqa: E731
    embeddings = []
    for i, sentence in enumerate(SENTENCES, 1):
        while True:
            try:
                input(f'\n{i}/{len(SENTENCES)}. Press Enter, then read aloud:\n   "{sentence}"')
            except EOFError:
                print("\nNo one to answer; enrolment cancelled.")
                return 1
            audio = record_clip(recorder, say=out)
            if rms_level(audio) < 0.02:
                print("   That was very quiet. Let's try that one again, a bit louder.")
                continue
            embeddings.append(vid.embed(audio))
            break
    score = consistency(embeddings)
    if score < MIN_CONSISTENCY:
        print(
            f"\nYour recordings didn't sound consistent ({score:.2f}); maybe noise or another voice got in. "
            "Nothing was saved. Please try again somewhere quieter: python -m orion --enroll"
        )
        return 1
    save_voiceprint(make_voiceprint(embeddings))
    print(f"\nDone. ORION knows your voice now (consistency {score:.2f}). Saved in data/voiceprint.npy.")
    print("Other voices can still chat with ORION, but only yours can make it act or go online.")
    return 0


def forget() -> int:
    from orion.audio.voiceid import forget_voiceprint

    if forget_voiceprint():
        print("Your voiceprint was deleted. Until you enrol again, every voice is treated as yours.")
    else:
        print("There is no saved voiceprint.")
    return 0
