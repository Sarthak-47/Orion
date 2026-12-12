"""ORION's memory, kept on this PC in one SQLite file (data/memory/memory.db).

Layers:
- Facts and preferences: short sentences the user asked ORION to keep ("Prefers tea over coffee").
  Only the user's own words become memories: `remember` is an action (Tier 1), so the gatekeeper refuses
  it for other voices, in a request that read an email or invite, and for text that came from a file,
  the screen or a web page. Nothing an email says can plant a memory.
- Recent conversations: what was asked and answered, searchable for 90 days. An answer that used an
  email, a file or the screen is kept as "the answer used outside content", without its text.

Numbers that are masked elsewhere (phone, card, OTP, Aadhaar, PAN) are never stored.
A copy of the file is made once a day (the last 7 are kept) in data/memory/backups.
"""

from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np

from orion.paths import DATA

MEMORY_DIR = DATA / "memory"
FACT_MAX_CHARS = 200
MAX_FACTS = 500
KEEP_DAYS = 90
KEEP_BACKUPS = 7
SAME_FACT = 0.86  # this similar to an existing memory: it replaces it (the newer one wins)
RELEVANT = 0.42  # similarity for a memory to count as relevant to a question
DIARY_MAX_CHARS = 600
SAID_IT = 0.6  # a past conversation with this share of a forgotten memory's words goes with it

Embed = Callable[[list[str]], np.ndarray]

_PREFERENCE = re.compile(
    r"\b(prefers?|likes?|loves?|enjoys?|hates?|dislikes?|doesn't like|does not like|favou?rite|always|never|"
    r"wants? to be called|call (him|her|them|me)|address(ed)? as|allergic|vegetarian|vegan)\b",
    re.IGNORECASE,
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS facts (
    id INTEGER PRIMARY KEY,
    text TEXT NOT NULL,
    kind TEXT NOT NULL,
    created REAL NOT NULL,
    updated REAL NOT NULL,
    last_used REAL,
    vector BLOB
);
CREATE TABLE IF NOT EXISTS turns (
    id INTEGER PRIMARY KEY,
    at REAL NOT NULL,
    user TEXT NOT NULL,
    reply TEXT NOT NULL,
    from_content INTEGER NOT NULL DEFAULT 0,
    vector BLOB
);
CREATE INDEX IF NOT EXISTS turns_at ON turns(at);
CREATE TABLE IF NOT EXISTS diary (
    day TEXT PRIMARY KEY,
    summary TEXT NOT NULL,
    requests INTEGER NOT NULL,
    made REAL NOT NULL
);
"""


@dataclass(frozen=True)
class Fact:
    id: int
    text: str
    kind: str  # "preference" or "fact"
    created: float
    updated: float


@dataclass(frozen=True)
class Turn:
    id: int
    at: float
    user: str
    reply: str
    from_content: bool


def kind_of(text: str) -> str:
    return "preference" if _PREFERENCE.search(text) else "fact"


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"\w+", text.lower()) if len(w) > 2}


def _overlap(query: str, text: str) -> float:
    """Word overlap, for when the meaning model hasn't loaded yet."""
    q = _words(query)
    return len(q & _words(text)) / len(q) if q else 0.0


class MemoryStore:
    def __init__(
        self,
        folder: Path = MEMORY_DIR,
        embed: Embed | None = None,
        clock: Callable[[], float] = time.time,
        keep_days: int = KEEP_DAYS,
        keep_backups: int = KEEP_BACKUPS,
    ) -> None:
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.path = self.folder / "memory.db"
        self.embed = embed  # set later by the app once the meaning model has loaded
        self._clock = clock
        self.keep_days = keep_days
        self.keep_backups = keep_backups
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.path, check_same_thread=False)
        self._db.execute("PRAGMA secure_delete = ON")  # deleted text is overwritten, not just unlinked
        self._db.executescript(_SCHEMA)
        self._db.commit()

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # -- vectors -----------------------------------------------------------------------------

    def _vector(self, text: str) -> bytes | None:
        if self.embed is None:
            return None
        try:
            return np.asarray(self.embed([text])[0], dtype=np.float32).tobytes()
        except Exception:  # the meaning model is an extra: memory works without it
            return None

    def _scores(self, query: str, rows: list[tuple[int, str, bytes | None]], table: str = "") -> dict[int, float]:
        """Similarity of each row's text to the query: meaning if the model is there, else shared words.
        Rows saved before the model loaded get their vector now (in `table`)."""
        q = self._vector(query)
        scores = {}
        for row_id, text, blob in rows:
            if q is not None and blob is None:
                blob = self._vector(text)
                if blob is not None and table:
                    self._db.execute(f"UPDATE {table} SET vector=? WHERE id=?", (blob, row_id))  # noqa: S608
            score = _overlap(query, text)
            if q is not None and blob is not None:
                score = max(score, float(np.dot(np.frombuffer(q, np.float32), np.frombuffer(blob, np.float32))))
            scores[row_id] = score
        return scores

    # -- facts -------------------------------------------------------------------------------

    def facts(self) -> list[Fact]:
        with self._lock:
            rows = self._db.execute("SELECT id, text, kind, created, updated FROM facts ORDER BY updated DESC, id DESC")
            return [Fact(*row) for row in rows]

    def add(self, text: str) -> tuple[Fact, Fact | None]:
        """Keep a memory. Returns (the memory, the older one it replaced or None)."""
        text = " ".join(text.split())[:FACT_MAX_CHARS]
        kind = kind_of(text)
        now = self._clock()
        with self._lock:
            existing = self.facts()
            if len(existing) >= MAX_FACTS:
                raise ValueError(f"Memory is full ({MAX_FACTS} things). Ask the user to forget some first.")
            replaced = None
            if existing:
                rows = [(f.id, f.text, self._blob(f.id)) for f in existing]
                scores = self._scores(text, rows, "facts")
                best = max(existing, key=lambda f: scores[f.id])
                same_text = best.text.lower() == text.lower()
                if same_text or (self.embed is not None and scores[best.id] >= SAME_FACT and best.kind == kind):
                    replaced = None if same_text else best
                    self._db.execute(
                        "UPDATE facts SET text=?, kind=?, updated=?, vector=? WHERE id=?",
                        (text, kind, now, self._vector(text), best.id),
                    )
                    self._db.commit()
                    return Fact(best.id, text, kind, best.created, now), replaced
            cur = self._db.execute(
                "INSERT INTO facts(text, kind, created, updated, vector) VALUES (?, ?, ?, ?, ?)",
                (text, kind, now, now, self._vector(text)),
            )
            self._db.commit()
            return Fact(cur.lastrowid, text, kind, now, now), None

    def update(self, fact_id: int, text: str) -> Fact | None:
        """Change a memory's words (from the memory viewer). None if there is no such memory."""
        text = " ".join(text.split())[:FACT_MAX_CHARS]
        now = self._clock()
        with self._lock:
            found = next((f for f in self.facts() if f.id == fact_id), None)
            if found is None or not text:
                return None
            kind = kind_of(text)
            self._db.execute(
                "UPDATE facts SET text=?, kind=?, updated=?, vector=? WHERE id=?",
                (text, kind, now, self._vector(text), fact_id),
            )
            self._db.commit()
            return Fact(fact_id, text, kind, found.created, now)

    # -- the diary: one short summary per day -------------------------------------------------------

    def diary(self, limit: int = 60) -> list[tuple[str, str, int]]:
        """(day as YYYY-MM-DD, summary, number of requests), newest first."""
        with self._lock:
            rows = self._db.execute("SELECT day, summary, requests FROM diary ORDER BY day DESC LIMIT ?", (limit,))
            return [(r[0], r[1], r[2]) for r in rows]

    def write_diary(self, day: str, summary: str, requests: int) -> None:
        with self._lock:
            self._db.execute(
                "INSERT OR REPLACE INTO diary(day, summary, requests, made) VALUES (?, ?, ?, ?)",
                (day, " ".join(summary.split())[:DIARY_MAX_CHARS], requests, self._clock()),
            )
            self._db.commit()

    def turns_between(self, start: float, end: float) -> list[Turn]:
        with self._lock:
            rows = self._db.execute(
                "SELECT id, at, user, reply, from_content FROM turns WHERE at >= ? AND at < ? ORDER BY at",
                (start, end),
            )
            return [Turn(r[0], r[1], r[2], r[3], bool(r[4])) for r in rows]

    def _blob(self, fact_id: int) -> bytes | None:
        row = self._db.execute("SELECT vector FROM facts WHERE id=?", (fact_id,)).fetchone()
        return row[0] if row else None

    def search(self, query: str, limit: int = 5, min_score: float = RELEVANT) -> list[tuple[Fact, float]]:
        with self._lock:
            facts = self.facts()
            if not facts or not query.strip():
                return []
            scores = self._scores(query, [(f.id, f.text, self._blob(f.id)) for f in facts], "facts")
            self._db.commit()
        ranked = sorted(((f, scores[f.id]) for f in facts), key=lambda p: p[1], reverse=True)
        return [(f, s) for f, s in ranked[:limit] if s >= min_score]

    def remove(self, fact_id: int) -> Fact | None:
        """Forget a memory for real: also the past conversations that said it, and both in every backup."""
        with self._lock:
            found = next((f for f in self.facts() if f.id == fact_id), None)
            if found is None:
                return None
            _forget_in(self._db, found.text)
            for path in self.backup_folder.glob("memory-*.db"):
                copy = sqlite3.connect(path)
                try:
                    copy.execute("PRAGMA secure_delete = ON")
                    _forget_in(copy, found.text)
                finally:
                    copy.close()
            return found

    def last_added(self) -> Fact | None:
        facts = self.facts()
        return facts[0] if facts else None

    def mark_used(self, ids: list[int]) -> None:
        if ids:
            with self._lock:
                now = self._clock()
                self._db.executemany("UPDATE facts SET last_used=? WHERE id=?", [(now, i) for i in ids])
                self._db.commit()

    def for_question(self, question: str, preferences: int = 6, relevant: int = 4) -> list[Fact]:
        """What ORION should keep in mind for this question: the user's preferences, then the memories
        most related to it."""
        facts = self.facts()
        chosen = [f for f in facts if f.kind == "preference"][:preferences]
        for fact, _score in self.search(question, limit=relevant + len(chosen)):
            if fact not in chosen and len(chosen) < preferences + relevant:
                chosen.append(fact)
        self.mark_used([f.id for f in chosen])
        return chosen

    # -- conversations ---------------------------------------------------------------------------

    def log_turn(self, user: str, reply: str, from_content: bool = False) -> None:
        user, reply = user.strip(), reply.strip()
        if not user or not reply:
            return
        with self._lock:
            self._db.execute(
                "INSERT INTO turns(at, user, reply, from_content, vector) VALUES (?, ?, ?, ?, ?)",
                (self._clock(), user[:1000], reply[:2000], int(from_content), self._vector(user)),
            )
            self._db.commit()

    def counts(self) -> tuple[int, int]:
        """(memories, past requests), without loading them."""
        with self._lock:
            return self._db.execute("SELECT (SELECT count(*) FROM facts), (SELECT count(*) FROM turns)").fetchone()

    def turns(self, limit: int = 1000) -> list[Turn]:
        with self._lock:
            rows = self._db.execute(
                "SELECT id, at, user, reply, from_content FROM turns ORDER BY at DESC LIMIT ?", (limit,)
            )
            return [Turn(r[0], r[1], r[2], r[3], bool(r[4])) for r in rows]

    def search_turns(self, query: str, limit: int = 4, min_score: float = RELEVANT) -> list[Turn]:
        with self._lock:
            rows = list(
                self._db.execute(
                    "SELECT id, at, user, reply, from_content, vector FROM turns ORDER BY at DESC LIMIT 1000"
                )
            )
        if not rows or not query.strip():
            return []
        q = self._vector(query)
        ranked = []
        for row_id, at, user, reply, from_content, blob in rows:
            score = _overlap(query, f"{user} {reply}")
            if q is not None and blob is not None:
                score = max(score, float(np.dot(np.frombuffer(q, np.float32), np.frombuffer(blob, np.float32))))
            ranked.append((score, Turn(row_id, at, user, reply, bool(from_content))))
        ranked.sort(key=lambda p: (p[0], p[1].at), reverse=True)
        return [t for s, t in ranked[:limit] if s >= min_score]

    def prune(self) -> int:
        """Forget conversations older than keep_days."""
        cutoff = self._clock() - self.keep_days * 86400
        with self._lock:
            cur = self._db.execute("DELETE FROM turns WHERE at < ?", (cutoff,))
            self._db.commit()
            return cur.rowcount

    # -- backups, export, delete -------------------------------------------------------------------

    @property
    def backup_folder(self) -> Path:
        return self.folder / "backups"

    def backup(self, force: bool = False) -> Path | None:
        """Once a day: a copy of the memory file. Keeps the newest keep_backups copies."""
        self.backup_folder.mkdir(parents=True, exist_ok=True)
        today = datetime.fromtimestamp(self._clock()).strftime("%Y%m%d")
        target = self.backup_folder / f"memory-{today}.db"
        if target.exists() and not force:
            return None
        with self._lock:
            copy = sqlite3.connect(target)
            try:
                self._db.backup(copy)
            finally:
                copy.close()
        for old in sorted(self.backup_folder.glob("memory-*.db"))[: -self.keep_backups]:
            old.unlink()
        return target

    def export(self) -> dict:
        """Everything in memory, as plain data (for "export everything")."""
        return {
            "facts": [
                {"text": f.text, "kind": f.kind, "saved": _iso(f.created), "changed": _iso(f.updated)}
                for f in self.facts()
            ],
            "conversations": [
                {
                    "at": _iso(t.at),
                    "you": t.user,
                    "orion": "(this answer used an email, a file or the screen; not kept)"
                    if t.from_content
                    else t.reply,
                }
                for t in reversed(self.turns(limit=1_000_000))
            ],
        }

    def export_with_diary(self) -> dict:
        data = self.export()
        data["diary"] = [{"day": d, "summary": s, "requests": n} for d, s, n in self.diary(limit=10_000)]
        return data

    def export_json(self) -> str:
        return json.dumps(self.export_with_diary(), indent=2, ensure_ascii=False)

    def delete_all(self) -> None:
        """Forget everything: memories, conversations and every backup."""
        with self._lock:
            self._db.execute("DELETE FROM facts")
            self._db.execute("DELETE FROM turns")
            self._db.execute("DELETE FROM diary")
            self._db.commit()
            self._db.execute("VACUUM")
        if self.backup_folder.exists():
            for old in self.backup_folder.glob("memory-*.db"):
                old.unlink()


def _forget_in(db: sqlite3.Connection, text: str) -> None:
    db.execute("DELETE FROM facts WHERE lower(text) = lower(?)", (text,))
    try:  # a diary page that mentions it goes too (it is written again from what's left)
        for day, summary in list(db.execute("SELECT day, summary FROM diary")):
            if _overlap(text, summary) >= SAID_IT:
                db.execute("DELETE FROM diary WHERE day=?", (day,))
    except sqlite3.OperationalError:  # an old backup without a diary
        pass
    for turn_id, user, reply in list(db.execute("SELECT id, user, reply FROM turns")):
        if _overlap(text, f"{user} {reply}") >= SAID_IT:
            db.execute("DELETE FROM turns WHERE id=?", (turn_id,))
    db.commit()


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")
