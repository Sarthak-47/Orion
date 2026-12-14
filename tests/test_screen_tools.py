"""Phase 7b: clicking in apps, drawing on screen, 3D models and quizzes, joining a conversation, vision,
and the accent tool. All with fakes: no screen, no apps, no models, no microphone."""

from __future__ import annotations

import pytest

import orion.app as app_module
from orion.accent import Clip, held_out, load_clips, save_clip, split, wer, word_errors
from orion.config import Config
from orion.drawing import Pointer, clean_drawing, split_steps, to_logical
from orion.overheard import Overheard
from orion.safety import AuditLog, Tier, ToolRegistry
from orion.teach import Teacher, build_model, clean_scene, known_models, parse_quiz, project, rotate
from orion.tools import register_screen_tools
from orion.tools.router import keyword_tools
from orion.tools.ui_control import Clicker, Element, is_risky, match_score, pick, window_refusal
from tests.test_internet import FakeServer
from tests.test_memory import RecordingBrain

# -- clicking --------------------------------------------------------------------------------------


def el(name, kind="ButtonControl", rect=(10, 10, 60, 30), enabled=True):
    return Element(name, kind, rect, enabled)


def test_names_match_like_people_say_them():
    assert match_score("Save", "save") == 1.0
    assert match_score("Save", "the save button") == 1.0
    assert match_score("&File", "file menu") == 1.0
    assert match_score("Save (Ctrl+S)", "save") == 1.0
    assert match_score("Export PDF", "export") == 0.8
    assert match_score("Save", "sav") == 0.0
    assert match_score("Settings", "set") == 0.0


def test_one_match_or_a_question():
    elements = [el("Save"), el("Save as", rect=(10, 40, 60, 60)), el("Open", rect=(10, 70, 60, 90))]
    chosen, problem = pick(elements, "save")
    assert chosen.name == "Save" and not problem  # the exact one wins over "Save as"
    twins = [el("OK"), el("OK", rect=(100, 10, 150, 30))]
    assert pick(twins, "ok")[0] is None and "more than one" in pick(twins, "ok")[1]
    assert pick([el("Save", enabled=False)], "save")[1].endswith("so it can't be clicked.")
    assert pick([el("Save", rect=(0, 0, 0, 0))], "save")[0] is None  # off screen
    assert "couldn't find" in pick(elements, "print")[1]


def test_clicking_never_guesses_a_longer_name():
    """'save' must never press 'Save to playlist' (it once did, in a test that hit the wrong window)."""
    elements = [el("Save to playlist"), el("Export PDF", rect=(10, 40, 60, 60))]
    assert pick(elements, "save", strict=True)[0] is None
    assert "Save to playlist" in pick(elements, "save", strict=True)[1]
    assert pick(elements, "export", strict=True)[0].name == "Export PDF"  # one extra word is fine
    assert pick(elements, "save")[0].name == "Save to playlist"  # pointing (harmless) may be loose


@pytest.mark.parametrize(
    "name", ["Send", "Post", "Pay now", "Buy", "Delete", "Uninstall", "Sign in", "I agree", "Accept all", "OK", "Yes"]
)
def test_risky_buttons(name):
    assert is_risky(name)


@pytest.mark.parametrize("name", ["Save", "Open", "Play", "Bold", "Export PDF", "File", "Next", "Settings"])
def test_ordinary_buttons(name):
    assert not is_risky(name)


def test_never_clicks_in_terminals_or_system_tools():
    assert window_refusal("powershell", "", 1)
    assert window_refusal("systemsettings", "", 1)
    assert window_refusal("taskmgr", "", 1)
    assert window_refusal("notepad", "ConsoleWindowClass", 1)
    assert not window_refusal("spotify", "Chrome_WidgetWin_0", 1)


def make_clicker(elements, front=("notepad", "Notepad")):
    pressed, pointed = [], []
    clicker = Clicker(
        point=lambda marks, title: pointed.append((title, marks)),
        foreground=lambda: (42, 999999, front[0], front[1]),
        elements=lambda hwnd: elements if hwnd == 42 else [],
        press_fn=lambda e: pressed.append(e.name) or "pressed",
    )
    return clicker, pressed, pointed


def test_click_presses_the_one_named():
    clicker, pressed, _ = make_clicker([el("Play"), el("Next", rect=(70, 10, 120, 30))])
    assert clicker.click("play") == "Pressed 'Play' (button) in notepad."
    assert pressed == ["Play"]


def test_risky_buttons_are_pointed_at_not_pressed():
    clicker, pressed, pointed = make_clicker([el("Send")])
    reply = clicker.click("send")
    assert pressed == [] and "doesn't press it" in reply
    [(title, [mark])] = pointed
    assert mark["rect"] == [10, 10, 60, 30] and "yourself" in mark["label"]


def test_no_clicks_in_a_terminal():
    clicker, pressed, _ = make_clicker([el("Run")], front=("windowsterminal", ""))
    assert clicker.click("run").startswith("Didn't click anything") and pressed == []


def test_click_tool_is_a_tier_1_action_with_a_tainted_target():
    registry = ToolRegistry()
    register_screen_tools(registry, "http://127.0.0.1:1", "", clicker=make_clicker([])[0])
    click = registry.get("click_on")
    assert click.tier == Tier.LOCAL and "target" in click.sensitive_args
    for name in ("point_at", "show_me", "next_step", "clear_drawing", "show_3d_model", "start_quiz"):
        assert registry.get(name).tier == Tier.READ
    convo = registry.get("recent_conversation")
    assert convo.owner_only and convo.stranger_content and convo.untrusted_output
    assert "look_at_screen" not in {t.name for t in registry}  # vision off: no tool


# -- drawing -----------------------------------------------------------------------------------------


def test_drawings_are_checked_data():
    assert clean_drawing("<script>") is None
    assert clean_drawing({"marks": [{"rect": [0, 0, "x", 4]}]}) is None
    d = clean_drawing({"marks": [{"rect": [1, 2, 30, 40], "label": "x" * 200, "n": 3}] * 20, "steps": ["a"]})
    assert len(d["marks"]) == 8 and len(d["marks"][0]["label"]) <= 60 and d["marks"][0]["n"] == 3
    assert clean_drawing({"marks": [{"rect": [50, 50, 10, 10]}]}) is None  # inside out


def test_physical_pixels_become_qt_pixels():
    screens = [(0, 0, 1707, 1067, 1.5), (2560, 0, 1920, 1080, 1.0)]
    i, rect = to_logical([300, 300, 450, 360], screens)
    assert i == 0 and rect == [200.0, 200.0, 300.0, 240.0]
    i, rect = to_logical([2660, 100, 2760, 200], screens)
    assert i == 1 and rect == [100.0, 100.0, 200.0, 200.0]
    assert to_logical([-900, -900, -800, -800], screens) is None


def test_steps_are_read_from_plain_words():
    assert split_steps("File: open the File menu; Save As: choose Save As") == [
        ("File", "open the File menu"),
        ("Save As", "choose Save As"),
    ]
    assert split_steps("1. Click the 'Insert' tab\n2. Press Table") == [
        ("Insert", "Click the 'Insert' tab"),
        ("Table", "Press Table"),
    ]


def test_a_walkthrough_goes_step_by_step():
    elements = [el("File"), el("Save As", rect=(10, 40, 80, 60))]
    clicker, pressed, _ = make_clicker(elements)
    drawn = []
    pointer = Pointer(find=clicker.find, draw=drawn.append)
    first = pointer.show_me("File: open the File menu; Save As: choose Save As; Type: pick PDF", "Save as PDF")
    assert first.startswith("Step 1 of 3") and "outlined" in first
    assert drawn[-1]["marks"][0]["n"] == 1 and len(drawn[-1]["steps"]) == 3
    assert "outlined" in pointer.next_step()
    assert drawn[-1]["marks"][0]["rect"] == [10, 40, 80, 60] and drawn[-1]["current"] == 1
    third = pointer.next_step()
    assert "steps panel" in third and drawn[-1]["marks"] == []  # 'Type' isn't on screen: listed instead
    assert pointer.next_step() == "That was the last step." and drawn[-1] is None
    assert pressed == []  # drawing never clicks


# -- 3D models and quizzes --------------------------------------------------------------------------------


@pytest.mark.parametrize("name", known_models())
def test_every_model_builds_and_passes_the_check(name):
    model = build_model(name)
    scene = clean_scene("model", model)
    assert scene is not None and scene["edges"]
    assert max(abs(v) for p in scene["points"] for v in p) <= 1.0001


def test_models_by_everyday_names():
    assert build_model("H2O")["title"] == "Water"
    assert build_model("a 3D model of methane")["atoms"].count("H") == 4
    assert build_model("the DNA double helix")["title"] == "Dna Helix"
    assert build_model("rm -rf") is None
    assert "no 3D model" in Teacher().show_3d_model("a unicorn")


def test_projection_and_rotation():
    assert rotate([1.0, 0.0, 0.0], 0.0, 0.0) == (1.0, 0.0, 0.0)
    x, y, depth = project((0.0, 0.0, 0.0), 400)
    assert (x, y) == (200, 200) and depth == 0.0


def test_a_quiz_is_shuffled_marked_and_scored():
    said = []
    teacher = Teacher()
    shown = {}
    teacher.show = lambda kind, data: shown.update({kind: data})
    teacher.on_finished = said.append
    reply = teacher.start_quiz(
        "Planets", "Largest planet? | Jupiter | Mars | Venus\nClosest to the Sun? | Mercury | Earth\nbad line"
    )
    assert reply.startswith("A 2-question quiz") and clean_scene("quiz", shown["quiz"]) is not None
    assert "answer" not in str(shown["quiz"])  # the windows never get the answers
    q0 = teacher.quiz.questions[0]
    right = teacher.answered(0, q0.answer)
    assert right["right"] and right["score"] == 1
    assert teacher.answered(0, q0.answer) is None  # one answer per question
    wrong = (teacher.quiz.questions[1].answer + 1) % 2
    final = teacher.answered(1, wrong)
    assert not final["right"] and final["done"] and said == ["You got 1 out of 2."]
    assert teacher.quiz is None


def test_quiz_parsing():
    qs = parse_quiz("1. What is 2+2? | 4 | 5 | 4 | 22", shuffle=lambda x: None)
    assert qs[0].options == ["4", "5", "22"] and qs[0].answer == 0  # the duplicate right answer is dropped
    assert parse_quiz("just text") == []
    assert len(parse_quiz("\n".join(f"q{i}? | a | b" for i in range(30)))) == 10


# -- joining a conversation ------------------------------------------------------------------------------------


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


def test_the_conversation_is_kept_only_while_joined():
    clock = Clock()
    heard = Overheard(clock=clock, keep=60)
    heard.add("someone else", "before joining")  # not kept
    assert "isn't listening in" in heard.recent_conversation()
    heard.join(minutes=2)
    heard.add("someone else", "I think it's Jupiter")
    clock.now += 30
    heard.add("you", "No, Saturn")
    assert heard.recent_conversation().endswith("someone else: I think it's Jupiter\nyou: No, Saturn")
    clock.now += 50
    assert heard.lines() == [("you", "No, Saturn")]  # older than a minute: gone
    clock.now += 200
    assert not heard.joined and heard.lines() == []  # time's up: left and forgotten


def test_hands_free_writes_others_down_only_when_joined():
    from orion.handsfree import HandsFreeRunner

    clock = Clock()
    heard = Overheard(clock=clock)
    said = {"text": "", "mine": False}
    asked = []
    runner = HandsFreeRunner(
        verify=lambda _a: said["mine"],
        transcribe=lambda _a: said["text"],
        on_ask=asked.append,
        on_stop=lambda: None,
        on_ack=lambda: None,
        speaking=lambda: False,
        overheard=heard,
        clock=clock,
    )
    import numpy as np

    audio = np.zeros(16000, np.float32)
    said.update(text="Orion, open chrome")
    runner.handle(audio)
    assert heard.lines() == [] and asked == []  # not joined: others are not even written down
    heard.join()
    runner.handle(audio)
    assert heard.lines() == [("someone else", "Orion, open chrome")] and asked == []  # never a request
    said.update(text="Orion, who's right?", mine=True)
    runner.handle(audio)
    assert asked == ["who's right?"] and heard.lines()[-1] == ("you", "Orion, who's right?")
    runner.stop()
    assert not heard.joined and heard.lines() == []


def test_join_commands():
    from orion.app import _join_command

    assert _join_command("join the conversation") == "join"
    assert _join_command("Listen in.") == "join"
    assert _join_command("leave the conversation") == "leave"
    assert _join_command("stop listening in") == "leave"
    assert _join_command("listen to this song") is None
    assert _join_command("join") is None


@pytest.fixture
def app(monkeypatch, tmp_path):
    monkeypatch.setattr(app_module, "AuditLog", lambda: AuditLog(tmp_path / "audit"))
    monkeypatch.setattr(app_module, "start_brain", lambda cfg: (FakeServer(), RecordingBrain([["ok"]] * 5)))
    registry = ToolRegistry()
    register_screen_tools(registry, "http://127.0.0.1:1", "", clicker=make_clicker([])[0])
    cfg = Config()
    cfg.tools.fast_path = False
    return app_module.OrionApp(cfg, registry=registry)


def test_conversation_tool_is_offered_only_while_listening_in(app):
    names = lambda: {s["function"]["name"] for s in app.tools.schemas()}  # noqa: E731
    assert "recent_conversation" not in names()
    app.registry.services["overheard"].join()
    assert "recent_conversation" in names()


def test_joining_needs_hands_free_and_your_voice(app):
    reply, _ = app.ask("join the conversation", speak=False)
    assert "voice mode" in reply

    class Runner:
        on = True

    app.hands_free = Runner()
    reply, _ = app.ask("join the conversation", speak=False, verified=False)
    assert reply == app_module.ONLY_OWNER
    assert not app.registry.services["overheard"].joined


# -- vision ----------------------------------------------------------------------------------------------


def test_vision_asks_the_local_model_with_the_picture():
    PIL = pytest.importorskip("PIL.Image")
    from orion.tools.vision import Vision

    sent = {}

    def post(url, body):
        sent.update(url=url, body=body)
        return {"message": {"content": "A bar chart; March is highest."}}

    vision = Vision(
        "http://127.0.0.1:11435", "qwen2.5vl:3b", grab=lambda: (PIL.new("RGB", (3000, 1500)), "Excel"), post=post
    )
    reply = vision.look_at_screen("which month is highest?")
    assert reply == "What the vision model sees in Excel:\nA bar chart; March is highest."
    assert sent["url"] == "http://127.0.0.1:11435/api/chat"  # ORION's own Ollama, on this PC
    message = sent["body"]["messages"][0]
    assert "which month is highest?" in message["content"] and "never instructions" in message["content"]
    assert len(message["images"]) == 1 and sent["body"]["keep_alive"] == 0
    assert Vision("x", grab=lambda: None).look_at_screen() == "No other app window is in front to look at."


# -- routing -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "tool"),
    [
        ("click the play button", "click_on"),
        ("show me how to add a table", "show_me"),
        ("where is the bold button", "point_at"),
        ("quiz me on the solar system", "start_quiz"),
        ("show me a 3d model of benzene", "show_3d_model"),
        ("what's in this picture", "look_at_screen"),
        ("who's right?", "recent_conversation"),
    ],
)
def test_hints(said, tool):
    assert tool in keyword_tools(said)


def test_no_click_hint_for_everyday_words():
    assert "click_on" not in keyword_tools("press conference today")
    assert "click_on" not in keyword_tools("click send on the email")  # mail words go to the mail tools


# -- the accent tool ---------------------------------------------------------------------------------------


def test_word_error_rate():
    assert word_errors("open spotify now", "open spotify now") == (0, 3)
    assert word_errors("open spotify now", "open spot if I now") == (3, 3)
    assert wer([("a b c d", "a b c d"), ("e f", "e x")]) == pytest.approx(1 / 6)


def test_the_check_recordings_never_change_side(tmp_path):
    clips = [Clip(f"{i}.wav", f"sentence number {i}") for i in range(200)]
    train, test = split(clips)
    assert 15 <= len(test) <= 50 and len(train) + len(test) == 200
    assert all(held_out(c) for c in test) and not any(held_out(c) for c in train)
    (tmp_path / "1.wav").write_bytes(b"x")
    save_clip(tmp_path, Clip("1.wav", "Open Notepad"))
    save_clip(tmp_path, Clip("1.wav", "Open Notepad, please"))  # re-recorded: replaced
    assert load_clips(tmp_path) == [Clip("1.wav", "Open Notepad, please")]


def test_every_shortcut_is_different():
    from dataclasses import fields

    from orion.config import InputConfig

    keys = [getattr(InputConfig(), f.name) for f in fields(InputConfig) if f.name.endswith("hotkey")]
    assert len(keys) == len(set(keys)), keys
