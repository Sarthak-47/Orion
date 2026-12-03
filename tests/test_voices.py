import numpy as np

from orion.audio.tts import smooth_edges
from orion.voices import set_voice_in_toml

TOML = '[tts]\nvoice_en = "bm_george"\nvoice_hi = "hm_omega"\nspeed = 0.95\n'


def test_set_voice_replaces_only_that_key():
    out = set_voice_in_toml(TOML, "voice_en", "bm_lewis")
    assert 'voice_en = "bm_lewis"' in out
    assert 'voice_hi = "hm_omega"' in out


def test_set_voice_adds_missing_key_to_tts_section():
    out = set_voice_in_toml("[tts]\nspeed = 1.0\n", "voice_en", "af_heart")
    assert out.startswith('[tts]\nvoice_en = "af_heart"')


def test_set_voice_adds_section_when_missing():
    out = set_voice_in_toml("[brain]\nport = 1\n", "voice_hi", "hf_alpha")
    assert out.endswith('[tts]\nvoice_hi = "hf_alpha"\n')


def test_smooth_edges_fades_ends_and_keeps_middle():
    s = np.ones(2400, dtype=np.float32)
    out = smooth_edges(s)
    assert out[0] == 0.0 and out[-1] == 0.0
    assert out[1200] == 1.0
    assert s[0] == 1.0  # input untouched
