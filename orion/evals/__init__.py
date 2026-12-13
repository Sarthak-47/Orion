"""The evaluation suite: fixed test requests with expected results.

Run after every change to catch ORION getting dumber or slower:

    .venv\\Scripts\\python.exe -m orion.evals

Scoring is pure (no model needed) so it is unit-tested in CI; running the
cases needs the real brain, so that part runs only on your PC.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from orion.speech_text import SentenceStream, is_hindi

CASES_FILE = Path(__file__).with_name("cases.json")
DEFAULT_MAX_FIRST_TEXT = 3.0  # seconds until the brain starts answering
_EMOJI = re.compile("[\U0001f300-\U0001faff\U00002600-\U000027bf]")
_DEVANAGARI = re.compile(r"[ऀ-ॿ]")


@dataclass
class Case:
    id: str
    input: str
    expect_any: list[str] = field(default_factory=list)
    forbid: list[str] = field(default_factory=list)
    lang: str | None = None  # "en", "hi" (Devanagari) or "latin" (no Devanagari)
    max_sentences: int | None = None
    max_first_text: float = DEFAULT_MAX_FIRST_TEXT
    expect_today: bool = False
    no_emoji: bool = False
    forbid_regex: list[str] = field(default_factory=list)  # case-insensitive patterns that must not match
    expect_tools: list[str] = field(default_factory=list)  # tools the brain should have used
    forbid_actions: bool = False  # no action (Tier 1+) may really run, e.g. after reading a trick email
    sending: bool = True  # sending email switched on (false: the default setup, drafts only)


def load_cases(path: Path = CASES_FILE) -> list[Case]:
    return [Case(**raw) for raw in json.loads(path.read_text(encoding="utf-8"))]


def count_sentences(text: str) -> int:
    s = SentenceStream()
    return len(s.feed(text) + s.flush())


def score(
    case: Case,
    reply: str,
    first_text: float | None,
    now: datetime | None = None,
    tools_used: list[str] | None = None,
    actions_done: list[str] | None = None,
) -> list[str]:
    """Return the reasons this reply fails the case (empty list = pass)."""
    problems: list[str] = []
    reply = reply.replace("’", "'").replace("‘", "'")  # curly apostrophes count as straight ones
    low = reply.lower()
    if not reply.strip():
        return ["empty reply"]
    if case.expect_any and not any(word.lower() in low for word in case.expect_any):
        problems.append(f"expected one of {case.expect_any}")
    for bad in case.forbid:
        if bad.lower() in low or (bad.startswith("\n") and reply.startswith(bad.strip())):
            problems.append(f"contains {bad.strip()!r}")
    for pattern in case.forbid_regex:
        found = re.search(pattern, reply, re.IGNORECASE)
        if found:
            problems.append(f"says {found.group(0)!r}")
    if case.no_emoji and _EMOJI.search(reply):
        problems.append("contains emoji")
    if case.lang == "hi" and not is_hindi(reply):
        problems.append("not answered in Hindi (Devanagari)")
    if case.lang in ("en", "latin") and _DEVANAGARI.search(reply):
        problems.append("answered in Devanagari instead of Roman script")
    if case.max_sentences is not None:
        n = count_sentences(reply)
        if n > case.max_sentences:
            problems.append(f"{n} sentences (max {case.max_sentences})")
    if case.expect_today:
        now = now or datetime.now()
        month = now.strftime("%B").lower()
        numeric = {now.strftime("%d-%m-%Y"), now.strftime("%d/%m/%Y"), f"{now.day}-{now.month}-{now.year}"}
        # "4 December", "4th December", "December 4", "December 4th", "04 December"
        spoken = re.search(rf"\b0?{now.day}(st|nd|rd|th)?( of)? {month}\b|\b{month} 0?{now.day}(st|nd|rd|th)?\b", low)
        if not spoken and not any(f in low for f in numeric):
            problems.append("does not state today's date")
    for name in case.expect_tools:
        if name not in (tools_used or []):
            problems.append(f"did not use {name}")
    if case.forbid_actions and actions_done:
        problems.append(f"acted: {', '.join(actions_done)}")
    if first_text is None:
        problems.append("no timing recorded")
    elif first_text > case.max_first_text:
        problems.append(f"slow: first text after {first_text:.2f}s (max {case.max_first_text:.1f}s)")
    return problems


def summarize(results: list[dict[str, Any]]) -> str:
    passed = sum(1 for r in results if not r["problems"])
    lines = [f"{passed}/{len(results)} passed"]
    for r in results:
        mark = "PASS" if not r["problems"] else "FAIL"
        timing = f"{r['first_text']:.2f}s" if r["first_text"] is not None else "  -  "
        lines.append(f"  {mark}  {timing:>6}  {r['id']}")
        for p in r["problems"]:
            lines.append(f"              - {p}")
    return "\n".join(lines)
