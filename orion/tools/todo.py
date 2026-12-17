"""Your to-do list and notes (Tier 1, private), and Pomodoro focus sessions.

- The list and notes are kept in data/todo.json, on this PC only (never committed). Only your own voice
  can read them out or change them, and words from an email or a page can't become a to-do without your OK.
- "Show my list" shows it as a card without the AI.
- A Pomodoro is a row of ordinary timers (25 minutes of work, 5 of rest, a longer break after four), so
  "cancel the Pomodoro" or the reminders list work on it like any timer.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

from orion.paths import DATA

TODO_FILE = DATA / "todo.json"
MAX_ITEMS = 200
MAX_TEXT = 200
POMODORO = "Pomodoro"


@dataclass
class Item:
    id: int
    text: str
    added: float
    done: float = 0.0


@dataclass
class Store:
    todos: list[Item] = field(default_factory=list)
    notes: list[Item] = field(default_factory=list)
    next_id: int = 1


def _clean(text: str) -> str:
    return " ".join(str(text).split())[:MAX_TEXT]


class TodoList:
    def __init__(self, path: Path = TODO_FILE, clock: Callable[[], float] = time.time, reminders=None) -> None:
        self.path = path
        self.clock = clock
        self.reminders = reminders
        self.show_card: Callable[[dict], None] = lambda _card: None
        self._lock = threading.Lock()
        self.store = self._load()

    # -- storage -------------------------------------------------------------

    def _load(self) -> Store:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            return Store(
                [Item(**i) for i in raw.get("todos", [])],
                [Item(**i) for i in raw.get("notes", [])],
                int(raw.get("next_id", 1)),
            )
        except (FileNotFoundError, ValueError, TypeError):
            return Store()

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "todos": [asdict(i) for i in self.store.todos],
            "notes": [asdict(i) for i in self.store.notes],
            "next_id": self.store.next_id,
        }
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def _new(self, text: str) -> Item:
        item = Item(self.store.next_id, text, self.clock())
        self.store.next_id += 1
        return item

    def _find(self, items: list[Item], which: str) -> list[Item]:
        which = str(which).strip().lower().lstrip("#")
        if which.isdigit():
            return [i for i in items if i.id == int(which)]
        return [i for i in items if which and which in i.text.lower()]

    # -- to-dos ----------------------------------------------------------------

    def add_todo(self, item: str) -> str:
        """Add something to the user's to-do list ('buy milk', 'finish the DBMS assignment')."""
        text = _clean(item)
        if not text:
            return "What should go on the list?"
        with self._lock:
            open_items = [i for i in self.store.todos if not i.done]
            if any(i.text.lower() == text.lower() for i in open_items):
                return f"'{text}' is already on the list."
            if len(open_items) >= MAX_ITEMS:
                return "The list is full. Tick some things off first."
            self.store.todos.append(self._new(text))
            self._save()
        return f"Added to your list: {text}."

    def _open(self) -> list[Item]:
        return [i for i in self.store.todos if not i.done]

    def list_todos(self) -> str:
        """Read out the user's to-do list (what is still open) and show it as a card."""
        with self._lock:
            items = self._open()
            done_today = [i for i in self.store.todos if i.done and self.clock() - i.done < 86400]
        self.show_card(self.card())
        if not items:
            return "Your list is empty." + (f" You ticked off {len(done_today)} today." if done_today else "")
        return "On your list: " + "; ".join(f"{n}. {i.text}" for n, i in enumerate(items, 1)) + "."

    def card(self) -> dict:
        with self._lock:
            items = self._open()
            done = [i for i in self.store.todos if i.done and self.clock() - i.done < 86400]
        lines = [f"{n}. {i.text}" for n, i in enumerate(items, 1)] or ["Nothing to do."]
        lines += [f"Done: {i.text}" for i in done[-5:]]
        return {"kind": "text", "title": "Your list", "lines": lines}

    def _pick(self, which: str) -> list[Item]:
        """By its place in the list as read out ('2'), or words from it."""
        items = self._open()
        which = str(which).strip().lower()
        if which.isdigit() and 1 <= int(which) <= len(items):
            return [items[int(which) - 1]]
        return [i for i in items if which and which in i.text.lower()]

    def complete_todo(self, which: str) -> str:
        """Tick something off the list: its number as read out, or words from it ('milk')."""
        with self._lock:
            found = self._pick(which)
            if len(found) > 1:
                return "More than one matches: " + "; ".join(i.text for i in found) + ". Ask which."
            if not found:
                return f"Nothing on the list matches {which!r}."
            found[0].done = self.clock()
            self._save()
        return f"Ticked off: {found[0].text}."

    def remove_todo(self, which: str) -> str:
        """Take something off the list without ticking it (its number, words from it, or 'done' to clear the
        ticked-off ones)."""
        with self._lock:
            if str(which).strip().lower() in ("done", "completed", "ticked"):
                before = len(self.store.todos)
                self.store.todos = self._open()
                self._save()
                return f"Cleared {before - len(self.store.todos)} finished items."
            found = self._pick(which)
            if len(found) != 1:
                return f"Nothing on the list matches {which!r}." if not found else "More than one matches. Ask which."
            self.store.todos.remove(found[0])
            self._save()
        return f"Removed from the list: {found[0].text}."

    # -- notes -----------------------------------------------------------------

    def add_note(self, text: str) -> str:
        """Save a quick note in the user's own words ('the wifi password for the hostel is on the router')."""
        text = " ".join(str(text).split())[:1000]
        if not text:
            return "What should the note say?"
        with self._lock:
            if len(self.store.notes) >= MAX_ITEMS:
                return "There are too many notes. Delete some first."
            self.store.notes.append(self._new(text))
            self._save()
        return "Noted."

    def find_notes(self, query: str = "") -> str:
        """Read the user's notes: the latest ones, or those with words from `query`."""
        with self._lock:
            notes = self.store.notes
            if query.strip():
                words = query.lower().split()
                notes = [n for n in notes if any(w in n.text.lower() for w in words)]
        if not notes:
            return "No notes match." if query.strip() else "You have no notes."
        latest = notes[-8:]
        return "Your notes: " + " | ".join(
            f"{time.strftime('%d %b', time.localtime(n.added))}: {n.text}" for n in latest
        )

    def delete_note(self, which: str) -> str:
        """Delete one note: words from it."""
        with self._lock:
            found = [n for n in self.store.notes if str(which).strip().lower() in n.text.lower()] if which else []
            if len(found) != 1:
                return "No note matches that." if not found else "More than one note matches. Ask which."
            self.store.notes.remove(found[0])
            self._save()
        return "Deleted that note."

    # -- Pomodoro --------------------------------------------------------------

    def start_pomodoro(self, rounds: int = 4, work_minutes: float = 25, break_minutes: float = 5) -> str:
        """Start a Pomodoro focus session: rounds of work (25 minutes) and short breaks (5), with a timer
        at the end of each."""
        if self.reminders is None:
            return "Timers aren't available."
        rounds, work, rest = int(rounds), float(work_minutes), float(break_minutes)
        if not (1 <= rounds <= 8 and 5 <= work <= 90 and 1 <= rest <= 30):
            return "A Pomodoro is 1 to 8 rounds of 5 to 90 minutes, with breaks of 1 to 30 minutes."
        self.reminders.cancel_reminder(POMODORO.lower())
        at = 0.0
        for n in range(1, rounds + 1):
            at += work
            if n < rounds:
                self.reminders.set_timer(at, f"{POMODORO}: round {n} done, take a {rest:g}-minute break")
                at += rest
                self.reminders.set_timer(at, f"{POMODORO}: break over, round {n + 1} starts")
            else:
                self.reminders.set_timer(at, f"{POMODORO}: all {rounds} rounds done, well done")
        return (
            f"Pomodoro started: {rounds} rounds of {work:g} minutes with {rest:g}-minute breaks, "
            f"{at:g} minutes in all. Say 'stop the Pomodoro' to end it."
        )

    def stop_pomodoro(self) -> str:
        """Stop a running Pomodoro (cancels its timers)."""
        if self.reminders is None:
            return "Timers aren't available."
        said = self.reminders.cancel_reminder(POMODORO.lower())
        return "Pomodoro stopped." if said.startswith("Cancelled") else "No Pomodoro is running."
