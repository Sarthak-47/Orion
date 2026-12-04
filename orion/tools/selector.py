"""Per-request tool selection by meaning: offer the brain only the tools a question needs.

Fewer tool descriptions leave more of the small model's memory for the conversation, and offering
no tools for small talk stops it calling tools nobody asked for. A tool counts as relevant if the
question (or the one before it, for follow-ups like "and tomorrow?") is close in meaning to one of
the tool's example questions, or the keyword router already flagged it.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

# Groups of tools that belong together: offering one offers the group.
GROUPS: dict[str, list[str]] = {
    "pc": ["pc_status"],
    "apps": ["running_apps", "open_app", "close_app", "switch_to_app"],
    "media": ["play_pause", "next_track", "previous_track"],
    "reminders": ["set_reminder", "set_timer", "list_reminders", "cancel_reminder"],
    "maths": ["calculate"],
    "weather": ["weather"],
    "files": ["read_file", "list_folder"],
    "screen": ["read_screen"],
    "volume": ["volume_status", "volume_up", "volume_down", "set_volume", "mute", "unmute"],
}

EXAMPLES: dict[str, list[str]] = {
    "pc": [
        "how is my battery",
        "how much charge is left",
        "is my laptop plugged in",
        "how much RAM is being used",
        "how much disk space do I have",
        "is my CPU busy",
        "why is my PC slow",
    ],
    "apps": [
        "which apps are open",
        "what programs are running",
        "what do I have open",
        "open spotify for me",
        "close chrome",
        "switch to my code editor",
        "launch the calculator",
    ],
    "media": [
        "pause the music",
        "play the next song",
        "skip this track",
        "go back to the previous song",
        "resume the video",
    ],
    "reminders": [
        "remind me to call mom at 6 pm",
        "set a timer for 10 minutes",
        "what reminders do I have",
        "cancel my reminder",
        "wake me up in 20 minutes",
        "remind me in an hour to drink water",
    ],
    "maths": [
        "what is 18 percent of 2450",
        "calculate 345 times 12",
        "what is the square root of 784",
        "split 2400 between 3 people",
        "how much is 15% tip on 860",
        "convert 5 kilometres to miles",
    ],
    "weather": [
        "what's the weather today",
        "will it rain tomorrow",
        "how hot is it in Delhi",
        "do I need an umbrella",
        "weather forecast for Chennai",
    ],
    "files": [
        "read my notes file",
        "what's in my downloads folder",
        "open the report in documents and summarise it",
        "list the files on my desktop",
        "what does my todo list say",
    ],
    "screen": [
        "what's on my screen",
        "explain this error",
        "what am I looking at",
        "read this page for me",
        "summarise this window",
    ],
    "volume": [
        "what's the volume",
        "turn the volume up",
        "set the volume to 30",
        "mute the sound",
        "it's too loud",
        "turn the music down a little",
        "make the music louder",
        "the video is too quiet",
    ],
}

THRESHOLD = 0.55
NEAR_TOP = 0.05  # also keep groups this close to the best one (but no further)


class ToolSelector:
    def __init__(self, embed: Callable[[list[str]], np.ndarray]) -> None:
        self._embed = embed
        texts, owners = [], []
        for group, examples in EXAMPLES.items():
            texts += examples
            owners += [group] * len(examples)
        self._vectors = embed(texts)
        self._owners = owners

    def scores(self, text: str) -> dict[str, float]:
        sims = self._vectors @ self._embed([text])[0]
        best: dict[str, float] = {}
        for group, s in zip(self._owners, sims, strict=True):
            best[group] = max(best.get(group, -1.0), float(s))
        return best

    def groups(self, *texts: str) -> set[str]:
        """Tool groups relevant to any of these texts (the question, and the one before it)."""
        chosen: set[str] = set()
        for text in texts:
            if text and text.strip():
                scores = self.scores(text)
                top = max(scores.values())
                chosen |= {g for g, s in scores.items() if s >= THRESHOLD and s >= top - NEAR_TOP}
        return chosen

    def tools(self, *texts: str) -> set[str]:
        return {name for g in self.groups(*texts) for name in GROUPS[g]}
