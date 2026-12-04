"""The first-run setup: answers become settings; Enter keeps the defaults."""

from orion.config import Config
from orion.setup_wizard import run_wizard


def answers(*replies):
    it = iter(replies)
    return lambda _prompt: next(it)


def test_enter_all_the_way_keeps_defaults():
    updates = run_wizard(Config(), ask=answers("", "", "", "", "", ""), say=lambda _s: None, pick_voice=lambda _c: None)
    assert updates == {"tools": {"weather": True}}


def test_answers_become_settings():
    picked = []
    updates = run_wizard(
        Config(),
        ask=answers("Jarvis", "boss", "Chennai", "n", "top-left", "y"),
        say=lambda _s: None,
        pick_voice=lambda _c: picked.append(1) or "bm_george",
    )
    assert updates == {
        "assistant": {"name": "Jarvis", "user_title": "boss"},
        "tools": {"home_city": "Chennai", "weather": False},
        "ui": {"orb_corner": "top-left"},
        "tts": {"voice_en": "bm_george"},
    }
    assert picked == [1]


def test_unknown_corner_is_ignored_with_a_note():
    said = []
    updates = run_wizard(Config(), ask=answers("", "", "", "", "middle", ""), say=said.append, pick_voice=None)
    assert "ui" not in updates and any("Unknown corner" in s for s in said)


def test_long_answers_are_trimmed():
    updates = run_wizard(Config(), ask=answers("x" * 200, "", "", "", "", ""), say=lambda _s: None)
    assert len(updates["assistant"]["name"]) == 30


def test_no_one_answering_postpones_setup_and_ctrl_c_skips_it(monkeypatch, tmp_path):
    import orion.setup_wizard as wiz

    monkeypatch.setattr(wiz, "SETUP_DONE", tmp_path / ".setup_done")
    monkeypatch.setattr(wiz, "DATA", tmp_path)

    def no_input(_cfg, **_kw):
        raise EOFError

    monkeypatch.setattr(wiz, "run_wizard", no_input)
    wiz.main(Config())
    assert wiz.needs_setup()  # will ask again next time

    def ctrl_c(_cfg, **_kw):
        raise KeyboardInterrupt

    monkeypatch.setattr(wiz, "run_wizard", ctrl_c)
    wiz.main(Config())
    assert not wiz.needs_setup()  # you skipped it on purpose
