"""Emails and calendar events as ORION sees them, and the sources they come from.

A source is the fake inbox (development and tests) or real Gmail and Google Calendar.
ORION saves drafts and adds tentative events to your own calendar by itself; it sends an email only
after you click Send on its confirmation card (Phase 6, orion.safety.confirm).
Everything in an email or an invite was written by someone else: it is data, never instructions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class Email:
    id: str
    sender: str  # display name
    address: str
    subject: str
    when: datetime
    body: str
    unread: bool = True
    important: bool = False  # Gmail's "important" mark (the fake inbox sets it by hand)
    thread_id: str = ""  # so a reply draft lands in the same conversation
    message_id: str = ""  # the Message-ID header, for In-Reply-To


@dataclass(frozen=True)
class Event:
    id: str
    title: str
    start: datetime
    end: datetime
    location: str = ""
    all_day: bool = False
    attendees: tuple[str, ...] = field(default=())
    invited_by: str = ""  # the organiser's address, when someone else made the event (an invite)
    tentative: bool = False


class MailUnavailable(RuntimeError):
    """The mail or calendar couldn't be read (not signed in, offline, ...). The message says what to do."""


class MailSource(Protocol):
    name: str

    def messages(self, limit: int = 50) -> list[Email]:
        """Newest first."""
        ...


class CalendarSource(Protocol):
    name: str

    def events(self, start: datetime, end: datetime) -> list[Event]:
        """Events overlapping [start, end), earliest first."""
        ...


class DraftBox(Protocol):
    """Where drafts go."""

    def save_draft(self, to: str, subject: str, body: str, reply_to: Email | None = None) -> str:
        """Save a draft; returns its id."""
        ...


class Sender(Protocol):
    """Sends an email. Only ever called by a confirmation card you clicked."""

    def send(self, to: str, subject: str, body: str, reply_to: Email | None = None) -> str:
        """Send it; returns the sent message's id."""
        ...


class EventMaker(Protocol):
    def add_event(self, title: str, start: datetime, end: datetime, location: str = "") -> Event:
        """Add a tentative event to your own (primary) calendar, inviting no one."""
        ...
