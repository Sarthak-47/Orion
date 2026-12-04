"""Your own settings: saved outside git, layered over the shared defaults, validated."""

import pytest

from orion.config import load_config
from orion.settings import save_user_settings


def test_user_settings_override_the_shared_defaults(tmp_path):
    shared = tmp_path / "orion.toml"
    shared.write_text('[tts]\nvoice_en = "bf_emma"\nspeed = 0.95\n[tools]\nhome_city = ""\n', encoding="utf-8")
    user = tmp_path / "settings.toml"
    save_user_settings({"tools": {"home_city": "Chennai"}, "assistant": {"user_title": "boss"}}, path=user)
    save_user_settings({"tts": {"voice_en": "bm_george"}}, path=user)  # merges, keeps the rest
    cfg = load_config(shared, user_path=user)
    assert cfg.tools.home_city == "Chennai"
    assert cfg.assistant.user_title == "boss"
    assert cfg.tts.voice_en == "bm_george" and cfg.tts.speed == 0.95  # untouched keys stay


def test_values_round_trip_with_quotes_unicode_and_lists(tmp_path):
    user = tmp_path / "settings.toml"
    save_user_settings(
        {"assistant": {"name": 'Or"ion ✦'}, "tools": {"weather": False, "read_folders": ["D:/notes"]}}, path=user
    )
    cfg = load_config(tmp_path / "none.toml", user_path=user)
    assert cfg.assistant.name == 'Or"ion ✦' and cfg.tools.weather is False and cfg.tools.read_folders == ["D:/notes"]


def test_unknown_settings_are_refused_before_saving(tmp_path):
    user = tmp_path / "settings.toml"
    with pytest.raises(ValueError):
        save_user_settings({"tools": {"home_town": "Pune"}}, path=user)
    with pytest.raises(ValueError):
        save_user_settings({"wizardry": {"level": 9}}, path=user)
    assert not user.exists()


def test_user_settings_live_in_the_git_ignored_data_folder():
    from orion.config import USER_SETTINGS
    from orion.paths import ROOT

    assert USER_SETTINGS.relative_to(ROOT).parts[0] == "data"
    assert "data/" in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
