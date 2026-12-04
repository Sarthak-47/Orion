"""The fast path: common commands run instantly, without asking the brain (<100 ms instead of seconds).

A sentence is compared by meaning with example phrasings of each command, so "volume up",
"turn it up a bit" and "make it louder" all hit the same command. Only a confident match runs;
anything unsure goes to the brain as usual. Commands still go through the gatekeeper.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

# Below this similarity, or too close to a second command, the brain handles it instead.
THRESHOLD = 0.80
MARGIN = 0.04


@dataclass
class Command:
    name: str  # also the tool it runs
    examples: list[str]
    reply: str
    args: Callable[[str], dict] = lambda _text: {}
    # A sentence must contain one of these words to count: guards against meaning-alike
    # sentences about something else ("turn up the heat on this essay").
    must_mention: re.Pattern[str] | None = None


VOLUME_WORDS = re.compile(r"turn it (up|down)|volume|sound|loud|quiet|speaker|audio", re.I)
MUTE_WORDS = re.compile(r"mute|unmute|sound|silent|silence|volume|audio|speaker", re.I)


def _percent(text: str) -> dict:
    m = re.search(r"(\d{1,3})", text)
    return {"percent": max(0, min(100, int(m.group(1))))} if m else {}


COMMANDS = [
    Command(
        "volume_up",
        [
            "volume up",
            "turn the volume up",
            "turn it up a bit",
            "louder please",
            "make it louder",
            "increase the volume",
            "raise the volume",
            "a bit louder",
        ],
        "Volume up, sir.",
        must_mention=VOLUME_WORDS,
    ),
    Command(
        "volume_down",
        [
            "volume down",
            "turn the volume down",
            "turn it down a bit",
            "make it quieter",
            "decrease the volume",
            "lower the volume",
            "a bit quieter",
            "too loud, turn it down",
        ],
        "Volume down, sir.",
        must_mention=VOLUME_WORDS,
    ),
    Command(
        "set_volume",
        [
            "set the volume to 40",
            "volume 30 percent",
            "make the volume 50",
            "put the volume at 70",
            "volume to 20",
        ],
        "Volume set, sir.",
        args=_percent,
        must_mention=VOLUME_WORDS,
    ),
    Command(
        "mute",
        ["mute", "mute the sound", "mute the volume", "silence the speakers", "turn the sound off", "go silent"],
        "Muted, sir.",
        must_mention=MUTE_WORDS,
    ),
    Command(
        "unmute",
        ["unmute", "unmute the sound", "turn the sound back on", "sound on", "unmute the speakers"],
        "Sound is back on, sir.",
        must_mention=MUTE_WORDS,
    ),
]


@dataclass
class Match:
    command: Command
    score: float
    args: dict = field(default_factory=dict)


class FastPath:
    def __init__(self, embed: Callable[[list[str]], np.ndarray], commands: list[Command] | None = None) -> None:
        self._embed = embed
        self.commands = commands or COMMANDS
        texts, owners = [], []
        for i, cmd in enumerate(self.commands):
            texts += cmd.examples
            owners += [i] * len(cmd.examples)
        self._examples = embed(texts)
        self._owners = np.array(owners)

    def match(self, text: str) -> Match | None:
        text = text.strip()
        if not text or len(text) > 80 or ("?" in text and not re.search(r"volume", text, re.I)):
            return None  # long sentences and questions are for the brain
        scores = self._examples @ self._embed([text])[0]
        best = np.full(len(self.commands), -1.0)
        np.maximum.at(best, self._owners, scores)
        order = best.argsort()[::-1]
        first, second = order[0], order[1] if len(order) > 1 else order[0]
        cmd = self.commands[first]
        if best[first] < THRESHOLD or best[first] - best[second] < MARGIN:
            return None
        if cmd.must_mention is not None and not cmd.must_mention.search(text):
            return None
        args = cmd.args(text)
        if cmd.name == "set_volume" and "percent" not in args:
            return None  # "set the volume" with no number: let the brain ask
        return Match(cmd, float(best[first]), args)
