"""Fillers while slow tools run, and cutting a long first sentence so it's heard sooner."""

import random

from orion.brain.base import ToolCall
from orion.conversation import Conversation
from orion.fillers import FILLERS, FillerPicker, wants_filler
from orion.speech_text import first_clause
from tests.test_conversation import FakeBrain, FakeTools


class CueVoice:
    def __init__(self):
        self.said, self.cues = [], []
        self.on_first_audio = None

    def say(self, sentence):
        self.said.append(sentence)

    def cue(self, line):
        self.cues.append(line)
        return True

    def stop(self):
        pass


def test_a_slow_tool_gets_one_filler_before_it_runs():
    voice = CueVoice()
    brain = FakeBrain([[ToolCall("weather", {"city": "Chennai"})], ["It's 31 degrees in Chennai, sir."]])
    tools = FakeTools("Chennai: 31°C, light rain.")
    conv = Conversation(brain=brain, voice=voice, tools=tools)
    reply, _ = conv.ask("Weather in Chennai?")
    assert len(voice.cues) == 1 and voice.cues[0] in FILLERS
    assert reply == "It's 31 degrees in Chennai, sir."  # the filler is never part of the reply
    assert voice.cues[0] not in conv.history[-1]["content"]


def test_no_filler_for_quick_tools_or_when_orion_already_spoke():
    voice = CueVoice()
    brain = FakeBrain([[ToolCall("pc_status", {})], ["Battery 95 percent, sir."]])
    Conversation(brain=brain, voice=voice, tools=FakeTools()).ask("Battery?")
    assert voice.cues == []  # pc_status is quick

    voice = CueVoice()
    brain = FakeBrain([["Checking Chennai for you, sir. ", ToolCall("weather", {"city": "Chennai"})], ["31 degrees."]])
    Conversation(brain=brain, voice=voice, tools=FakeTools("31°C")).ask("Weather in Chennai?")
    assert voice.cues == []  # it already said something


def test_no_filler_when_not_speaking():
    voice = CueVoice()
    brain = FakeBrain([[ToolCall("weather", {"city": "Chennai"})], ["31 degrees, sir."]])
    Conversation(brain=brain, voice=voice, tools=FakeTools("31°C")).ask("Weather in Chennai?", speak=False)
    assert voice.cues == []


def test_filler_picker_doesnt_repeat_itself():
    picker = FillerPicker(rng=random.Random(1))
    picks = [picker.pick() for _ in range(30)]
    assert all(a != b for a, b in zip(picks, picks[1:], strict=False))
    assert all(p in FILLERS for p in picks)
    assert wants_filler(["weather"]) and not wants_filler(["set_volume", "pc_status"])


def test_long_first_sentence_is_cut_after_its_first_clause():
    head, rest = first_clause(
        "Sure, sir, the weather in Chennai right now is 31 degrees with light rain expected later this evening."
    )
    assert head.endswith("31 degrees") and rest.startswith("with light rain")
    assert first_clause("Your battery is at 76 percent and it is charging, so you have plenty left.")[0] == (
        "Your battery is at 76 percent"
    )
    assert first_clause("Hello, sir. How can I help?") == ("Hello, sir. How can I help?",)  # short: whole
    assert first_clause("Yes, " + "a" * 80) == ("Yes, " + "a" * 80,)  # no good place: whole
    assert first_clause("The total is 1,250 rupees for everything you ordered from the shop today.") == (
        "The total is 1,250 rupees for everything you ordered from the shop today.",
    )  # never inside a number
