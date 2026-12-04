import pytest

from orion.tools.router import PROMISE, tool_hints

ALL = {"weather", "pc_status", "running_apps", "read_file", "list_folder", "calculate"}


@pytest.mark.parametrize(
    "text, tool",
    [
        ("Will there be rain tomorrow in Chennai?", "weather"),
        ("दिल्ली में मौसम कैसा है", "weather"),
        ("Mumbai ka mausam batao", "weather"),
        ("How's my battery?", "pc_status"),
        ("How much disk space is left?", "pc_status"),
        ("Which apps are open?", "running_apps"),
        ("What's in my Downloads folder?", "read_file"),
        ("What is 18% of 2450?", "calculate"),
        ("what is 12 times 12", "calculate"),
    ],
)
def test_questions_get_the_right_tool_hint(text, tool):
    assert tool in tool_hints(text, ALL)


def test_no_hint_for_small_talk_or_unavailable_tools():
    assert tool_hints("Tell me a joke", ALL) == ""
    assert tool_hints("Will it rain in Pune?", ALL - {"weather"}) == ""


@pytest.mark.parametrize(
    "text",
    [
        "Let me check the weather for Chennai. One moment, sir.",
        "I'm looking up the forecast.",
        "I'll check that for you.",
    ],
)
def test_promises_are_spotted(text):
    assert PROMISE.search(text)


def test_ordinary_answers_are_not_promises():
    assert not PROMISE.search("It is 29 degrees and cloudy in Chennai, sir.")


def test_hindi_promises_are_spotted():
    assert PROMISE.search("दिल्ली में मौसम चेक कर रहा हूँ, सर। एक क्षण, कृपया।")
    assert PROMISE.search("Ek minute sir, check kar raha hoon")
