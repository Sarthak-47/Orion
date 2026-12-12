"""Good timing: when ORION may speak up on its own, and when it must wait.

It waits while a full-screen app is in front (a game, a film), while another app is using the
microphone (Meet, Zoom, Discord, a voice note), during your quiet hours, in Quiet mode, and while
you are talking to it. Everything here only reads Windows' state; nothing is changed.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Callable
from datetime import date, datetime, timedelta
from datetime import time as clock_time

DAY_STARTS_AT = 4  # the day turns over at 4 am: a late night still counts as the day before

# Windows records which apps use the microphone; an app is using it right now when its
# LastUsedTimeStop is 0. Reading this needs no permission and changes nothing.
_MIC_KEY = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"


def day_of(now: datetime) -> date:
    """The day a moment belongs to, with the day starting at 4 am."""
    return (now - timedelta(hours=DAY_STARTS_AT)).date()


def parse_quiet_hours(text: str) -> tuple[clock_time, clock_time] | None:
    """'23:00-07:00' -> (23:00, 07:00). '' or 'off' -> None (no quiet hours)."""
    m = re.fullmatch(r"\s*(\d{1,2}):?(\d{2})?\s*-\s*(\d{1,2}):?(\d{2})?\s*", text or "")
    if not m:
        return None
    h1, m1, h2, m2 = int(m.group(1)), int(m.group(2) or 0), int(m.group(3)), int(m.group(4) or 0)
    if max(h1, h2) > 23 or max(m1, m2) > 59 or (h1, m1) == (h2, m2):
        return None
    return clock_time(h1, m1), clock_time(h2, m2)


def in_quiet_hours(now: datetime, hours: tuple[clock_time, clock_time] | None) -> bool:
    if hours is None:
        return False
    start, end = hours
    t = now.time()
    return start <= t < end if start < end else t >= start or t < end  # it may wrap past midnight


def _own_programs() -> tuple[str, ...]:
    """ORION's own Python, as Windows writes it in the mic list (backslashes become '#')."""
    paths = {sys.executable, getattr(sys, "_base_executable", sys.executable)}
    return tuple(p.lower().replace("\\", "#") for p in paths if p)


def mic_in_use_by_others() -> str:
    """The name of another app using the microphone right now, or ''."""
    if sys.platform != "win32":
        return ""
    import winreg

    own = _own_programs()
    found = ""

    def visit(key, name: str) -> None:
        nonlocal found
        try:
            stop, _ = winreg.QueryValueEx(key, "LastUsedTimeStop")
            start, _ = winreg.QueryValueEx(key, "LastUsedTimeStart")
            if stop == 0 and start > 0 and name.lower() not in own:
                found = found or name
        except OSError:
            pass

    try:
        root = winreg.OpenKey(winreg.HKEY_CURRENT_USER, _MIC_KEY)
    except OSError:
        return ""
    with root:
        for i in range(500):
            try:
                child = winreg.EnumKey(root, i)
            except OSError:
                break
            try:
                with winreg.OpenKey(root, child) as key:
                    if child == "NonPackaged":  # desktop apps, one key per program path
                        for j in range(500):
                            try:
                                program = winreg.EnumKey(key, j)
                            except OSError:
                                break
                            with winreg.OpenKey(key, program) as sub:
                                visit(sub, program)
                    else:
                        visit(key, child)
            except OSError:
                continue
    return _app_name(found) if found else ""


def _app_name(key_name: str) -> str:
    """'C:#Program Files#Google#Chrome#Application#chrome.exe' -> 'chrome'; 'Microsoft.Teams_8w..' -> 'Teams'."""
    if "#" in key_name:
        return key_name.rsplit("#", 1)[-1].removesuffix(".exe").removesuffix(".EXE")
    return key_name.split("_", 1)[0].rsplit(".", 1)[-1]


def idle_seconds() -> float:
    """Seconds since the last key press or mouse move anywhere on the PC (0 where unknown)."""
    if sys.platform != "win32":
        return 0.0
    import ctypes
    from ctypes import wintypes

    class LastInput(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

    info = LastInput()
    info.cbSize = ctypes.sizeof(LastInput)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return 0.0
    return max(0.0, (ctypes.windll.kernel32.GetTickCount() - info.dwTime) / 1000.0)


class GoodTiming:
    """Why ORION shouldn't speak up right now ('' when it may). Every check can be swapped in tests."""

    def __init__(
        self,
        quiet_hours: str = "",
        fullscreen: Callable[[], bool] | None = None,
        mic_in_use: Callable[[], str] = mic_in_use_by_others,
        quiet_mode: Callable[[], bool] = lambda: False,
        talking: Callable[[], bool] = lambda: False,
        clock: Callable[[], datetime] = datetime.now,
    ) -> None:
        if fullscreen is None:
            from orion.resources import fullscreen_app_running

            fullscreen = fullscreen_app_running
        self.quiet_hours = parse_quiet_hours(quiet_hours)
        self._fullscreen = fullscreen
        self._mic = mic_in_use
        self._quiet_mode = quiet_mode
        self._talking = talking
        self._clock = clock

    def busy(self) -> str:
        """Hard reasons: speaking now would interrupt something. Urgent alerts become a silent card."""
        if self._talking():
            return "you're talking to me"
        if self._quiet_mode():
            return "Quiet mode is on"
        try:
            if self._fullscreen():
                return "a full-screen app is in front"
        except Exception:
            pass
        try:
            app = self._mic()
        except Exception:
            app = ""
        if app:
            return f"{app} is using the microphone"
        return ""

    def wait_reason(self) -> str:
        """Every reason to hold a normal alert back, quiet hours included."""
        return self.busy() or ("it's your quiet hours" if in_quiet_hours(self._clock(), self.quiet_hours) else "")
