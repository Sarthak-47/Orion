"""Media controls (Tier 1): play/pause, next and previous track.

Pressed as the keyboard's media keys, so they work with whatever is playing: Spotify, YouTube in a
browser, VLC, Windows Media Player.
"""

from __future__ import annotations

import sys

VK_MEDIA_NEXT = 0xB0
VK_MEDIA_PREV = 0xB1
VK_MEDIA_PLAY_PAUSE = 0xB3
_KEYUP = 0x0002


def _press(vk: int) -> None:
    if sys.platform != "win32":
        return
    import ctypes

    ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
    ctypes.windll.user32.keybd_event(vk, 0, _KEYUP, 0)


def play_pause() -> str:
    """Play or pause whatever music or video is playing."""
    _press(VK_MEDIA_PLAY_PAUSE)
    return "Pressed play/pause."


def next_track() -> str:
    """Skip to the next song or video."""
    _press(VK_MEDIA_NEXT)
    return "Skipped to the next track."


def previous_track() -> str:
    """Go back to the previous song or video."""
    _press(VK_MEDIA_PREV)
    return "Went back to the previous track."
