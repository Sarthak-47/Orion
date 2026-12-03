from types import SimpleNamespace as Key

import pytest

from orion.hotkeys import KeyState, parse_hotkey

CTRL_L = Key(name="ctrl_l", vk=None)
ALT_L = Key(name="alt_l", vk=None)
ALT_GR = Key(name="alt_gr", vk=None)
SHIFT = Key(name="shift", vk=None)


def letter(ch: str, shown: str | None = None):
    """A letter key; `shown` is the character the layout reports (e.g. 'æ' for Ctrl+Alt+Q)."""
    return Key(name=None, vk=ord(ch.upper()), char=shown or ch)


def test_parse():
    hk = parse_hotkey("Ctrl + Alt + X")
    assert hk.modifiers == {"ctrl", "alt"} and hk.vk == ord("X") and hk.label == "Ctrl+Alt+X"


@pytest.mark.parametrize("bad", ["x", "ctrl+alt+", "ctrl+alt+xx", "meta+x", "ctrl+alt+é"])
def test_parse_rejects_bad_hotkeys(bad):
    with pytest.raises(ValueError):
        parse_hotkey(bad)


def test_ctrl_alt_letter_matches_even_when_layout_shows_another_char():
    state, hk = KeyState(), parse_hotkey("ctrl+alt+q")
    for k in (CTRL_L, ALT_L):
        state.press(k)
    assert state.matches(hk, letter("q", shown="æ"))


def test_right_alt_never_counts_as_alt():
    """The talk key (Right Alt, sent as Ctrl+AltGr on some layouts) must not trigger shortcuts."""
    state, hk = KeyState(), parse_hotkey("ctrl+alt+x")
    for k in (CTRL_L, ALT_GR):
        state.press(k)
    assert not state.matches(hk, letter("x"))


def test_extra_modifier_does_not_match():
    state, hk = KeyState(), parse_hotkey("ctrl+alt+x")
    for k in (CTRL_L, ALT_L, SHIFT):
        state.press(k)
    assert not state.matches(hk, letter("x"))


def test_release_clears_keys_even_if_chars_differ():
    state, hk = KeyState(), parse_hotkey("ctrl+alt+x")
    state.press(CTRL_L)
    state.press(ALT_L)
    state.press(letter("q", shown="æ"))
    state.release(letter("q", shown="q"))  # release reports the plain letter
    state.release(ALT_L)
    assert not state.matches(hk, letter("x"))  # alt no longer held
    assert state._held == {"ctrl_l"}


def test_wrong_letter_does_not_match():
    state, hk = KeyState(), parse_hotkey("ctrl+alt+x")
    state.press(CTRL_L)
    state.press(ALT_L)
    assert not state.matches(hk, letter("o"))
