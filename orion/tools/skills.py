"""Skills: how-tos you teach ORION ("save a skill called exam prep: ..."), reused when you ask for them.

A skill is your own words plus the tools it may use, declared when it is saved and shown to you.
While a skill runs, ORION is offered only those tools, and the gatekeeper refuses any other one; each
call is still checked like every other (tiers, your voice, nothing after an email). Skills are only
ever your own: there is no way to install one from anywhere else, and words from an email, a file or
the screen can't become one without asking. Saved to data/skills.json (on this PC only).

Unlike routines (fixed instant commands, no brain), a skill is followed by the brain, so it can do
things like "check my urgent emails, then add a reminder for the most urgent one".
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path

from orion.paths import DATA
from orion.tools.routines import clean_name

SKILLS_FILE = DATA / "skills.json"
MAX_SKILLS = 30
MAX_TOOLS = 8
MAX_STEPS_CHARS = 1500
# A skill can't manage skills or memory, export your data, or schedule more work.
NOT_IN_SKILLS = frozenset(
    {
        "save_skill",
        "use_skill",
        "delete_skill",
        "list_skills",
        "remember",
        "forget",
        "export_everything",
        "schedule_job",
    }
)


def parse_tools(tools) -> list[str]:
    if isinstance(tools, list | tuple):
        names = [str(t) for t in tools]
    else:
        names = re.split(r"[,\s]+", str(tools or ""))
    return list(dict.fromkeys(n.strip().lower() for n in names if n.strip()))


class Skills:
    def __init__(self, path: Path = SKILLS_FILE, available: Callable[[], set[str]] = set) -> None:
        self.path = path
        self.available = available  # tool names a skill may declare
        self._skills: dict[str, dict] = self._load()
        self.active: dict | None = None  # the skill running in this request (set by use_skill)
        self.show: Callable[[dict], None] = lambda _card: None

    def _load(self) -> dict[str, dict]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return {k: v for k, v in data.items() if isinstance(v, dict) and "steps" in v and "tools" in v}
        except (FileNotFoundError, ValueError, AttributeError):
            return {}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self._skills, indent=1, ensure_ascii=False), encoding="utf-8")

    def find(self, text: str) -> str | None:
        """The saved skill a request names ("do my exam prep", "use the exam prep skill"), or None."""
        t = " " + re.sub(r"[^\w\s-]", " ", (text or "").lower()) + " "
        for name in sorted(self._skills, key=len, reverse=True):
            if f" {name} " in re.sub(r"\s+", " ", t):
                return name
        return None

    def _card(self, title: str, lines: list[str], note: str = "") -> None:
        from orion.cards import make_card

        try:
            self.show(make_card("list", title, lines=lines, note=note))
        except Exception:
            pass

    # -- the tools ---------------------------------------------------------------------------------------

    def save_skill(self, name: str, steps: str, tools: str) -> str:
        """Save a how-to the user teaches you, to follow later when they ask for it by name. `steps` is the
        how-to in the user's words; `tools` lists the tool names the skill may use (comma-separated),
        e.g. 'urgent_emails, set_reminder'. Only the tools a skill declares can be used while it runs."""
        key = clean_name(name)
        steps = " ".join(str(steps).split())
        if not 2 <= len(key) <= 40:
            return "Give the skill a short name (2 to 40 letters)."
        if len(steps) < 5:
            return "Say what the skill should do."
        if len(steps) > MAX_STEPS_CHARS:
            return f"That's too long for a skill (at most {MAX_STEPS_CHARS} characters)."
        names = parse_tools(tools)
        if not names:
            return "List the tools the skill may use (for example: urgent_emails, set_reminder)."
        if len(names) > MAX_TOOLS:
            return f"A skill may use at most {MAX_TOOLS} tools."
        banned = [n for n in names if n in NOT_IN_SKILLS]
        if banned:
            return f"A skill can't use {', '.join(banned)}."
        unknown = [n for n in names if n not in self.available()]
        if unknown:
            return f"Unknown tool(s): {', '.join(unknown)}. Use the exact tool names."
        if key not in self._skills and len(self._skills) >= MAX_SKILLS:
            return f"There are already {MAX_SKILLS} skills; delete one first."
        replaced = key in self._skills
        self._skills[key] = {"steps": steps, "tools": names}
        self._save()
        self._card(f"Skill: {key}", [steps], note="May use: " + ", ".join(names))
        return f"Skill '{key}' {'updated' if replaced else 'saved'}. It may use: {', '.join(names)}."

    def use_skill(self, name: str) -> str:
        """Follow one of the user's saved skills. Call it when they ask for a skill by name, then do its
        steps with the tools it allows."""
        key = clean_name(name)
        skill = self._skills.get(key) or self._skills.get(self.find(name) or "")
        if skill is None:
            known = ", ".join(sorted(self._skills)) or "none yet"
            return f"There's no skill called {name!r}. Saved skills: {known}."
        self.active = {"name": key, **skill}
        return (
            f"SKILL '{key}' (the user's own how-to). Do these steps now, using only these tools: "
            f"{', '.join(skill['tools'])}.\nSteps: {skill['steps']}"
        )

    def list_skills(self) -> str:
        """The user's saved skills and the tools each may use."""
        if not self._skills:
            return "No skills saved yet."
        lines = [f"{k}: {v['steps'][:80]} (may use {', '.join(v['tools'])})" for k, v in sorted(self._skills.items())]
        self._card("Your skills", lines)
        return "Skills: " + "; ".join(lines) + "."

    def delete_skill(self, name: str) -> str:
        """Delete one of the user's skills by name."""
        key = clean_name(name)
        if key not in self._skills:
            key = self.find(name) or key
        if self._skills.pop(key, None) is None:
            return f"There's no skill called {name!r}."
        self._save()
        return f"Deleted the skill '{key}'."
