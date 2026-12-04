"""What the PC has to spare right now: free GPU memory, battery, a full-screen app (game or video).

Read with plain tools (nvidia-smi, psutil, Windows calls) so nothing extra is installed.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from dataclasses import dataclass


@dataclass(frozen=True)
class GpuMemory:
    free_mb: int
    total_mb: int
    name: str
    busy_percent: int = 0


def gpu_memory() -> GpuMemory | None:
    """Free and total memory of the first NVIDIA GPU, or None (no NVIDIA GPU or driver)."""
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        out = subprocess.run(
            [exe, "--query-gpu=memory.free,memory.total,utilization.gpu,name", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
        free, total, busy, name = (x.strip() for x in out.strip().splitlines()[0].split(",", 3))
        return GpuMemory(int(free), int(total), name, int(busy))
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


@dataclass(frozen=True)
class Snapshot:
    gpu: GpuMemory | None
    battery: bool
    fullscreen: bool


@dataclass(frozen=True)
class PowerPlan:
    speech_on_cpu: bool
    slow_animation: bool
    reason: str


LOW_VRAM_MB = 700  # below this, Whisper leaves the GPU
RESTORE_VRAM_MB = 2500  # Whisper needs ~1.5 GB: only come back with room to spare
GAME_BUSY_PERCENT = 60


def decide(snap: Snapshot, speech_on_cpu_now: bool, battery_saver: bool) -> PowerPlan:
    """Where speech recognition should run, and whether to save power. Pure, so it is easy to test."""
    gpu = snap.gpu
    game = snap.fullscreen and gpu is not None and gpu.busy_percent >= GAME_BUSY_PERCENT
    battery = snap.battery and battery_saver
    if gpu is not None:
        # Thresholds differ in each direction (hysteresis), so it doesn't flip back and forth.
        low = gpu.free_mb < (RESTORE_VRAM_MB if speech_on_cpu_now else LOW_VRAM_MB)
    else:
        low = False
    if low:
        return PowerPlan(True, battery, "GPU memory is low")
    if game:
        return PowerPlan(True, battery, "a game is using the GPU")
    if battery:
        return PowerPlan(True, True, "on battery")
    return PowerPlan(False, False, "normal")


def snapshot() -> Snapshot:
    return Snapshot(gpu_memory(), on_battery(), fullscreen_app_running())


class ResourceMonitor:
    """Checks the PC every few seconds and calls on_change(plan) when the plan changes."""

    def __init__(
        self,
        on_change,
        battery_saver: bool = True,
        interval: float = 10.0,
        min_dwell: float = 60.0,
        read=snapshot,
        clock=None,
    ) -> None:
        import threading
        import time

        self._on_change = on_change
        self._battery_saver = battery_saver
        self._interval = interval
        self._min_dwell = min_dwell  # seconds between switches, so a brief spike doesn't cause churn
        self._read = read
        self._clock = clock or time.monotonic
        self._stop = threading.Event()
        self.plan = PowerPlan(False, False, "normal")
        self._changed_at = -1e9
        self._thread: threading.Thread | None = None

    def check_once(self) -> PowerPlan:
        try:
            snap = self._read()
        except Exception:
            return self.plan
        plan = decide(snap, self.plan.speech_on_cpu, self._battery_saver)
        now = self._clock()
        if plan.speech_on_cpu != self.plan.speech_on_cpu and now - self._changed_at < self._min_dwell:
            return self.plan  # changed recently: wait before switching again
        if plan != self.plan:
            self.plan, self._changed_at = plan, now
            self._on_change(plan)
        return self.plan

    def start(self) -> None:
        import threading

        def loop() -> None:
            while not self._stop.wait(self._interval):
                self.check_once()

        self._thread = threading.Thread(target=loop, daemon=True, name="resource-monitor")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()


def on_battery() -> bool:
    import psutil

    battery = psutil.sensors_battery()
    return battery is not None and not battery.power_plugged


def fullscreen_app_running() -> bool:
    """True if the window in front covers its whole monitor (a game, a full-screen video), not the desktop."""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    if not hwnd or hwnd in (user32.GetDesktopWindow(), user32.GetShellWindow()):
        return False
    cls = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, cls, 64)
    if cls.value in ("Progman", "WorkerW", "Shell_TrayWnd"):
        return False  # the desktop and taskbar
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))

    class MonitorInfo(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", wintypes.RECT),
            ("rcWork", wintypes.RECT),
            ("dwFlags", wintypes.DWORD),
        ]

    monitor = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
    info = MonitorInfo()
    info.cbSize = ctypes.sizeof(MonitorInfo)
    if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return False
    m = info.rcMonitor
    return rect.left <= m.left and rect.top <= m.top and rect.right >= m.right and rect.bottom >= m.bottom
