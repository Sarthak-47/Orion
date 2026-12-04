"""App control (Tier 1: local and reversible): open, close and switch to apps.

- Opens only apps from your Start menu (desktop and Store apps), by name. No paths, no commands,
  no arguments, so nothing arbitrary can be run this way.
- Admin and system tools (Registry Editor, Command Prompt, PowerShell, ...) are refused for now.
- Closing is the same as clicking the window's X: the app can still ask "save changes?". Nothing is
  ever force-killed.
"""

from __future__ import annotations

import difflib
import json
import re
import subprocess
import sys
import threading
import time
from dataclasses import dataclass

REFRESH_SECONDS = 30 * 60
RELAUNCH_GUARD = 15.0  # seconds: asking again while an app is still starting won't open a second copy

# Never opened by ORION (for now): tools that can change system settings or run commands.
BLOCKED = re.compile(
    r"regedit|registry editor|command prompt|\bcmd\b|powershell|terminal|windows tools|group policy|"
    r"computer management|services|task scheduler|disk management|device manager|system configuration|"
    r"local security policy|event viewer|recovery|uninstall|control panel",
    re.IGNORECASE,
)

# What people say -> the Start menu name.
ALIASES = {
    "chrome": "google chrome",
    "vs code": "visual studio code",
    "vscode": "visual studio code",
    "code": "visual studio code",
    "edge": "microsoft edge",
    "explorer": "file explorer",
    "files": "file explorer",
    "word": "word",
    "excel": "excel",
    "powerpoint": "powerpoint",
    "calc": "calculator",
}


@dataclass(frozen=True)
class App:
    name: str
    app_id: str


class AppCatalog:
    """Start-menu apps, read with Windows' own Get-StartApps (cached; refreshed in the background)."""

    def __init__(self, loader=None) -> None:
        self._loader = loader or _get_start_apps
        self._apps: list[App] = []
        self._loaded_at = 0.0
        self._lock = threading.Lock()

    def load(self) -> None:
        apps = self._loader()
        with self._lock:
            self._apps = apps
            self._loaded_at = time.monotonic()

    def load_in_background(self) -> None:
        threading.Thread(target=self.load, daemon=True, name="app-catalog").start()

    def apps(self) -> list[App]:
        if time.monotonic() - self._loaded_at > REFRESH_SECONDS or not self._apps:
            self.load()
        with self._lock:
            return list(self._apps)

    def find(self, spoken: str) -> App | None:
        """The app this name most likely means, or None if nothing is close enough."""
        wanted = _clean(spoken)
        wanted = ALIASES.get(wanted, wanted)
        apps = self.apps()
        by_name = {a.name.lower(): a for a in apps}
        if wanted in by_name:
            return by_name[wanted]
        starts = [a for n, a in by_name.items() if n.startswith(wanted + " ") or n.startswith(wanted)]
        if len(starts) == 1:
            return starts[0]
        close = difflib.get_close_matches(wanted, list(by_name), n=1, cutoff=0.75)
        if close:
            return by_name[close[0]]
        if starts:
            return min(starts, key=lambda a: len(a.name))  # "spotify" -> "Spotify" before "Spotify Helper"
        return None


def _clean(name: str) -> str:
    name = name.strip().lower().rstrip(".!?")
    name = re.sub(r"^(the|my|a)\s+", "", name)
    # "my chrome tab", "the chrome browser", "spotify app" -> "chrome", "spotify"
    return re.sub(r"(\s+(app|application|window|windows|program|tab|tabs|browser))+$", "", name).strip()


def _get_start_apps() -> list[App]:
    if sys.platform != "win32":
        return []
    out = subprocess.run(
        ["powershell.exe", "-NoProfile", "-Command", "Get-StartApps | ConvertTo-Json -Compress"],
        capture_output=True,
        timeout=30,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ).stdout
    data = json.loads(out.decode("utf-8-sig") or "[]")
    if isinstance(data, dict):
        data = [data]
    return [App(d["Name"], d["AppID"]) for d in data if d.get("Name") and d.get("AppID")]


# -- windows ------------------------------------------------------------------------


# Shell windows that belong to explorer.exe but are Windows itself. Sending "close" to the desktop
# (Progman) opens the Shut Down dialog, so these are never matched.
_SHELL_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "NotifyIconOverflowWindow"}
_GW_OWNER = 4
_GWL_EXSTYLE = -20
_WS_EX_TOOLWINDOW = 0x00000080


def _is_app_window(user32, hwnd: int) -> bool:
    """A real app window (the kind that gets a taskbar button): not owned, not a tool window, not the shell."""
    import ctypes

    cls = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, cls, 64)
    if cls.value in _SHELL_CLASSES:
        return False
    if user32.GetWindow(hwnd, _GW_OWNER):
        return False  # dialogs and pop-ups belong to another window
    return not user32.GetWindowLongW(hwnd, _GWL_EXSTYLE) & _WS_EX_TOOLWINDOW


def _windows_of(app_name: str) -> list[int]:
    """Visible top-level windows that belong to this app (matched by process name or window title)."""
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes

    import psutil

    user32 = ctypes.windll.user32
    wanted = _clean(app_name)
    words = [w for w in re.split(r"\W+", wanted) if len(w) > 2]
    found: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd) or user32.GetWindowTextLengthW(hwnd) == 0:
            return True
        if not _is_app_window(user32, hwnd):
            return True  # menus, pop-ups, tool windows, the desktop and the taskbar are never touched
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        try:
            proc = psutil.Process(pid.value).name().lower().removesuffix(".exe")
        except Exception:
            proc = ""
        n = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        title = buf.value.lower()
        if proc and (proc in wanted.replace(" ", "") or any(w in proc for w in words)):
            found.append(hwnd)
        elif title.endswith(wanted) or title.endswith("- " + wanted):
            found.append(hwnd)  # e.g. "notes.txt - Notepad"
        return True

    user32.EnumWindows(visit, 0)
    return found


def _bring_to_front(hwnd: int) -> None:
    import ctypes

    user32 = ctypes.windll.user32
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    # Windows only lets the app that has focus move another window to the front; a tiny Alt tap
    # (the documented workaround) grants that.
    user32.keybd_event(0x12, 0, 0, 0)
    user32.keybd_event(0x12, 0, 2, 0)
    user32.SetForegroundWindow(hwnd)


# -- the tools ------------------------------------------------------------------------


class AppControl:
    def __init__(self, catalog: AppCatalog | None = None, launch=None, wait: float = 6.0) -> None:
        self.catalog = catalog or AppCatalog()
        self._launch = launch or _launch
        self._wait = wait
        self._launched: dict[str, float] = {}

    def open_app(self, name: str) -> str:
        """Open an app from the Start menu by its name (e.g. 'Spotify', 'Notepad', 'VS Code')."""
        if BLOCKED.search(name):
            return f"{name} is a system tool; ORION doesn't open those. Please open it yourself."
        app = self.catalog.find(name)
        if app is None:
            return f"No app called {name!r} in the Start menu. Ask the user for its exact name."
        if BLOCKED.search(app.name):
            return f"{app.name} is a system tool; ORION doesn't open those. Please open it yourself."
        windows = _windows_of(app.name)
        if windows:
            _bring_to_front(windows[0])
            return f"{app.name} was already open; brought it to the front."
        if time.monotonic() - self._launched.get(app.app_id, -1e9) < RELAUNCH_GUARD:
            return f"{app.name} is still starting."  # don't open a second copy while the first loads
        self._launched[app.app_id] = time.monotonic()
        self._launch(app)
        # Wait for its window, so "opened" is true when ORION says it.
        deadline = time.monotonic() + self._wait
        while time.monotonic() < deadline:
            if _windows_of(app.name):
                return f"Opened {app.name}."
            time.sleep(0.25)
        return f"Starting {app.name}; it's taking a moment to appear."

    def close_app(self, name: str) -> str:
        """Close an app's windows, like clicking X (the app can still ask to save first)."""
        app = self.catalog.find(name)
        label = app.name if app else name
        windows = _windows_of(label)
        if not windows:
            return f"{label} doesn't seem to be open."
        import ctypes

        for hwnd in windows:
            ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE: a polite request
        n = len(windows)
        return f"Asked {label} to close ({n} window{'s' if n > 1 else ''}). It may ask to save first."

    def switch_to_app(self, name: str) -> str:
        """Bring an open app's window to the front."""
        app = self.catalog.find(name)
        label = app.name if app else name
        windows = _windows_of(label)
        if not windows:
            return f"{label} isn't open. Should I open it?"
        _bring_to_front(windows[0])
        return f"Switched to {label}."


def _launch(app: App) -> None:
    # Start-menu apps (desktop and Store) all open through the shell's AppsFolder.
    subprocess.Popen(
        ["explorer.exe", f"shell:AppsFolder\\{app.app_id}"],
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
