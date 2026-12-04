"""Small Windows helpers for ORION's windows."""

from __future__ import annotations

import sys

WDA_NONE = 0x00
WDA_EXCLUDEFROMCAPTURE = 0x11  # Windows 10 2004+: the window is left out of screenshots and screen shares


def hide_from_capture(widget, hide: bool = True) -> bool:
    """Leave this window out of screenshots, screen recordings and screen shares. True if Windows agreed."""
    if sys.platform != "win32":
        return False
    import ctypes

    hwnd = int(widget.winId())  # creates the native window if needed
    return bool(ctypes.windll.user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE if hide else WDA_NONE))


class SingleInstance:
    """Only one ORION at a time (two would fight over the microphone, hotkeys and the brain)."""

    NAME = "Local\\ORION-voice-assistant-single-instance"

    def __init__(self, name: str = NAME) -> None:
        self.name = name
        self._handle = None
        self.already_running = False
        if sys.platform != "win32":
            return
        import ctypes

        kernel32 = ctypes.windll.kernel32
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        self._handle = kernel32.CreateMutexW(None, False, name)
        self.already_running = kernel32.GetLastError() == 183  # ERROR_ALREADY_EXISTS

    def release(self) -> None:
        if self._handle:
            import ctypes

            ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(self._handle))
            self._handle = None
