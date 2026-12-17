"""The confirmation card (Phase 6): how a Tier 2 action (sending an email) can happen at all.

An outward tool never acts by itself. It only *prepares* a Proposal: exactly what would happen (the
recipient, the subject, the whole text). The gatekeeper puts that on a confirmation card and the
request ends. The action runs only when you click the card's button in ORION's own window
(and type your PIN, if you set one). Nothing else can approve it:

- the brain has no tool that confirms anything, and no words ("yes, send it") count: voice can come
  from a TV, a video or another person;
- a card is single-use, expires after a few minutes, and can't be changed: a different email is a new card;
- the kill switch, the rate limit and the PIN are checked again at the moment of the click.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from orion.paths import DATA

if TYPE_CHECKING:
    from orion.safety.gatekeeper import ActionRequest, Gatekeeper
    from orion.safety.tools import Tool

CARD_LIFETIME = 300.0  # seconds a card stays valid
MAX_OPEN = 3  # cards waiting at once (the oldest goes)
PIN_TRIES = 3  # wrong PINs before the card is cancelled
PIN_FILE = DATA / "confirm_pin.json"

# Set only while a card you clicked is running its action. The lowest layer (Gmail's send) checks it, so
# even a bug elsewhere can't send an email without your click.
_clicked = threading.local()


def inside_clicked_card() -> bool:
    return getattr(_clicked, "card", None) is not None


class CardShown(Exception):  # noqa: N818 (an event, not an error)
    """A confirmation card is on screen: this request ends with a fixed sentence, not the brain's words
    (so it can never say "sent" about something that is only waiting for your click)."""


CARD_REPLY = "It's on screen for you to check, sir. Nothing happens until you click the button on the card."


@dataclass(frozen=True)
class Proposal:
    """Exactly what an outward action will do, prepared before anyone confirms it."""

    title: str  # "Send this email?"
    fields: tuple[tuple[str, str], ...]  # (("To", "Priya <priya@x.com>"), ("Subject", "..."))
    body: str  # shown in full, as plain text
    execute: Callable[[], str]  # runs it; returns what happened
    action: str = "Send"  # the button
    warnings: tuple[str, ...] = ()

    def summary(self) -> str:
        parts = "; ".join(f"{k}: {v}" for k, v in self.fields)
        return f"{self.title} {parts}".strip()


@dataclass
class Pending:
    id: str
    tool: Tool
    request: ActionRequest
    proposal: Proposal
    opened: float
    wrong_pins: int = 0

    def card(self, needs_pin: bool, now: float) -> dict[str, Any]:
        """What the UI shows: plain strings only."""
        p = self.proposal
        return {
            "id": self.id,
            "title": p.title,
            "fields": [[k, v] for k, v in p.fields],
            "body": p.body,
            "warnings": list(p.warnings),
            "action": p.action,
            "needs_pin": needs_pin,
            "expires_in": max(0, int(CARD_LIFETIME - (now - self.opened))),
        }


@dataclass
class Outcome:
    ok: bool
    text: str
    tool: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


class Pin:
    """An optional PIN asked on every confirmation card (stored as a salted scrypt hash, never the PIN)."""

    def __init__(self, path: Path = PIN_FILE) -> None:
        self.path = path

    @property
    def is_set(self) -> bool:
        return self.path.exists()

    @staticmethod
    def _hash(pin: str, salt: bytes) -> bytes:
        return hashlib.scrypt(pin.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)

    def set(self, pin: str) -> str:
        pin = pin.strip()
        if not (pin.isdigit() and 4 <= len(pin) <= 8):
            return "The PIN must be 4 to 8 digits."
        salt = os.urandom(16)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"salt": salt.hex(), "hash": self._hash(pin, salt).hex()}), encoding="utf-8")
        return "PIN set. Every confirmation card now asks for it."

    def clear(self) -> str:
        if not self.is_set:
            return "No PIN was set."
        self.path.unlink()
        return "PIN removed. Confirmation cards need only your click."

    def check(self, pin: str) -> bool:
        if not self.is_set:
            return True
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            expected = bytes.fromhex(saved["hash"])
            got = self._hash(str(pin).strip(), bytes.fromhex(saved["salt"]))
        except (OSError, ValueError, KeyError):
            return False  # a broken PIN file fails closed
        return hmac.compare_digest(expected, got)


class Confirmations:
    """Cards waiting for your click. Approve/cancel come only from ORION's own window."""

    def __init__(
        self,
        gatekeeper: Gatekeeper,
        show: Callable[[dict], None] = lambda _card: None,
        close: Callable[[str], None] = lambda _id: None,
        pin: Pin | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.gatekeeper = gatekeeper
        self.show = show
        self.close = close
        self.pin = pin or Pin()
        self._clock = clock
        self._open: dict[str, Pending] = {}
        self._lock = threading.Lock()

    def open(self, request: ActionRequest, tool: Tool, proposal: Proposal, reason: str = "") -> Pending:
        tainted = sorted(request.untrusted_args & tool.sensitive_args)
        if tainted:  # rule 17: a value from an email or web page in a sensitive field
            note = f"The {', '.join(tainted)} came from an email, a file or the screen, not from you."
            proposal = replace(proposal, warnings=(note, *proposal.warnings))
        now = self._clock()
        pending = Pending(secrets.token_hex(6), tool, request, proposal, now)
        dropped = []
        with self._lock:
            self._expire(now)
            self._open[pending.id] = pending
            while len(self._open) > MAX_OPEN:
                oldest = min(self._open.values(), key=lambda p: p.opened)
                dropped.append(self._open.pop(oldest.id).id)
        for old in dropped:
            self.close(old)
        self.gatekeeper.audit.record("confirm_card", tool=tool.name, card=pending.id, why=reason or request.reason)
        self.show(pending.card(self.pin.is_set, now))
        return pending

    def _expire(self, now: float) -> None:
        for key in [k for k, p in self._open.items() if now - p.opened > CARD_LIFETIME]:
            self._open.pop(key)

    def waiting(self) -> list[Pending]:
        with self._lock:
            self._expire(self._clock())
            return list(self._open.values())

    def card(self, card_id: str, note: str = "") -> dict | None:
        """A waiting card again (e.g. after a wrong PIN), with a note shown on it."""
        with self._lock:
            pending = self._open.get(card_id)
            if pending is None:
                return None
            card = pending.card(self.pin.is_set, self._clock())
        card["note"] = note
        return card

    def cancel(self, card_id: str, why: str = "cancelled") -> bool:
        with self._lock:
            pending = self._open.pop(card_id, None)
        if pending is not None:
            self.gatekeeper.audit.record("confirm", tool=pending.tool.name, card=card_id, confirmed=False, why=why)
            self.close(card_id)
        return pending is not None

    def cancel_all(self, why: str = "cancelled") -> int:
        return sum(self.cancel(card_id, why) for card_id in [p.id for p in self.waiting()])

    def approve(self, card_id: str, pin: str = "") -> Outcome:
        """Your click on the card. Runs the prepared action, once, if everything still allows it."""
        gate = self.gatekeeper
        with self._lock:
            self._expire(self._clock())
            pending = self._open.get(card_id)
            if pending is None:
                return Outcome(False, "That card has expired or was already used. Nothing was sent.")
            if not self.pin.check(pin):
                pending.wrong_pins += 1
                if pending.wrong_pins < PIN_TRIES:
                    left = PIN_TRIES - pending.wrong_pins
                    return Outcome(False, f"Wrong PIN. {left} tr{'y' if left == 1 else 'ies'} left.", pending.tool.name)
                self._open.pop(card_id)
                wrong = True
            else:
                self._open.pop(card_id)  # single use, whatever happens next
                wrong = False
        tool = pending.tool
        if wrong:
            gate.audit.record("confirm", tool=tool.name, card=card_id, confirmed=False, why="wrong PIN")
            self.close(card_id)
            return Outcome(False, "Wrong PIN three times: the card is cancelled and nothing was sent.", tool.name)
        self.close(card_id)
        if gate.halted:
            gate.audit.record("confirm", tool=tool.name, card=card_id, confirmed=False, why="kill switch")
            return Outcome(False, "ORION is stopped (kill switch), so nothing was sent.", tool.name)
        if tool.rate_limit and not gate.limiter.allow(tool.name, *tool.rate_limit):
            gate.audit.record("confirm", tool=tool.name, card=card_id, confirmed=False, why="rate limit")
            limit, _window = tool.rate_limit
            return Outcome(False, f"That's over the limit of {limit} an hour, so nothing was sent.", tool.name)
        gate.audit.record("confirm", tool=tool.name, card=card_id, confirmed=True)
        if tool.rate_limit:
            gate.limiter.record(tool.name)
        _clicked.card = card_id
        try:
            text = pending.proposal.execute()
        except Exception as exc:
            gate.audit.record("error", tool=tool.name, error=f"{type(exc).__name__}: {exc}")
            return Outcome(False, f"It couldn't be sent: {exc}", tool.name)
        finally:
            _clicked.card = None
        gate.audit.record("done", tool=tool.name, card=card_id)
        return Outcome(True, text, tool.name)
