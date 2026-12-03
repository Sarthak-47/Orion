import sys

import pytest

from orion.config import InputConfig
from orion.hotkeys import MOD_ALT, MOD_CONTROL, MOD_NOREPEAT, MOD_SHIFT, GlobalHotkeys, parse_hotkey


def test_parse_letter_hotkey():
    hk = parse_hotkey("Ctrl + Alt + K")
    assert hk.modifiers == {"ctrl", "alt"}
    assert hk.vk == ord("K")
    assert hk.label == "Ctrl+Alt+K"
    assert hk.flags == MOD_CONTROL | MOD_ALT | MOD_NOREPEAT


def test_parse_function_and_digit_keys():
    assert parse_hotkey("ctrl+alt+f12").vk == 0x7B
    assert parse_hotkey("ctrl+alt+f12").label == "Ctrl+Alt+F12"
    assert parse_hotkey("ctrl+alt+shift+1").vk == ord("1")
    assert parse_hotkey("ctrl+alt+shift+1").flags & MOD_SHIFT


@pytest.mark.parametrize("bad", ["k", "ctrl+alt+", "ctrl+alt+kk", "meta+k", "ctrl+alt+é", "ctrl+alt+f13"])
def test_parse_rejects_bad_hotkeys(bad):
    with pytest.raises(ValueError):
        parse_hotkey(bad)


def test_default_shortcuts_parse_and_differ():
    cfg = InputConfig()
    quiet, kill = parse_hotkey(cfg.quiet_hotkey), parse_hotkey(cfg.kill_hotkey)
    assert quiet != kill
    assert quiet.label == "Ctrl+Alt+Z" and kill.label == "Ctrl+Alt+K"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows hotkeys")
def test_real_registration_and_duplicate_detection():
    """Registers a rarely used shortcut for real, then shows a second owner is refused."""
    hk = parse_hotkey("ctrl+alt+shift+f11")
    first = GlobalHotkeys({hk: lambda: None})
    assert first.start() == []
    second = GlobalHotkeys({hk: lambda: None})
    try:
        assert second.start() == [hk]  # already owned (by `first`)
    finally:
        first.stop()
        second.stop()
