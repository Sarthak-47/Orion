import os
from datetime import datetime
from pathlib import Path

import pytest

from orion import paths
from orion.brain.ollama_server import server_env
from orion.brain.persona import IST, system_prompt
from orion.config import BrainConfig, load_config


def test_shipped_config_loads():
    cfg = load_config(user_path=Path("no-such-settings.toml"))
    assert cfg.brain.port == 11435
    assert cfg.brain.base_url == "http://127.0.0.1:11435"
    assert cfg.tts.voice_en and cfg.tts.voice_hi


def test_unknown_setting_is_rejected(tmp_path):
    bad = tmp_path / "orion.toml"
    bad.write_text('[brain]\nmodle = "typo"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="modle"):
        load_config(bad)


def test_missing_file_gives_defaults(tmp_path):
    assert load_config(tmp_path / "none.toml", user_path=tmp_path / "none2.toml").brain.model == "qwen3:8b"


def test_local_env_points_inside_project(monkeypatch):
    for name in ("HF_HOME", "TMP", "TEMP", "XDG_CACHE_HOME", "PIP_CACHE_DIR", "TORCH_HOME"):
        monkeypatch.delenv(name, raising=False)
    applied = paths.setup_local_env()
    for name, value in applied.items():
        assert paths.is_inside_project(value), name
        assert os.environ[name] == value


def test_ollama_writes_only_inside_project():
    env = server_env(BrainConfig())
    for name in ("OLLAMA_MODELS", "USERPROFILE", "HOME", "LOCALAPPDATA", "APPDATA", "TMP", "TEMP"):
        assert paths.is_inside_project(env[name]), name
    assert env["OLLAMA_HOST"] == "127.0.0.1:11435"


def test_is_inside_project():
    assert paths.is_inside_project(paths.ROOT / "models")
    assert not paths.is_inside_project(paths.ROOT.parent)


def test_persona_mentions_name_language_rule_and_ist():
    prompt = system_prompt("Orion", "sir", now=datetime(2026, 12, 24, 9, 5, tzinfo=IST))
    assert "You are Orion" in prompt
    assert "Always reply in English" in prompt
    assert "24-12-2026" in prompt and "IST" in prompt


def test_persona_lists_what_orion_can_and_cannot_do():
    from orion.brain.persona import CAN_DO_NOW, CANNOT_DO_YET

    prompt = system_prompt("Orion", "sir")
    for item in CAN_DO_NOW + CANNOT_DO_YET:
        assert item in prompt
    assert "reminders" in prompt and "Never claim" in prompt
