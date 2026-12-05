"""Mask sensitive details before the brain sees them (PLAN.md safety rule 18).

Phone numbers, card numbers, OTPs, Aadhaar and PAN numbers become placeholders like "[phone-1]"
in everything the brain reads: your words, file contents, the screen. The real values stay in a
small in-memory vault for this session only, so a tool the brain calls with "[phone-1]" still gets
the real number (through the gatekeeper), but the number itself never enters the brain or history.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Callable
from typing import Any

_CARD = re.compile(r"(?<![\d-])(?:\d[ -]?){12,18}\d(?![\d-])")
_AADHAAR = re.compile(r"(?<!\d)(?<!\d[ -])[2-9]\d{3}[ -]\d{4}[ -]\d{4}(?!\d)(?![ -]\d)")
_AADHAAR_PLAIN = re.compile(r"(?i)(aadha+r|आधार)\D{0,25}?(?<!\d)([2-9]\d{11})(?!\d)")
_PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
# Indian mobile numbers, with spaces or dashes anywhere ("98765 43210", "9876-543210", "987 654 3210").
_PHONE = re.compile(r"(?<![\d+])(?:(?:\+|00)91[\s-]?|0)?[6-9](?:[\s-]?\d){9}(?![\d-])")
_OTP = re.compile(
    r"(?i)(otp|one[ -]time (?:password|code)|verification code|security code|login code|code is|pin is|"
    r"ओटीपी|सत्यापन कोड)"
    # Up to 60 characters later (an amount may come first: "OTP for Rs. 2,499 at ShopKart is 482913"),
    # a 4-8 digit number standing alone (not part of an amount like 2,499 or 12.50).
    r"[^\n]{0,60}?(?<![\d,.])(\d{4,8})(?!\d|[,.]\d)"
)
_PLACEHOLDER = re.compile(r"\[(?:card|phone|otp|aadhaar|pan)-\d+(?: ending \d{4})?\]")


def luhn_ok(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


class Masker:
    """Replaces sensitive details with placeholders and remembers them for this session only."""

    def __init__(self) -> None:
        self._vault: dict[str, str] = {}
        self._by_value: dict[tuple[str, str], str] = {}
        self._counts: dict[str, int] = {}
        self._lock = threading.Lock()

    def _token(self, kind: str, value: str, suffix: str = "") -> str:
        key = (kind, re.sub(r"[\s-]", "", value))
        with self._lock:
            if key in self._by_value:
                return self._by_value[key]
            self._counts[kind] = self._counts.get(kind, 0) + 1
            token = f"[{kind}-{self._counts[kind]}{suffix}]"
            self._vault[token] = value
            self._by_value[key] = token
            return token

    def mask(self, text: str) -> str:
        if not text:
            return text

        def card(m: re.Match) -> str:
            digits = re.sub(r"\D", "", m.group(0))
            if 13 <= len(digits) <= 19 and luhn_ok(digits):
                return self._token("card", m.group(0), f" ending {digits[-4:]}")
            return m.group(0)

        text = _CARD.sub(card, text)
        text = _AADHAAR.sub(lambda m: self._token("aadhaar", m.group(0)), text)
        text = _AADHAAR_PLAIN.sub(lambda m: m.group(0).replace(m.group(2), self._token("aadhaar", m.group(2))), text)
        text = _PAN.sub(lambda m: self._token("pan", m.group(0)), text)
        text = _PHONE.sub(lambda m: self._token("phone", m.group(0)), text)
        text = _OTP.sub(lambda m: m.group(0).replace(m.group(2), self._token("otp", m.group(2))), text)
        return text

    def unmask(self, text: str) -> str:
        """Put the real values back (only for tools, never for the brain)."""
        with self._lock:
            return _PLACEHOLDER.sub(lambda m: self._vault.get(m.group(0), m.group(0)), text)

    def unmask_args(self, args: dict[str, Any]) -> dict[str, Any]:
        return {k: self.unmask(v) if isinstance(v, str) else v for k, v in args.items()}

    def forget(self) -> None:
        with self._lock:
            self._vault.clear()
            self._by_value.clear()
            self._counts.clear()


def no_mask(text: str) -> str:
    return text


MaskFn = Callable[[str], str]
