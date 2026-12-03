"""Global shortcuts like "ctrl+alt+x", matched from raw key events.

Keys are tracked by key code, not by the character they produce: with Ctrl+Alt
held, many keyboard layouts report letters as other characters (Q as "æ"),
and the release event then doesn't match the press.

Only the *left* Alt counts as "alt", so holding Right Alt (the talk key, which
some layouts send as Ctrl+AltGr) can never trigger a shortcut.
"""

from __future__ import annotations

from dataclasses import dataclass

# pynput key names for each modifier we accept.
_MODIFIERS = {
    "ctrl": {"ctrl", "ctrl_l", "ctrl_r"},
    "alt": {"alt", "alt_l"},
    "shift": {"shift", "shift_l", "shift_r"},
}


@dataclass(frozen=True)
class Hotkey:
    modifiers: frozenset[str]
    vk: int
    text: str

    @property
    def label(self) -> str:
        return "+".join(p.capitalize() for p in self.text.split("+"))


def parse_hotkey(text: str) -> Hotkey:
    """'ctrl+alt+x' -> Hotkey. The last part must be a single letter or digit."""
    parts = [p.strip().lower() for p in text.split("+") if p.strip()]
    if len(parts) < 2:
        raise ValueError(f"Hotkey {text!r} needs at least one modifier, like 'ctrl+alt+x'")
    *mods, key = parts
    unknown = set(mods) - set(_MODIFIERS)
    if unknown:
        raise ValueError(f"Unknown modifier(s) {sorted(unknown)} in hotkey {text!r}")
    if len(key) != 1 or not key.isalnum() or not key.isascii():
        raise ValueError(f"Hotkey {text!r} must end with one letter or digit")
    return Hotkey(frozenset(mods), ord(key.upper()), "+".join(parts))


def key_id(key) -> str | int:
    """A stable id for a pynput key: its name for special keys, its key code for others."""
    name = getattr(key, "name", None)
    if name:
        return name
    vk = getattr(key, "vk", None)
    return vk if vk is not None else repr(key)


class KeyState:
    """Which keys are held right now."""

    def __init__(self) -> None:
        self._held: set[str | int] = set()

    def press(self, key) -> None:
        self._held.add(key_id(key))

    def release(self, key) -> None:
        self._held.discard(key_id(key))

    def modifier_held(self, modifier: str) -> bool:
        return bool(self._held & _MODIFIERS[modifier])

    def matches(self, hotkey: Hotkey, key) -> bool:
        """True if `key` (just pressed) completes `hotkey` with exactly its modifiers held."""
        if getattr(key, "vk", None) != hotkey.vk:
            return False
        return all(self.modifier_held(m) == (m in hotkey.modifiers) for m in _MODIFIERS)
