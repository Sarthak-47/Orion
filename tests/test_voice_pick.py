from orion.audio.tts import voice_for
from orion.config import TtsConfig


def test_english_and_hinglish_use_english_voice():
    cfg = TtsConfig()
    assert voice_for("Four, sir.", cfg) == ("bf_emma", "en-gb")
    assert voice_for("Aaj mausam accha hai, sir.", cfg) == ("bf_emma", "en-gb")


def test_devanagari_uses_hindi_voice():
    assert voice_for("आज मौसम बहुत अच्छा है।", TtsConfig()) == ("hf_beta", "hi")
