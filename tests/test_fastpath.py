"""The fast path: confident command matches run instantly; anything unsure goes to the brain."""

import numpy as np
import pytest

from orion.fastpath import COMMANDS, FastPath
from orion.meaning import EMBED_DIR, EMBED_FILES

# -- logic, with a fake meaning model (runs everywhere, including CI) ---------

_CONCEPTS = ["up", "down", "set", "mute", "unmute"]
_WORDS = {
    "up": ["up", "louder", "raise", "increase"],
    "down": ["down", "quieter", "lower", "decrease"],
    "set": ["set", "percent", "make the volume"],
    "mute": ["mute", "silence", "off"],
    "unmute": ["unmute", "back on"],
}


def fake_embed(texts):
    out = []
    for t in texts:
        t = t.lower()
        v = np.array([sum(w in t for w in _WORDS[c]) for c in _CONCEPTS], dtype=float)
        if "unmute" in t:
            v[3] = 0
        v = v + 1e-6
        out.append(v / np.linalg.norm(v))
    return np.array(out)


@pytest.fixture
def fp():
    return FastPath(fake_embed)


def test_confident_match_runs_with_arguments(fp):
    m = fp.match("set the volume to 35 percent")
    assert m.command.name == "set_volume" and m.args == {"percent": 35}


def test_set_volume_without_a_number_goes_to_the_brain(fp):
    assert fp.match("set the volume percent") is None


def test_a_command_must_mention_what_it_controls(fp):
    assert fp.match("louder") is not None  # "loud" counts
    assert fp.match("turn the lights up") is None  # meaning-alike, but not about sound


def test_long_sentences_and_questions_go_to_the_brain(fp):
    assert fp.match("volume up " * 12) is None
    assert fp.match("how loud is a jet engine?") is None


def test_every_command_has_a_reply_and_examples():
    for cmd in COMMANDS:
        assert cmd.reply and len(cmd.examples) >= 5


# -- the real meaning model (only where it has been downloaded) ---------------

have_model = all((EMBED_DIR / f.name).is_file() for f in EMBED_FILES)


@pytest.fixture(scope="module")
def real():
    if not have_model:
        pytest.skip("meaning model not downloaded (it is fetched on first run)")
    from orion.meaning import shared_embedder

    return FastPath(shared_embedder().embed)


@pytest.mark.parametrize(
    "text, command",
    [
        ("volume up", "volume_up"),
        ("turn it up a bit", "volume_up"),
        ("make it louder please", "volume_up"),
        ("turn the volume down a little", "volume_down"),
        ("make it a bit quieter", "volume_down"),
        ("mute the sound", "mute"),
        ("unmute please", "unmute"),
        ("set the volume to 70", "set_volume"),
    ],
)
def test_real_model_matches_commands(real, text, command):
    m = real.match(text)
    assert m is not None and m.command.name == command


@pytest.mark.parametrize(
    "text",
    [
        "tell me a joke about volume",
        "can you turn up the heat on this essay",
        "what is the weather in pune",
        "turn the lights up",
        "what's the volume of a sphere?",
        "mute my mic in zoom later",
        "set an alarm for 6",
        "turn it up to eleven, the party",
    ],
)
def test_real_model_leaves_everything_else_to_the_brain(real, text):
    assert real.match(text) is None


def test_real_model_is_fast(real):
    import time

    real.match("warm up")
    start = time.perf_counter()
    for _ in range(20):
        real.match("volume up")
    assert (time.perf_counter() - start) / 20 < 0.05  # well under 100 ms
