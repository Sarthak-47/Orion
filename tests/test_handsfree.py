"""Phase 7a: hands-free listening (say "Orion"), interrupting by voice, and echo cancellation."""

from __future__ import annotations

import numpy as np
import pytest

from orion.audio.echo import NoEcho, to_16k
from orion.audio.listen import WINDOW, HandsFree, MicListener, Segmenter, is_stop, split_name
from orion.handsfree import HandsFreeRunner


@pytest.mark.parametrize(
    ("said", "called", "rest"),
    [
        ("Hey Orion, what's the weather in Pune?", True, "what's the weather in Pune?"),
        ("What's the time, Orion?", True, "What's the time?"),
        ("Orion open chrome", True, "open chrome"),
        ("Okay Orion, set a timer for 5 minutes.", True, "set a timer for 5 minutes."),
        ("Can you, Orion, check my mail?", True, "Can you check my mail?"),
        ("Orion.", True, ""),
        ("Hey, O'Ryan", True, ""),
        ("I read about Orion's belt last night", False, "I read about Orion's belt last night"),
        ("Let's watch the Orions game", False, "Let's watch the Orions game"),
        ("What's the weather?", False, "What's the weather?"),
    ],
)
def test_the_name_anywhere(said, called, rest):
    assert split_name(said) == (called, rest)


def test_stop_words():
    assert all(is_stop(t) for t in ["stop", "Stop.", "wait", "okay stop", "that's enough", "stop talking", "cancel"])
    assert not any(is_stop(t) for t in ["stop the music", "wait for me at 5", "what's the bus stop name"])


def test_when_speech_counts_as_a_request():
    rules = HandsFree(follow_up=6, awake_for=8)
    assert rules.decide("what's the time", speaking=False, now=0).kind == "ignore"  # no name: not for ORION
    assert rules.decide("Orion, what's the time?", speaking=False, now=1).text == "what's the time?"
    assert rules.decide("Hey Orion", speaking=False, now=2).kind == "ack"  # "Yes, sir?"
    assert rules.decide("set a timer for ten minutes", speaking=False, now=5).text == "set a timer for ten minutes"
    assert rules.decide("and another one", speaking=False, now=6).kind == "ignore"  # used up
    rules.answered(now=10)
    assert rules.decide("what about tomorrow", speaking=False, now=14).text == "what about tomorrow"  # follow-up
    rules.answered(now=20)
    assert rules.decide("what about friday", speaking=False, now=27).kind == "ignore"  # too late
    assert rules.decide("stop", speaking=True, now=30).kind == "stop"  # talking over ORION
    assert rules.decide("stop", speaking=False, now=31).kind == "ignore"  # nothing to stop
    assert rules.decide("Orion, stop the music", speaking=True, now=32).text == "stop the music"


def test_segmenter_cuts_speech_and_drops_coughs():
    seg = Segmenter()
    window = np.ones(WINDOW, np.float32)
    scores = [0.0] * 20 + [0.9] * 40 + [0.1] * 20 + [0.9] * 3 + [0.0] * 30
    out = [s for s in (seg.push(window * i, p) for i, p in enumerate(scores)) if s is not None]
    assert len(out) == 1  # the 3-window blip (a cough) is dropped
    assert out[0][0] == 12  # starts with a little sound from before (the first syllable isn't lost)
    long = Segmenter(max_speech=1.0)
    cut = [s for s in (long.push(window, 0.9) for _ in range(100)) if s is not None]
    assert len(cut) >= 3 and all(len(c) <= 33 * WINDOW for c in cut)  # a monologue is cut into pieces


class FakeDetector:
    def __init__(self, scores):
        self.scores = iter(scores)

    def reset(self):
        pass

    def score(self, window):
        return next(self.scores, 0.0)


def test_mic_listener_hands_over_speech_and_pauses_for_the_talk_key():
    got = []
    mic = MicListener(got.append, echo=NoEcho(), detector=FakeDetector([0.9] * 30 + [0.0] * 30), segmenter=Segmenter())
    window = np.zeros(WINDOW, np.float32)
    for _ in range(60):
        mic.window(mic.feed(window))
    assert len(got) == 1
    mic.paused = True
    mic.detector = FakeDetector([0.9] * 30 + [0.0] * 30)
    for _ in range(60):
        mic.window(window)
    assert len(got) == 1


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


@pytest.fixture
def runner():
    said = {"text": "", "mine": True, "speaking": False}
    out = {"asked": [], "stopped": 0, "acks": 0, "transcribed": 0}

    def transcribe(_audio):
        out["transcribed"] += 1
        return said["text"]

    clock = Clock()
    r = HandsFreeRunner(
        verify=lambda _a: said["mine"],
        transcribe=transcribe,
        on_ask=out["asked"].append,
        on_stop=lambda: out.__setitem__("stopped", out["stopped"] + 1),
        on_ack=lambda: out.__setitem__("acks", out["acks"] + 1),
        speaking=lambda: said["speaking"],
        clock=clock,
    )
    return r, said, out, clock


AUDIO = np.zeros(16000, np.float32)


def test_other_voices_are_never_transcribed(runner):
    r, said, out, _ = runner
    said.update(text="Orion, open chrome", mine=False)  # the TV, or someone else
    assert r.handle(AUDIO).kind == "ignore" and out["transcribed"] == 0 and out["asked"] == []
    said["mine"] = None  # voice ID not loaded yet: nothing counts
    assert r.handle(AUDIO).kind == "ignore" and out["transcribed"] == 0
    assert r.ignored_voices == 2


def test_your_voice_and_the_name_make_a_request(runner):
    r, said, out, _ = runner
    said.update(text="Orion, what's the weather?")
    r.handle(AUDIO)
    assert out["asked"] == ["what's the weather?"] and out["stopped"] == 0
    said.update(text="Orion, what's the time?", speaking=True)  # over ORION: it stops, then listens
    r.handle(AUDIO)
    assert out["asked"][-1] == "what's the time?" and out["stopped"] == 1
    said.update(text="stop", speaking=True)
    assert r.handle(AUDIO).kind == "stop" and out["stopped"] == 2
    said.update(text="Hey Orion", speaking=False)
    assert r.handle(AUDIO).kind == "ack" and out["acks"] == 1


def test_a_short_stop_from_anyone_only_stops_orion_talking(runner):
    r, said, out, _ = runner
    short = np.zeros(8000, np.float32)  # one word: too short to recognise a voice
    said.update(text="Stop.", mine=False, speaking=True)
    assert r.handle(short).kind == "stop" and out["stopped"] == 1
    said.update(text="Orion, open chrome", mine=False, speaking=True)  # anything else: ignored
    assert r.handle(short).kind == "ignore" and out["asked"] == []
    said.update(text="Stop.", mine=False, speaking=False)  # ORION quiet: not even transcribed
    before = out["transcribed"]
    assert r.handle(short).kind == "ignore" and out["transcribed"] == before


def test_quiet_mode_hears_nothing(runner):
    r, said, out, _ = runner
    r.quiet = lambda: True
    said.update(text="Orion, open chrome")
    assert r.handle(AUDIO).kind == "ignore" and out["transcribed"] == 0


def test_starting_without_a_microphone_says_so():
    class Broken:
        running = False
        paused = False

        def start(self):
            raise OSError("no microphone")

        def stop(self):
            pass

    r = HandsFreeRunner(
        verify=lambda _a: True,
        transcribe=lambda _a: "",
        on_ask=lambda _t: None,
        on_stop=lambda: None,
        on_ack=lambda: None,
        speaking=lambda: False,
        listener_factory=lambda _cb: Broken(),
    )
    assert r.start() == "Hands-free couldn't start: no microphone" and not r.on


def test_listen_commands():
    from orion.app import _listen_command

    assert _listen_command("start listening") is True
    assert _listen_command("Turn off hands-free mode.") is False
    assert _listen_command("stop listening for my name") is False
    assert _listen_command("start listening to music") is None


def test_echo_reference_is_resampled():
    tone = np.sin(np.linspace(0, 200, 24000)).astype(np.float32)
    assert len(to_16k(tone, 24000)) == 16000 and len(to_16k(tone, 16000)) == 24000


def test_echo_canceller_takes_out_orions_voice():
    pytest.importorskip("livekit")  # CI doesn't install it (Windows app dependency)
    from orion.audio.echo import FRAME, EchoCanceller

    sr = 16000
    rng = np.random.default_rng(0)
    t = np.arange(sr * 5) / sr
    far = (0.3 * np.sin(2 * np.pi * 220 * t) * np.sin(2 * np.pi * 0.7 * t) + 0.1 * rng.standard_normal(len(t))).astype(
        np.float32
    )
    delay = int(0.06 * sr)
    mic = (np.concatenate([np.zeros(delay), far[:-delay]]) * 0.5).astype(np.float32)
    aec = EchoCanceller(output_latency=0.04)
    out = []
    for i in range(0, len(t) - FRAME + 1, FRAME):
        aec.played(far[i : i + FRAME], sr)
        out.append(aec.clean(mic[i : i + FRAME]))
    out = np.concatenate(out)
    tail = slice(3 * sr, 5 * sr)  # after it has adapted
    assert np.sqrt(np.mean(out[tail] ** 2)) < 0.2 * np.sqrt(np.mean(mic[tail] ** 2))


def test_the_orb_shows_the_microphone_is_on():
    from orion.ui.presence import Look, Presence

    assert Presence(ears=lambda: True).caption(Look.IDLE) == "hands-free"
    assert Presence().caption(Look.IDLE) == ""
