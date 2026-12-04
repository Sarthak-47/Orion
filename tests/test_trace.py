"""The "What ORION sees" trace: what was recorded, and how it reads."""

from orion.brain.base import ToolCall
from orion.conversation import Conversation, Timing, Trace
from orion.safety.masking import Masker
from orion.trace_view import format_trace
from tests.test_conversation import FakeBrain, FakeTools


def test_a_request_is_traced_with_tools_calls_and_masking():
    brain = FakeBrain([[ToolCall("pc_status", {})], ["Battery is at 95 percent, sir."]])
    traces = []
    conv = Conversation(brain=brain, tools=FakeTools(), mask=Masker().mask, on_trace=traces.append)
    conv.ask("my number is 9876543210, how's my battery?")
    t = conv.last_trace
    assert traces == [t]
    assert t.question == "my number is [phone-1], how's my battery?"
    assert t.tools_offered == ["pc_status"]
    assert t.tool_calls == [("pc_status", {}, "Battery 95%, plugged in.")]
    assert t.reply == "Battery is at 95 percent, sir."
    assert [m["role"] for m in t.messages] == ["system", "user", "assistant", "tool"]
    text = format_trace(t)
    assert "9876543210" not in text
    assert "TOOLS OFFERED (1): pc_status" in text and "pc_status({})" in text
    assert "--- ASSISTANT  -> asks for: pc_status" in text


def test_nudges_are_counted():
    brain = FakeBrain([["Let me check that. One moment."], [ToolCall("pc_status", {})], ["95 percent."]])
    conv = Conversation(brain=brain, tools=FakeTools())
    conv.ask("battery?")
    assert conv.last_trace.nudges == 1
    assert "NUDGES" in format_trace(conv.last_trace)


def test_fast_path_and_empty_traces_read_plainly():
    assert "Nothing yet" in format_trace(None)
    t = Trace(question="volume up", reply="Volume up, sir.", fast_path="volume_up", timing=Timing(0.004, 0.2, 0.004))
    text = format_trace(t)
    assert "FAST PATH: ran 'volume_up'" in text and "TIME TO FIRST AUDIO: 0.20 s" in text


def test_long_system_prompt_is_shortened():
    t = Trace(question="hi", messages=[{"role": "system", "content": "x" * 5000}], reply="hello")
    assert "more characters]" in format_trace(t)
