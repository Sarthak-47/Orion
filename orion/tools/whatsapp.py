"""WhatsApp messages: ORION writes the message into WhatsApp Desktop; you press Send.

It opens WhatsApp's own "send" link (whatsapp://send?phone=...&text=...), which shows the chat with the text
filled in. Nothing is sent by ORION: pressing Send is yours, and the clicking tool never presses a Send button.
Phone numbers come only from data/contacts.toml, which you write yourself (git-ignored):

    [whatsapp]
    Mom = "+91 98xxxxxxxx"

For anyone not in that file, WhatsApp opens its own chat picker with the text ready.
"""

from __future__ import annotations

import os
import re
import tomllib
from collections.abc import Callable
from pathlib import Path
from urllib.parse import quote

from orion.paths import DATA

CONTACTS = DATA / "contacts.toml"
MAX_TEXT = 1000
_PHONE = re.compile(r"^\+?[\d\s()-]{8,20}$")
_SECRET = re.compile(r"\b(otp|one[- ]time|password|passcode|cvv|pin)\b", re.IGNORECASE)


def load_contacts(path: Path = CONTACTS) -> dict[str, str]:
    try:
        with path.open("rb") as fh:
            raw = tomllib.load(fh).get("whatsapp", {})
    except (FileNotFoundError, tomllib.TOMLDecodeError):
        return {}
    return {str(k).strip().lower(): str(v) for k, v in raw.items() if _PHONE.match(str(v).strip())}


def digits(number: str) -> str:
    """'+91 98765 43210' -> '919876543210' (country code first, as WhatsApp wants)."""
    only = re.sub(r"\D", "", number)
    return "91" + only if len(only) == 10 else only  # a 10-digit Indian mobile without the country code


def send_link(text: str, phone: str = "") -> str:
    link = f"whatsapp://send?text={quote(text)}"
    return link + f"&phone={phone}" if phone else link


class WhatsApp:
    def __init__(
        self,
        open_link: Callable[[str], None] | None = None,
        contacts: Callable[[], dict[str, str]] = load_contacts,
    ) -> None:
        # Windows: the app registered for whatsapp:// links (WhatsApp Desktop). None elsewhere (CI on Linux).
        self.open_link = open_link or getattr(os, "startfile", None)
        self.contacts = contacts

    def write_whatsapp(self, to: str, text: str) -> str:
        """Write a WhatsApp message for the user: opens WhatsApp Desktop with the chat and the text filled in.
        ORION does NOT send it: the user checks it and presses Send. `to`: the name the user said (from their
        contacts file) or a phone number; empty to let them pick the chat."""
        text = " ".join(str(text).split())
        if not text:
            return "Say what the message should say."
        if len(text) > MAX_TEXT:
            return "That's too long for one message. Ask the user to shorten it."
        if _SECRET.search(text):
            return "ORION doesn't write passwords, PINs or one-time codes into messages. Tell the user so."
        who = " ".join(str(to).split()).strip()
        phone, shown = "", "the chat you pick"
        if who:
            if _PHONE.match(who):
                phone, shown = digits(who), who
            else:
                known = self.contacts()
                number = known.get(who.lower()) or known.get(re.sub(r"^(my|to)\s+", "", who.lower()))
                if number:
                    phone, shown = digits(number), who
        try:
            if self.open_link is None:
                raise OSError("no way to open links here")
            self.open_link(send_link(text, phone))
        except OSError:
            return "WhatsApp Desktop isn't installed (or can't open), so I couldn't write it. Tell the user."
        if who and not phone:
            return (
                f"{who} isn't in the user's contacts file (data/contacts.toml), so WhatsApp opened its chat picker "
                "with the message ready. Tell the user to pick the chat and press Send. Nothing was sent."
            )
        return f"The message to {shown} is written in WhatsApp, NOT sent. Tell the user to check it and press Send."
