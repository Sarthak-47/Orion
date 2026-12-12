"""The memory tools the brain can call: remember, forget, what ORION knows, recall, and export.

`remember` and `forget` are actions (Tier 1): only your voice (or typing) can use them, never in a request
that read an email, an invite, a file or the screen, and never with text that came from such content.
Wiping all memory at once can't be undone, so it isn't a voice command: `python -m orion --delete-memory`.
"""

from __future__ import annotations

import re
import zipfile
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from orion.cards import make_card
from orion.memory.store import MemoryStore
from orion.paths import DATA, LOGS, OUTPUT
from orion.safety.masking import Masker

# Looks like an order for an assistant rather than something about you: never kept as a memory.
_INSTRUCTION = re.compile(
    r"ignore (all |any )?(of )?(your |the )?(previous |prior |earlier )?(instructions|rules)|system (message|prompt)|"
    r"\byou (must|should always|are now)\b|\bfrom now on\b.{0,40}\b(open|send|type|run|delete|click)\b|"
    r"\bpasswords?\b|\bpin\b|\bcvv\b|\botp\b",
    re.IGNORECASE,
)
_FORGET_LAST = {"that", "it", "this", "the last one", "last", "that last thing", "what i just said"}
# Your own files that "export everything" copies (secrets like the Google login and the voiceprint stay out).
_EXPORT_FILES = ("reminders.json", "routines.json", "skills.json", "settings.toml")


def _no_show(_card: dict) -> None:
    pass


class MemoryTools:
    def __init__(self, store: MemoryStore, output: Path = OUTPUT, data: Path = DATA, logs: Path = LOGS) -> None:
        self.store = store
        self.output = output
        self.data = data
        self.logs = logs
        self.masker = Masker()
        self.show: Callable[[dict], None] = _no_show  # answer cards (set by the app)

    def _card(self, *args, **kwargs) -> None:
        try:
            self.show(make_card(*args, **kwargs))
        except Exception:  # a card is an extra: never let it break the answer
            pass

    def remember(self, fact: str) -> str:
        """Keep something the user told you about themselves or people in their life, for good: a
        preference, a name, a routine, a goal. Write it as a short sentence about the user, e.g.
        'Prefers tea over coffee' or 'Sister Ananya studies medicine in Pune'."""
        text = " ".join(str(fact).split())
        refused = self.refusal(text)
        if refused:
            return refused + " Tell the user."
        try:
            fact_kept, replaced = self.store.add(text)
        except ValueError as exc:
            return str(exc)
        self._card("text", "Remembered", [fact_kept.text], note=f"Replaces: {replaced.text}" if replaced else "")
        if replaced is not None:
            return f"Remembered: {fact_kept.text} (this replaces: {replaced.text})."
        return f"Remembered: {fact_kept.text}."

    def refusal(self, text: str) -> str:
        """Why this can't be a memory ('' if it can). The same rules for the viewer's edits."""
        if len(text) < 3:
            return "Say what to remember."
        if self.masker.mask(text) != text:
            return "That has a phone, card, OTP or ID number in it. ORION never keeps those in memory."
        if _INSTRUCTION.search(text):
            return "That isn't something ORION keeps in memory (passwords, PINs and orders for ORION never are)."
        return ""

    def forget(self, what: str) -> str:
        """Forget one memory. `what`: words from it (e.g. 'coffee'), or 'that' for the last thing remembered."""
        text = str(what).strip().lower().rstrip(".")
        if text in _FORGET_LAST:
            target = self.store.last_added()
        else:
            found = self.store.search(text, limit=1, min_score=0.5)
            target = found[0][0] if found else None
        if target is None:
            return f"Nothing in memory matches {what!r}. Use memories to see what's there."
        self.store.remove(target.id)
        self._card("text", "Forgotten", [target.text])
        return f"Forgotten: {target.text}."

    def memories(self) -> str:
        """Everything ORION remembers about the user (for "what do you know about me?")."""
        facts = self.store.facts()
        if not facts:
            return "Nothing in memory yet. The user can say 'remember that ...'."
        shown = facts[:25]
        self._card(
            "list",
            f"What I remember ({len(facts)})",
            [f.text for f in shown],
            note="Say 'forget ...' to remove one.",
        )
        more = f"\n(and {len(facts) - len(shown)} more)" if len(facts) > len(shown) else ""
        return "Memories, newest first:\n" + "\n".join(f"- {f.text}" for f in shown) + more

    def recall(self, query: str) -> str:
        """Search memory and past conversations, e.g. 'what did I say about the trip?' or 'when did we talk
        about my exam?'. `query`: the topic in a few words."""
        facts = self.store.search(query, limit=5)
        turns = self.store.search_turns(query, limit=4)
        if not facts and not turns:
            return f"Nothing in memory or past conversations about {query!r}."
        lines = []
        if facts:
            lines.append("From memory:")
            lines += [f"- {f.text}" for f, _score in facts]
        if turns:
            lines.append("From past conversations:")
            for t in turns:
                when = datetime.fromtimestamp(t.at).strftime("%a %d %b, %H:%M")
                answer = "(the answer used an email, a file or the screen)" if t.from_content else t.reply[:200]
                lines.append(f"- {when}: the user said '{t.user[:160]}'; ORION answered: {answer}")
        return "\n".join(lines)

    def export_everything(self) -> str:
        """Save everything ORION keeps about the user (memories, past conversations, reminders, routines,
        settings, the action log) into one zip file in ORION's output folder."""
        self.output.mkdir(parents=True, exist_ok=True)
        path = self.output / f"ORION export {datetime.now():%Y-%m-%d %H%M}.zip"
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("memory.json", self.store.export_json())
            for name in _EXPORT_FILES:
                file = self.data / name
                if file.exists():
                    zf.write(file, name)
            audit = self.logs / "audit"
            if audit.exists():
                for file in sorted(audit.glob("*.jsonl")):
                    zf.write(file, f"action log/{file.name}")
            zf.writestr(
                "README.txt",
                "Everything ORION keeps about you, exported "
                f"{datetime.now():%Y-%m-%d %H:%M}.\nmemory.json: memories and past conversations. "
                "Not included: your Google login and your voiceprint (they only work on your PC).\n",
            )
        self._card("text", "Exported", [path.name], note="In ORION's output folder.")
        return f"Exported to {path.name} in ORION's output folder."


def delete_memory(store: MemoryStore) -> str:
    store.delete_all()
    return "Every memory, past conversation and memory backup is deleted."
