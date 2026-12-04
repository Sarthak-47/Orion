from orion.conversation import Conversation


class FakeBrain:
    def __init__(self, chunks):
        self.chunks = chunks  # one list of chunks, or a list of lists (one per call)
        self.seen = []
        self.tools_seen = []

    def stream_reply(self, messages, tools=None):
        self.seen.append(list(messages))
        self.tools_seen.append(tools)
        chunks = self.chunks.pop(0) if self.chunks and isinstance(self.chunks[0], list) else self.chunks
        yield from chunks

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


class FakeTools:
    def __init__(self, result="Battery 95%, plugged in."):
        self.result = result
        self.calls = []

    def schemas(self, *texts):
        self.schema_texts = texts
        return [{"type": "function", "function": {"name": "pc_status"}}]

    def run(self, call, reason, context=""):
        self.calls.append((call, reason))
        self.context = context
        return self.result


def test_tool_call_runs_and_the_brain_answers_with_the_result():
    from orion.brain.base import ToolCall

    brain = FakeBrain([[ToolCall("pc_status", {})], ["Your battery is at 95 percent, sir."]])
    tools = FakeTools()
    voice = FakeVoice()
    conv = Conversation(brain=brain, voice=voice, tools=tools)
    reply, _ = conv.ask("How's my battery?")
    assert reply == "Your battery is at 95 percent, sir."
    assert tools.calls == [(ToolCall("pc_status", {}), "How's my battery?")]
    second = brain.seen[1]
    assert second[-2]["tool_calls"] == [{"function": {"name": "pc_status", "arguments": {}}}]
    assert second[-1] == {"role": "tool", "tool_name": "pc_status", "content": "Battery 95%, plugged in."}
    assert voice.said == ["Your battery is at 95 percent, sir."]
    # History keeps only the question and the final answer, not the tool chatter.
    assert [m["role"] for m in conv.history] == ["user", "assistant"]


def test_tool_rounds_are_limited_and_the_last_round_offers_no_tools():
    from orion.brain.base import ToolCall
    from orion.conversation import MAX_TOOL_ROUNDS

    loop = [ToolCall("pc_status", {})]
    brain = FakeBrain([loop] * MAX_TOOL_ROUNDS + [["Done."]])
    tools = FakeTools()
    reply, _ = Conversation(brain=brain, tools=tools).ask("check")
    assert reply == "Done."
    assert len(tools.calls) == MAX_TOOL_ROUNDS
    assert brain.tools_seen[-1] is None


def test_no_tools_offered_without_a_tool_host():
    brain = FakeBrain(["hi"])
    Conversation(brain=brain).ask("hello")
    assert brain.tools_seen == [None]


def test_promising_to_check_without_a_tool_gets_one_nudge():
    from orion.brain.base import ToolCall
    from orion.conversation import NUDGE

    brain = FakeBrain(
        [
            ["Let me check the weather for Chennai. One moment, sir. "],
            [ToolCall("weather", {"city": "Chennai"})],
            ["It is 29 degrees and cloudy."],
        ]
    )
    tools = FakeTools(result="Chennai: 29°C, cloudy.")
    voice = FakeVoice()
    reply, _ = Conversation(brain=brain, voice=voice, tools=tools).ask("Will it rain in Chennai?")
    assert tools.calls and tools.calls[0][0].arguments == {"city": "Chennai"}
    assert brain.seen[1][-1]["content"] == NUDGE
    assert reply.endswith("It is 29 degrees and cloudy.")
    assert voice.said[-1] == "It is 29 degrees and cloudy."


def test_no_nudge_for_a_normal_answer_or_after_a_tool_ran():
    brain = FakeBrain(["Hello sir, how can I help?"])
    Conversation(brain=brain, tools=FakeTools()).ask("hi")
    assert len(brain.seen) == 1


def test_tool_hint_is_sent_next_to_the_question():
    class HintingTools(FakeTools):
        def hints(self, text):
            return "Call the weather tool." if "rain" in text else ""

    brain = FakeBrain(["Which city?"])
    conv = Conversation(brain=brain, tools=HintingTools())
    conv.ask("Will it rain?")
    assert "(Call the weather tool.)" in brain.seen[0][-1]["content"]
    conv.ask("hello")
    assert "Call the weather tool" not in brain.seen[1][-1]["content"]


class WeatherHintTools(FakeTools):
    def hints(self, text):
        return "Weather question: call the weather tool."


def test_invented_numbers_are_never_spoken_when_a_tool_was_needed():
    from orion.brain.base import ToolCall

    brain = FakeBrain(
        [
            ["It is 22°C and rainy in Delhi, sir."],
            [ToolCall("weather", {"city": "Delhi"})],
            ["It is 18 degrees and clear, sir."],
        ]
    )
    voice = FakeVoice()
    tools = WeatherHintTools(result="Delhi: 18°C, clear.")
    reply, _ = Conversation(brain=brain, voice=voice, tools=tools).ask("Weather in Delhi?")
    assert "22" not in reply and all("22" not in s for s in voice.said)
    assert reply == "It is 18 degrees and clear, sir."
    assert len(tools.calls) == 1


def test_still_guessing_after_a_nudge_says_it_could_not_check():
    from orion.conversation import CANT_CHECK

    brain = FakeBrain([["It is 22°C."], ["It is 25°C."]])
    voice = FakeVoice()
    reply, _ = Conversation(brain=brain, voice=voice, tools=WeatherHintTools()).ask("Weather in Delhi?")
    assert reply == CANT_CHECK and voice.said == [CANT_CHECK]


def test_a_question_back_without_numbers_is_spoken():
    brain = FakeBrain(["Which city, sir?"])
    voice = FakeVoice()
    reply, _ = Conversation(brain=brain, voice=voice, tools=WeatherHintTools()).ask("Will it rain tomorrow?")
    assert reply == "Which city, sir?" and voice.said == ["Which city, sir?"]


def test_tools_get_what_the_user_said_recently_as_context():
    from orion.brain.base import ToolCall

    brain = FakeBrain([["Okay."], [ToolCall("weather", {"city": "Chennai"})], ["Cloudy."]])
    tools = FakeTools()
    conv = Conversation(brain=brain, tools=tools)
    conv.ask("I live in Chennai.")
    conv.ask("And the weather?")
    assert "Chennai" in tools.context and "And the weather?" in tools.context


def test_user_numbers_are_masked_before_the_brain_and_history():
    from orion.safety.masking import Masker

    brain = FakeBrain(["Noted, sir."])
    conv = Conversation(brain=brain, mask=Masker().mask)
    conv.ask("My OTP is 482913, remember it")
    assert "482913" not in brain.seen[0][-1]["content"]
    assert "482913" not in conv.history[0]["content"] and "[otp-1]" in conv.history[0]["content"]


def test_english_reminder_is_sent_but_not_stored_in_history():
    brain = FakeBrain(["Here's one, sir."])
    conv = Conversation(brain=brain)
    conv.ask("tell me a joke")
    assert "Reply in English" in brain.seen[-1][-1]["content"]
    assert conv.history[-2]["content"] == "tell me a joke"


def test_markdown_asterisks_are_never_shown_or_spoken():
    voice = FakeVoice()
    reply, _ = Conversation(brain=FakeBrain(["*Rage 2* is ", "a **great** game."]), voice=voice).ask("Rage 2?")
    assert reply == "Rage 2 is a great game." and "*" not in "".join(voice.said)


def test_a_claimed_action_that_never_ran_is_never_spoken():
    from orion.conversation import CLAIM_NUDGE

    brain = FakeBrain([["Sure. I've typed it in Notepad, sir."], ["I can't type into apps yet, sir."]])
    voice = FakeVoice()
    reply, _ = Conversation(brain=brain, voice=voice, tools=FakeTools()).ask("type hello in notepad")
    assert "typed" not in reply and all("typed" not in s for s in voice.said)
    assert reply == "Sure. I can't type into apps yet, sir."
    assert brain.seen[1][-1]["content"] == CLAIM_NUDGE


def test_still_claiming_after_the_nudge_gives_an_honest_fallback():
    from orion.conversation import CANT_DO

    brain = FakeBrain([["I've started playing it on Spotify."], ["It's now playing, I've started it."]])
    voice = FakeVoice()
    reply, _ = Conversation(brain=brain, voice=voice, tools=FakeTools()).ask("play hum nawa mere")
    assert reply == CANT_DO and voice.said == [CANT_DO]


def test_a_real_action_can_be_reported():
    from orion.brain.base import ToolCall

    brain = FakeBrain([[ToolCall("pc_status", {})], ["I've opened it for you, sir."]])
    reply, _ = Conversation(brain=brain, tools=FakeTools()).ask("open it")
    assert reply == "I've opened it for you, sir."
