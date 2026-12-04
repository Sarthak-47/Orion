"""PC tools (Tier 0, read-only): battery, CPU, memory, disks, running apps."""

from __future__ import annotations

import sys

import psutil

GB = 1024**3


def pc_status() -> str:
    """Battery, CPU, memory and free disk space right now."""
    lines = []
    battery = psutil.sensors_battery()
    if battery is not None:
        state = "plugged in" if battery.power_plugged else "on battery"
        left = ""
        if not battery.power_plugged and battery.secsleft not in (
            psutil.POWER_TIME_UNLIMITED,
            psutil.POWER_TIME_UNKNOWN,
        ):
            hours, minutes = divmod(int(battery.secsleft) // 60, 60)
            left = f", about {hours} h {minutes} min left"
        lines.append(f"Battery: {battery.percent:.0f}%, {state}{left}.")
    else:
        lines.append("Battery: none (desktop PC).")
    lines.append(f"CPU: {psutil.cpu_percent(interval=0.3):.0f}% busy.")
    mem = psutil.virtual_memory()
    lines.append(f"Memory: {mem.used / GB:.1f} of {mem.total / GB:.0f} GB used ({mem.percent:.0f}%).")
    for part in psutil.disk_partitions(all=False):
        if "cdrom" in part.opts or not part.fstype:
            continue
        try:
            usage = psutil.disk_usage(part.mountpoint)
        except OSError:
            continue
        lines.append(
            f"Drive {part.mountpoint.rstrip(chr(92))}: {usage.free / GB:.0f} GB free of {usage.total / GB:.0f} GB."
        )
    return "\n".join(lines)


def _window_process_ids() -> set[int]:
    """Processes that own a visible, titled top-level window (the apps you see on the taskbar)."""
    if sys.platform != "win32":
        return set()
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    pids: set[int] = set()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _lparam):
        if user32.IsWindowVisible(hwnd) and user32.GetWindowTextLengthW(hwnd) > 0:
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            pids.add(pid.value)
        return True

    user32.EnumWindows(visit, 0)
    return pids


# Windows' own background windows that aren't apps you opened.
_NOT_APPS = {"explorer", "textinputhost", "applicationframehost", "shellexperiencehost", "searchhost", "systemsettings"}


def running_apps() -> str:
    """Apps that have a window open right now (names only; window titles stay private)."""
    names: dict[str, int] = {}
    for pid in _window_process_ids():
        try:
            name = psutil.Process(pid).name()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
        base = name.removesuffix(".exe").removesuffix(".EXE")
        if base.lower() in _NOT_APPS:
            continue
        names[base] = names.get(base, 0) + 1
    if not names:
        return "No app windows are open."
    shown = [f"{n} ({c} windows)" if c > 1 else n for n, c in sorted(names.items(), key=lambda kv: kv[0].lower())]
    return "Open apps: " + ", ".join(shown) + "."
