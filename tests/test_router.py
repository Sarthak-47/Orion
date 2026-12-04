import pytest

from orion.tools.router import PROMISE, tool_hints

ALL = {"weather", "pc_status", "running_apps", "read_file", "list_folder", "calculate", "read_screen"}


@pytest.mark.parametrize(
    "text, tool",
    [
        ("Will there be rain tomorrow in Chennai?", "weather"),
        ("Do I need an umbrella in Mumbai today?", "weather"),
        ("How's my battery?", "pc_status"),
        ("How much disk space is left?", "pc_status"),
        ("Which apps are open?", "running_apps"),
        ("What's in my Downloads folder?", "read_file"),
        ("What is 18% of 2450?", "calculate"),
        ("what is 12 times 12", "calculate"),
        ("What's on my screen?", "read_screen"),
        ("explain this error", "read_screen"),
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


def test_only_fact_questions_hold_back_answers():
    from orion.tools.router import needs_lookup

    assert needs_lookup("Will it rain in Pune?", ALL)
    assert needs_lookup("How's my battery?", ALL)
    assert not needs_lookup("Send an email to my boss saying I quit.", ALL | {"open_app", "close_app"})
    assert not needs_lookup("Open spotify", ALL | {"open_app"})
    assert not needs_lookup("Remind me to call mom", ALL | {"set_reminder"})


@pytest.mark.parametrize(
    "text",
    [
        "I've typed it in Notepad.",
        "I have opened Chrome for you.",
        "I'm now playing Hamnawa Mere.",
        "Spotify is now playing.",
    ],
)
def test_action_claims_are_spotted(text):
    from orion.tools.router import CLAIM

    assert CLAIM.search(text)


@pytest.mark.parametrize("text", ["I can open Chrome if you like.", "I've been well, thanks.", "Shall I set a timer?"])
def test_offers_and_small_talk_are_not_claims(text):
    from orion.tools.router import CLAIM

    assert not CLAIM.search(text)


def test_volume_questions_must_be_looked_up():
    from orion.tools.router import needs_lookup

    assert needs_lookup("What is the volume at right now?", ALL | {"volume_status"})
