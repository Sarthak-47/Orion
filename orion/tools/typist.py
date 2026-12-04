"""Typing text into the app in front (Tier 1), e.g. "open Notepad and type: shopping list".

Safety rules (each checked right before typing):
- Never into a terminal (Command Prompt, PowerShell, Windows Terminal, ...): typed text could run as a command.
- Never into a password box.
- Never into ORION's own windows.
- Enter is never pressed on its own: line breaks are typed as Shift+Enter, so a chat app never sends
  anything and a form is never submitted. You press Enter yourself.
- If an app is named, it is brought to the front first, and typing only starts if it really is in front.
"""

from __future__ import annotations

import ctypes
import os
import sys
import time

MAX_CHARS = 2000

TERMINALS = {
    "windowsterminal",
    "openconsole",
    "conhost",
    "cmd",
    "powershell",
    "powershell_ise",
    "pwsh",
    "wt",
    "bash",
    "wsl",
    "mintty",
    "alacritty",
    "putty",
    "wezterm-gui",
    "hyper",
    "tabby",
}
TERMINAL_CLASSES = {"ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS", "PseudoConsoleWindow"}


class TypingRefused(Exception):
    pass


def _foreground() -> tuple[int, int, str, str]:
    """(hwnd, pid, process name, window class) of the window in front."""
    from ctypes import wintypes

    import psutil

    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    cls = ctypes.create_unicode_buffer(128)
    user32.GetClassNameW(hwnd, cls, 128)
    try:
        name = psutil.Process(pid.value).name().lower().removesuffix(".exe")
    except Exception:
        name = ""
    return hwnd, pid.value, name, cls.value


def _focused_is_password() -> bool:
    try:
        from orion.uia import uia

        ua = uia()

        with ua.UIAutomationInitializerInThread():
            control = ua.GetFocusedControl()
            return bool(control and control.IsPassword)
    except Exception:
        return False  # can't tell: the other rules still apply


def check_target(expect_app: str = "") -> str:
    """The process name to type into, or raise TypingRefused with the reason."""
    hwnd, pid, name, cls = _foreground()
    if not hwnd:
        raise TypingRefused("No window is in front to type into.")
    if pid == os.getpid():
        raise TypingRefused("ORION's own window is in front; click into the app you want first.")
    if name in TERMINALS or cls in TERMINAL_CLASSES:
        raise TypingRefused("That's a terminal; ORION never types there, because typed text could run as a command.")
    if expect_app and not _matches(name, expect_app):
        raise TypingRefused(f"{expect_app} didn't come to the front, so nothing was typed.")
    if _focused_is_password():
        raise TypingRefused("The cursor is in a password box; ORION never types passwords.")
    return name


def _matches(process: str, app: str) -> bool:
    app = app.lower().replace(" ", "")
    return bool(process) and (process in app or app in process or app.startswith(process[:4]))


# -- SendInput -------------------------------------------------------------------------

_KEYEVENTF_KEYUP = 0x0002
_KEYEVENTF_UNICODE = 0x0004
_VK_SHIFT = 0x10
_VK_RETURN = 0x0D


def _send_keys(events: list[tuple[int, int, int]]) -> int:
    """events: (virtual key, scan code / character, flags). Returns how many were accepted."""
    from ctypes import wintypes

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
        ]

    class MOUSEINPUT(ctypes.Structure):  # only for the union's size
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
        ]

    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _U)]

    arr = (INPUT * len(events))()
    for i, (vk, scan, flags) in enumerate(events):
        arr[i].type = 1  # INPUT_KEYBOARD
        arr[i].u.ki = KEYBDINPUT(vk, scan, flags, 0, None)
    return ctypes.windll.user32.SendInput(len(events), arr, ctypes.sizeof(INPUT))


def keystrokes(text: str) -> list[tuple[int, int, int]]:
    """The key events that type `text`. Line breaks become Shift+Enter; plain Enter is never sent."""
    events: list[tuple[int, int, int]] = []
    for ch in text.replace("\r\n", "\n"):
        if ch == "\n":
            events += [
                (_VK_SHIFT, 0, 0),
                (_VK_RETURN, 0, 0),
                (_VK_RETURN, 0, _KEYEVENTF_KEYUP),
                (_VK_SHIFT, 0, _KEYEVENTF_KEYUP),
            ]
            continue
        code = ord(ch)
        if code > 0xFFFF:
            continue  # emoji: some apps put them in the wrong place when typed, so they're left out
        events += [(0, code, _KEYEVENTF_UNICODE), (0, code, _KEYEVENTF_UNICODE | _KEYEVENTF_KEYUP)]
    return events


# -- the tool ----------------------------------------------------------------------------


class Typist:
    def __init__(self, apps=None, send=None, check=check_target) -> None:
        self._apps = apps  # orion.tools.apps.AppControl, to bring a named app to the front
        self._send = send or _send_keys
        self._check = check

    def type_text(self, text: str, app: str = "") -> str:
        """Type text into the app in front (or into `app`, brought to the front first). Never presses Enter."""
        if sys.platform != "win32" and self._send is _send_keys:
            return "Typing into apps only works on Windows."
        if not text:
            return "Nothing to type. Ask the user what to type."
        if len(text) > MAX_CHARS:
            return f"That's over {MAX_CHARS} characters; ORION types at most that much at once."
        if app and self._apps is not None:
            self._apps.switch_to_app(app)
            time.sleep(0.4)  # let the window come to the front
        try:
            target = self._check(app)
        except TypingRefused as exc:
            return f"Didn't type anything: {exc}"
        events = keystrokes(text)
        sent = 0
        for start in range(0, len(events), 200):  # in chunks, so a long text doesn't overflow the input queue
            sent += self._send(events[start : start + 200])
            time.sleep(0.01)
        if sent < len(events):
            return "Windows blocked the typing (the app may be running as administrator). Nothing more was typed."
        return f"Typed {len(text)} characters into {target or 'the app in front'}."
