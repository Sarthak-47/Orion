"""Volume control (Tier 1: local and reversible). Uses the Windows audio API through pycaw."""

from __future__ import annotations

import threading

STEP = 10  # percent per "up" / "down"
_lock = threading.Lock()


def _endpoint():
    import comtypes
    from pycaw.pycaw import AudioUtilities

    comtypes.CoInitialize()  # needed once per thread; harmless if repeated
    return AudioUtilities.GetSpeakers().EndpointVolume


def _level(ep) -> int:
    return round(ep.GetMasterVolumeLevelScalar() * 100)


def _set(ep, percent: int) -> int:
    percent = max(0, min(100, int(percent)))
    ep.SetMasterVolumeLevelScalar(percent / 100, None)
    if percent > 0 and ep.GetMute():
        ep.SetMute(0, None)
    return percent


def volume_up() -> str:
    """Turn the PC volume up a step (10%)."""
    with _lock:
        ep = _endpoint()
        return f"Volume is now {_set(ep, _level(ep) + STEP)}%."


def volume_down() -> str:
    """Turn the PC volume down a step (10%)."""
    with _lock:
        ep = _endpoint()
        return f"Volume is now {_set(ep, _level(ep) - STEP)}%."


def set_volume(percent: int) -> str:
    """Set the PC volume to a percentage from 0 to 100."""
    with _lock:
        return f"Volume is now {_set(_endpoint(), percent)}%."


def mute() -> str:
    """Mute the PC's sound."""
    with _lock:
        _endpoint().SetMute(1, None)
    return "Sound muted."


def unmute() -> str:
    """Unmute the PC's sound."""
    with _lock:
        ep = _endpoint()
        ep.SetMute(0, None)
        return f"Sound on, volume {_level(ep)}%."


def volume_status() -> str:
    """The current PC volume and whether it is muted."""
    with _lock:
        ep = _endpoint()
        return f"Volume {_level(ep)}%{', muted' if ep.GetMute() else ''}."
