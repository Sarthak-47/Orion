"""Screen brightness, locking the PC, and shutting down or restarting.

- Brightness (Tier 1) works on laptop screens through Windows' own WMI brightness methods. Desktop
  monitors usually don't support it, and ORION says so.
- Locking (Tier 1) is the same as pressing Win+L.
- Shutting down or restarting (Tier 2) goes on a confirmation card. After your click Windows waits
  60 seconds, so "cancel the shutdown" (or `shutdown /a`) still stops it.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

DELAY = 60  # seconds Windows waits after a confirmed shutdown or restart
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _system32(exe: str) -> str:
    return str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / exe)


def _powershell(script: str) -> str:
    out = subprocess.run(
        [_system32(r"WindowsPowerShell\v1.0\powershell.exe"), "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True,
        text=True,
        timeout=15,
        creationflags=_NO_WINDOW,
    )
    if out.returncode != 0:
        raise OSError((out.stderr or "brightness isn't supported").strip()[:120])
    return out.stdout.strip()


def _read_brightness() -> int:
    raw = _powershell("(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness).CurrentBrightness")
    return int(raw.split()[0])


def _write_brightness(percent: int) -> None:
    _powershell(
        "Invoke-CimMethod -InputObject (Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods) "
        f"-MethodName WmiSetBrightness -Arguments @{{Timeout=1; Brightness={int(percent)}}} | Out-Null"
    )


def _lock() -> None:
    import ctypes

    if not ctypes.windll.user32.LockWorkStation():
        raise OSError("Windows refused to lock")


def _shutdown(args: list[str]) -> None:
    subprocess.run([_system32("shutdown.exe"), *args], check=True, timeout=15, creationflags=_NO_WINDOW)


class Power:
    def __init__(
        self,
        read: Callable[[], int] = _read_brightness,
        write: Callable[[int], None] = _write_brightness,
        lock: Callable[[], None] = _lock,
        shutdown: Callable[[list[str]], None] = _shutdown,
    ) -> None:
        self.read, self.write, self.lock, self.shutdown = read, write, lock, shutdown

    def brightness(self, percent: int = -1, change: int = 0) -> str:
        """Screen brightness: set it to `percent` (0-100), or change it by `change` (e.g. 20 or -20), or with
        neither just say what it is now. Works on laptop screens."""
        if sys.platform != "win32" and self.read is _read_brightness:
            return "Brightness control is only on Windows."
        try:
            now = self.read()
            if int(percent) < 0 and not int(change):
                return f"The screen brightness is {now} percent."
            target = int(percent) if int(percent) >= 0 else now + int(change)
            target = max(5, min(100, target))  # never fully black: you couldn't see to turn it back up
            self.write(target)
        except (OSError, ValueError, IndexError, subprocess.SubprocessError):
            return "This screen's brightness can't be changed from Windows (usually a desktop monitor). Tell the user."
        return f"Brightness set to {target} percent."

    def lock_pc(self) -> str:
        """Lock the PC (like Win+L). The user signs back in as usual."""
        try:
            self.lock()
        except (OSError, AttributeError):
            return "Couldn't lock the PC. Tell the user to press Win+L."
        return "Locked."

    def _proposal(self, restart: bool):
        from orion.safety.confirm import Proposal

        verb = "Restart" if restart else "Shut down"

        def run() -> str:
            self.shutdown(["/r" if restart else "/s", "/t", str(DELAY), "/c", f"ORION: {verb.lower()} as you asked."])
            return f"The PC will {verb.lower()} in {DELAY} seconds. Say 'cancel the shutdown' to stop it."

        return Proposal(
            title=f"{verb} the PC?",
            fields=(("In", f"{DELAY} seconds after you click"), ("Unsaved work", "Save it first: apps will close")),
            body="You can still stop it within the minute: say 'cancel the shutdown'.",
            execute=run,
            action=verb,
        )

    def shut_down_pc(self) -> object:
        """Shut down the PC. It goes on a confirmation card; nothing happens until the user clicks it."""
        return self._proposal(restart=False)

    def restart_pc(self) -> object:
        """Restart the PC. It goes on a confirmation card; nothing happens until the user clicks it."""
        return self._proposal(restart=True)

    def cancel_shutdown(self) -> str:
        """Stop a shutdown or restart that is counting down."""
        try:
            self.shutdown(["/a"])
        except (OSError, subprocess.SubprocessError):
            return "There was no shutdown counting down."
        return "Cancelled: the PC stays on."
