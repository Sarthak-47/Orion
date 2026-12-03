"""Global shortcuts like "ctrl+alt+k", registered with Windows.

ORION uses Windows' own hotkey system (RegisterHotKey) rather than just
listening to the keyboard, because:
- Windows delivers the key only to ORION, so nothing is typed into the app
  you're in. (On AltGr layouts such as English (India), Ctrl+Alt+letter would
  otherwise insert a character, e.g. Ctrl+Alt+Q types "æ".)
- Windows refuses a shortcut that another program already owns, so ORION can
  warn you instead of fighting over it.
"""

from __future__ import annotations

import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x4000
_MOD_FLAGS = {"ctrl": MOD_CONTROL, "alt": MOD_ALT, "shift": MOD_SHIFT}
_WM_HOTKEY, _WM_QUIT = 0x0312, 0x0012


@dataclass(frozen=True)
class Hotkey:
    modifiers: frozenset[str]
    vk: int
    text: str

    @property
    def label(self) -> str:
        return "+".join(p.upper() if len(p) <= 3 and p[0] == "f" else p.capitalize() for p in self.text.split("+"))

    @property
    def flags(self) -> int:
        """RegisterHotKey modifier flags (no auto-repeat while held)."""
        out = MOD_NOREPEAT
        for m in self.modifiers:
            out |= _MOD_FLAGS[m]
        return out


def _key_code(key: str) -> int | None:
    if len(key) == 1 and key.isascii() and key.isalnum():
        return ord(key.upper())
    if key.startswith("f") and key[1:].isdigit() and 1 <= int(key[1:]) <= 12:
        return 0x6F + int(key[1:])  # VK_F1 = 0x70
    return None


def parse_hotkey(text: str) -> Hotkey:
    """'ctrl+alt+k' or 'ctrl+alt+f12' -> Hotkey. Needs at least one modifier."""
    parts = [p.strip().lower() for p in text.split("+") if p.strip()]
    if len(parts) < 2:
        raise ValueError(f"Hotkey {text!r} needs at least one modifier, like 'ctrl+alt+k'")
    *mods, key = parts
    unknown = set(mods) - set(_MOD_FLAGS)
    if unknown:
        raise ValueError(f"Unknown modifier(s) {sorted(unknown)} in hotkey {text!r}")
    vk = _key_code(key)
    if vk is None:
        raise ValueError(f"Hotkey {text!r} must end with a letter, a digit or F1-F12")
    return Hotkey(frozenset(mods), vk, "+".join(parts))


class GlobalHotkeys:
    """Registers shortcuts with Windows and runs callbacks when they are pressed.

    Registration and the message loop live on one background thread (Windows
    sends hotkey messages to the thread that registered them).
    """

    def __init__(self, bindings: dict[Hotkey, Callable[[], None]]) -> None:
        self._bindings = list(bindings.items())
        self._thread: threading.Thread | None = None
        self._thread_id = 0
        self._ready = threading.Event()
        self.failed: list[Hotkey] = []

    def start(self) -> list[Hotkey]:
        """Register everything. Returns the shortcuts another program already owns."""
        if sys.platform != "win32":
            self.failed = [hk for hk, _ in self._bindings]
            return self.failed
        self._thread = threading.Thread(target=self._run, daemon=True, name="hotkeys")
        self._thread.start()
        self._ready.wait(timeout=5)
        return self.failed

    def stop(self) -> None:
        if self._thread_id:
            import ctypes

            ctypes.windll.user32.PostThreadMessageW(self._thread_id, _WM_QUIT, 0, 0)
            self._thread_id = 0

    def _run(self) -> None:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        self._thread_id = kernel32.GetCurrentThreadId()
        registered: dict[int, Callable[[], None]] = {}
        for i, (hotkey, callback) in enumerate(self._bindings, start=1):
            if user32.RegisterHotKey(None, i, hotkey.flags, hotkey.vk):
                registered[i] = callback
            else:
                self.failed.append(hotkey)
        self._ready.set()
        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == _WM_HOTKEY and msg.wParam in registered:
                    try:
                        registered[msg.wParam]()
                    except Exception as exc:  # a failing action must not kill the shortcuts
                        print(f"\n  [hotkey] error: {exc}")
        finally:
            for i in registered:
                user32.UnregisterHotKey(None, i)
