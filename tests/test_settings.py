"""Your own settings: saved outside git, layered over the shared defaults, validated."""

import pytest

from orion.config import load_config
from orion.settings import save_user_settings


def test_user_settings_override_the_shared_defaults(tmp_path):
    shared = tmp_path / "orion.toml"
    shared.write_text('[tts]\nvoice_en = "bf_emma"\nspeed = 0.95\n[tools]\ninternet = false\n', encoding="utf-8")
    user = tmp_path / "settings.toml"
    save_user_settings({"tools": {"internet": True}, "ui": {"orb_size": 160}}, path=user)
    save_user_settings({"tts": {"voice_en": "bm_george"}}, path=user)  # merges, keeps the rest
    cfg = load_config(shared, user_path=user)
    assert cfg.tools.internet is True
    assert cfg.ui.orb_size == 160
    assert cfg.tts.voice_en == "bm_george" and cfg.tts.speed == 0.95  # untouched keys stay


def test_values_round_trip_with_quotes_unicode_and_lists(tmp_path):
    user = tmp_path / "settings.toml"
    save_user_settings(
        {"tts": {"voice_en": 'bf_"emma ✦'}, "tools": {"internet": False, "read_folders": ["D:/notes"]}}, path=user
    )
    cfg = load_config(tmp_path / "none.toml", user_path=user)
    assert cfg.tts.voice_en == 'bf_"emma ✦' and cfg.tools.internet is False and cfg.tools.read_folders == ["D:/notes"]


def test_unknown_settings_are_refused_before_saving(tmp_path):
    user = tmp_path / "settings.toml"
    with pytest.raises(ValueError):
        save_user_settings({"tools": {"home_city": "Pune"}}, path=user)  # no stored city, by design
    with pytest.raises(ValueError):
        save_user_settings({"assistant": {"name": "Jarvis"}}, path=user)  # the name is fixed: Orion
    with pytest.raises(ValueError):
        save_user_settings({"ui": {"orb_corner": "top-left"}}, path=user)  # the orb is always bottom-right
    assert not user.exists()


def test_user_settings_live_in_the_git_ignored_data_folder():
    from orion.config import USER_SETTINGS
    from orion.paths import ROOT

    assert USER_SETTINGS.relative_to(ROOT).parts[0] == "data"
    assert "data/" in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()


def test_internet_starts_off():
    from orion.config import Config

    assert Config().tools.internet is False
