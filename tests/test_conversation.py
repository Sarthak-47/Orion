from orion.conversation import Conversation


class FakeBrain:
    def __init__(self, chunks):
        self.chunks = chunks
        self.seen = []

    def stream_reply(self, messages):
        self.seen.append(messages)
        yield from self.chunks

    def warm_up(self):
        pass


class FakeVoice:
    def __init__(self):
        self.said = []
        self.on_first_audio = None

    def say(self, sentence):
        self.said.append(sentence)

    def stop(self):
        pass


def test_reply_is_spoken_sentence_by_sentence_and_remembered():
    voice = FakeVoice()
    conv = Conversation(brain=FakeBrain(["Four", ", sir. ", "Anything else?"]), voice=voice)
    reply, timing = conv.ask("What is 2 plus 2?")
    assert reply == "Four, sir. Anything else?"
    assert voice.said == ["Four, sir.", "Anything else?"]
    assert conv.history[-2:] == [
        {"role": "user", "content": "What is 2 plus 2?"},
        {"role": "assistant", "content": reply},
    ]
    assert timing.first_text is not None and timing.total is not None


def test_system_prompt_first_and_history_trimmed():
    brain = FakeBrain(["ok."])
    conv = Conversation(brain=brain, history_turns=2)
    for i in range(5):
        conv.ask(f"q{i}")
    msgs = brain.seen[-1]
    assert msgs[0]["role"] == "system"
    assert [m["content"] for m in msgs[1:-1]] == ["q2", "ok.", "q3", "ok."]
    assert msgs[-1]["content"].startswith("q4\n\n(Reply")  # the question plus its script reminder


def test_cancel_stops_the_reply_early():
    voice = FakeVoice()
    conv = Conversation(brain=FakeBrain(["One. ", "Two. ", "Three."]), voice=voice)
    calls = {"n": 0}

    def cancelled():
        calls["n"] += 1
        return calls["n"] > 1

    reply, _ = conv.ask("count", cancelled=cancelled)
    assert reply == "One."
    assert voice.said == ["One."]


def test_works_without_a_voice():
    conv = Conversation(brain=FakeBrain(["Hi."]))
    assert conv.ask("hello")[0] == "Hi."


def test_speak_false_shows_the_reply_without_speaking():
    voice = FakeVoice()
    conv = Conversation(brain=FakeBrain(["Done, sir."]), voice=voice)
    reply, _ = conv.ask("Quiet question", speak=False)
    assert reply == "Done, sir."
    assert voice.said == []


def test_script_reminder_is_sent_but_not_stored_in_history():
    brain = FakeBrain(["Theek hai, sir."])
    conv = Conversation(brain=brain)
    conv.ask("mujhe ek joke sunao")
    assert "Roman letters only" in brain.seen[-1][-1]["content"]
    assert conv.history[-2]["content"] == "mujhe ek joke sunao"
    conv.ask("आज क्या तारीख है?")
    assert "Devanagari" in brain.seen[-1][-1]["content"] and "Roman" not in brain.seen[-1][-1]["content"]
