"""Speaker verification: other voices can chat, but only yours can act or let ORION go online."""

import numpy as np
import pytest

from orion.enroll import consistency
from orion.safety import ActionRequest, AuditLog, Gatekeeper, Tier, ToolRegistry
from tests.test_internet import WEATHER, make_app  # noqa: F401 (fixture)


def unit(*xs):
    v = np.array(xs, dtype=float)
    return v / np.linalg.norm(v)


def test_voiceprint_is_the_normalised_average():
    from orion.audio.voiceid import make_voiceprint

    vp = make_voiceprint([unit(1, 0), unit(0, 1)])
    assert np.allclose(vp, unit(1, 1))


def test_consistency_of_recordings():
    assert consistency([unit(1, 0), unit(1, 0.05), unit(1, -0.05)]) > 0.99
    assert consistency([unit(1, 0), unit(0, 1)]) == pytest.approx(0.0)


def test_voiceprint_save_load_forget(tmp_path):
    from orion.audio.voiceid import forget_voiceprint, load_voiceprint, save_voiceprint

    path = tmp_path / "vp.npy"
    assert load_voiceprint(path) is None
    save_voiceprint(unit(3, 4), path)
    assert np.allclose(load_voiceprint(path), unit(3, 4))
    assert forget_voiceprint(path) and not path.exists() and not forget_voiceprint(path)


# -- the gatekeeper ------------------------------------------------------------------


@pytest.fixture
def gk(tmp_path):
    registry = ToolRegistry()
    registry.tool(Tier.READ, name="battery")(lambda: "95%")
    registry.tool(Tier.LOCAL, name="volume_up")(lambda: "up")
    return Gatekeeper(registry, AuditLog(tmp_path / "audit"), internet_allowed=lambda: True)


def test_another_voice_can_ask_but_not_act(gk):
    assert gk.run(ActionRequest("battery", speaker_verified=False)).output == "95%"  # Tier 0: fine
    refused = gk.run(ActionRequest("volume_up", speaker_verified=False))
    assert not refused.ok and "owner's voice" in refused.reason
    assert gk.run(ActionRequest("volume_up", speaker_verified=True)).output == "up"


# -- the app -------------------------------------------------------------------------


def test_another_voice_cannot_turn_the_internet_on_but_can_turn_it_off(make_app):  # noqa: F811
    from orion.internet import WENT_OFF

    app = make_app([], internet=False)
    assert "only my owner" in app.ask("turn on the internet", verified=False)[0]
    assert app.internet is False
    app.internet = True
    assert app.ask("go offline", verified=False)[0] == WENT_OFF  # switching off is always safe


def test_another_voice_cannot_say_yes_to_going_online(make_app):  # noqa: F811
    from orion.internet import ASK

    app = make_app([WEATHER])
    assert app.ask("What's the weather in Pune?")[0] == ASK
    assert "only my owner" in app.ask("yes", verified=False)[0]
    assert make_app.calls == []


# -- the real model (only where it has been downloaded) ------------------------------


def test_unenrolled_voice_id_treats_everyone_as_you(monkeypatch):
    from orion.audio import voiceid

    if not (voiceid.VOICEID_DIR / "embedding_model.ckpt").exists():
        pytest.skip("voice ID model not downloaded")
    monkeypatch.setattr(voiceid, "load_voiceprint", lambda: None)
    vid = voiceid.VoiceId()
    assert vid.verify(np.zeros(16000 * 2, np.float32)).verified


def test_real_model_tells_voices_apart(monkeypatch):
    from orion.audio import voiceid

    if not (voiceid.VOICEID_DIR / "embedding_model.ckpt").exists():
        pytest.skip("voice ID model not downloaded")
    from orion.audio.models import KOKORO_DIR

    if not (KOKORO_DIR / "kokoro-v1.0.onnx").exists():
        pytest.skip("voice model not downloaded")
    from orion.audio.tts import _load_kokoro

    kok = _load_kokoro()

    def say(text, voice):
        s, sr = kok.create(text, voice=voice, speed=1.0, lang="en-us")
        idx = np.linspace(0, len(s) - 1, int(len(s) * 16000 / sr)).astype(int)
        return s[idx].astype(np.float32)

    monkeypatch.setattr(voiceid, "load_voiceprint", lambda: None)
    vid = voiceid.VoiceId()
    enrol = [vid.embed(say(t, "am_michael")) for t in ("Turn the volume down please.", "Open my notes for me.")]
    vid.voiceprint = voiceid.make_voiceprint(enrol)
    assert vid.verify(say("What is the weather in Chennai tomorrow?", "am_michael")).verified
    assert not vid.verify(say("What is the weather in Chennai tomorrow?", "af_bella")).verified
    assert not vid.verify(say("Hi", "am_michael")[:8000]).verified  # half a second: too short to tell
