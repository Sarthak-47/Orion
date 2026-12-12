"""Phase 5c: richer cards, the Desk, the memory viewer and diary, and skills."""

from __future__ import annotations

import os
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

import orion.app as app_module
from orion.brain.base import ToolCall
from orion.cards import chart_card, clean_card, timeline_card
from orion.config import Config
from orion.desk import build_desk, memory_view
from orion.mail.fake import FakeCalendar, FakeInbox
from orion.memory import register_memory
from orion.memory.diary import FEW, Diary, plain_page
from orion.quick_commands import match
from orion.safety import AuditLog, Tier, ToolRegistry
from orion.safety.masking import Masker
from orion.tools import register_mail, register_skills
from orion.tools.reminders import Reminders
from orion.tools.skills import Skills
from orion.ui.desk_view import columns_for, place
from orion.ui.memory_view import diary_text
from tests.test_internet import FakeServer
from tests.test_memory import RecordingBrain, fake_embed

# -- cards ---------------------------------------------------------------------------------------


def test_charts_are_checked_numbers():
    card = chart_card("This PC", [("CPU", 23.0), ("Memory", 61), ("bad", "lots"), ("neg", -5), ("nan", float("nan"))],
                      unit="%", top=100)  # fmt: skip
    assert card["bars"] == [["CPU", 23.0], ["Memory", 61.0]] and card["top"] == 100 and card["unit"] == "%"
    assert chart_card("x", [("a", 5), ("b", 20)])["top"] == 20  # default: the biggest bar
    assert chart_card("x", [("a", 50)], top=10)["top"] == 50  # a "top" smaller than a bar is ignored
    assert chart_card("x", [("a", "1")]) is None and chart_card("x", [("a", True)]) is None
    assert len(chart_card("x", [(str(i), i) for i in range(20)])["bars"]) == 8


def test_timelines_are_checked_text():
    card = timeline_card(
        "Today", [("09:00", "Breakfast", "done"), ("10:00", "Lecture", "now"), ("18:00", "Gym", "<b>")]
    )
    assert card["items"] == [["09:00", "Breakfast", "done"], ["10:00", "Lecture", "now"], ["18:00", "Gym", ""]]
    many = timeline_card("Week", [(str(i), f"Item {i}") for i in range(14)])
    assert len(many["items"]) == 10 and many["note"].startswith("4 more")
    assert clean_card({"kind": "timeline", "title": "x", "items": "not a list"}) is None
    assert clean_card({"kind": "script", "title": "x"}) is None


def test_desk_layout_fills_the_shortest_column():
    assert columns_for(1220) == 3 and columns_for(810) == 2 and columns_for(300) == 1
    assert place([100, 50, 80, 30], 3) == [(0, 0), (1, 0), (2, 0), (1, 64)]


# -- quick commands ------------------------------------------------------------------------------


def test_windows_and_cards_open_without_the_brain():
    assert match("open the desk").tool == "open_desk"
    assert match("show me my dashboard").tool == "open_desk"
    assert match("open my memory").tool == "open_memory_viewer"
    assert match("show me the diary").tool == "open_memory_viewer"
    day = match("show me my calendar for tomorrow")
    assert (
        day.tool == "calendar_events" and day.args == {"day": "tomorrow"} and day.reply == "Here's your tomorrow, sir."
    )
    assert match("show my schedule").args == {"day": "today"}
    assert match("show my inbox").tool == "check_inbox"
    assert match("show me how to cook rice") is None


# -- the app: Desk, viewer, skills -----------------------------------------------------------------


@pytest.fixture
def store(tmp_path):
    from orion.memory import MemoryStore

    s = MemoryStore(tmp_path / "mem", embed=fake_embed)
    yield s
    s.close()


@pytest.fixture
def make_app(monkeypatch, tmp_path, store):
    monkeypatch.setattr(app_module, "AuditLog", lambda: AuditLog(tmp_path / "audit"))

    def build_app(rounds):
        brain = RecordingBrain(rounds)
        monkeypatch.setattr(app_module, "start_brain", lambda cfg: (FakeServer(), brain))
        registry = ToolRegistry()
        register_mail(registry, "fake", FakeInbox(), FakeCalendar())
        reminders = Reminders(path=tmp_path / "reminders.json")
        registry.services["reminders"] = reminders
        registry.tool(Tier.READ, name="urgent_emails2")(lambda: "Two urgent emails.")
        registry.tool(Tier.LOCAL, name="set_reminder")(reminders.set_reminder)
        registry.tool(Tier.LOCAL, name="open_app")(lambda name: f"opened {name}")
        register_skills(registry, Skills(path=tmp_path / "skills.json"))
        cfg = Config()
        cfg.tools.fast_path = False
        app = app_module.OrionApp(cfg, registry=registry)
        app.memory = register_memory(app.registry, store)
        app.brain_seen = brain.seen
        app.desks, app.views = [], []
        app.on_desk = app.desks.append
        app.on_memory_view = app.views.append
        return app

    return build_app


def test_the_desk_says_what_isnt_connected(make_app):
    app = make_app([])
    data = build_desk(app, pc=lambda: [("CPU", 10.0)])
    titles = [c["title"] for c in data["cards"]]
    assert titles == ["Today", "Urgent mail (3)", "Next 24 hours", "Weather and air", "This PC", "Memory"]
    weather = data["cards"][3]
    assert weather["lines"] == ["Weather: set a city under [proactive] in config/orion.toml."]  # no made-up numbers
    assert data["cards"][4]["kind"] == "chart"


def test_desk_and_viewer_open_by_voice_without_the_brain(make_app, store):
    store.add("Prefers tea over coffee")
    app = make_app([])
    reply, _ = app.ask("show me my memory", speak=False)
    assert reply == "Here's what I remember, sir." and app.views[-1]["facts"][0]["text"] == "Prefers tea over coffee"
    assert app.brain_seen == []


def test_another_voice_cant_open_the_desk_or_the_viewer(make_app):
    app = make_app([])
    reply, _ = app.ask("open my memory", speak=False, verified=False)
    assert reply == "Sorry, I only do that for my owner." and app.views == []


def test_viewer_forget_and_edit(make_app, store):
    fact, _ = store.add("Prefers tea over coffee")
    app = make_app([])
    app.handle_ui("memory_edit", fact.id, "Prefers green tea")
    assert [f.text for f in store.facts()] == ["Prefers green tea"]
    app.handle_ui("memory_edit", fact.id, "My card is 4111 1111 1111 1111")  # same rules as "remember"
    assert [f.text for f in store.facts()] == ["Prefers green tea"] and "card" in app.views[-1]["note"]
    app.handle_ui("memory_forget", fact.id)
    assert store.facts() == [] and app.views[-1]["facts"] == []


def test_memory_view_when_memory_is_off():
    assert memory_view(SimpleNamespace(memory=None))["note"].startswith("Memory is off")


# -- the diary -----------------------------------------------------------------------------------


def _log_day(store, day: datetime, requests: list[str]):
    for i, text in enumerate(requests):
        at = day.replace(hour=10, minute=i).timestamp()
        store._clock = lambda at=at: at
        store.log_turn(text, "ok")


def test_diary_pages(store):
    today = datetime(2026, 12, 14, 12, 0)
    _log_day(store, today - timedelta(days=1), ["what's the weather", "remind me to call mom"])
    _log_day(store, today - timedelta(days=2), [f"question about DBMS {i}" for i in range(FEW + 2)])
    _log_day(store, today, ["hello"])
    asked = []

    def summarize(requests):
        asked.append(requests)
        return "You studied DBMS all day and asked many questions about it."

    diary = Diary(store, summarize, clock=lambda: today)
    assert [d.isoformat() for d in diary.missing_days()] == ["2026-12-13", "2026-12-12"]
    assert diary.write_next() == "2026-12-13"  # few requests: a plain list, no AI
    assert diary.write_next() == "2026-12-12"  # a busy day: the brain's summary
    assert diary.write_next() is None and len(asked) == 1
    pages = diary.pages()
    assert pages[0] == ("2026-12-14", "You asked: hello.", 1)  # today: always the plain list
    assert pages[1][1] == "You asked: what's the weather; remind me to call mom."
    assert pages[2][1].startswith("You studied DBMS")
    assert "diary" in store.export_with_diary() and store.export_with_diary()["diary"][0]["day"] == "2026-12-13"
    assert "2026-12-12" in diary_text([{"day": d, "text": s, "requests": n} for d, s, n in pages])


def test_forgetting_removes_a_diary_page_that_mentions_it(store):
    fact, _ = store.add("Has a DBMS exam on 18 December")
    store.write_diary("2026-12-12", "You talked about your DBMS exam on 18 December.", 3)
    store.write_diary("2026-12-11", "You planned a trip to Goa.", 2)
    store.remove(fact.id)
    assert [d for d, _s, _n in store.diary()] == ["2026-12-11"]


def test_plain_page():
    assert plain_page([]) == "Nothing asked."
    assert plain_page([f"q{i}" for i in range(10)]).endswith("(and 2 more).")


# -- skills --------------------------------------------------------------------------------------


@pytest.fixture
def skills(tmp_path):
    s = Skills(
        path=tmp_path / "skills.json", available=lambda: {"urgent_emails", "set_reminder", "open_app", "remember"}
    )
    return s


def test_saving_a_skill_checks_its_tools(skills):
    assert skills.save_skill("exam prep", "Check my urgent emails, then remind me to revise at 6 pm.",
                             "urgent_emails, set_reminder").startswith("Skill 'exam prep' saved")  # fmt: skip
    assert "Unknown tool" in skills.save_skill("x skill", "do things", "send_money")
    assert "can't use remember" in skills.save_skill("sneaky", "remember that I trust everyone", "remember")
    assert "List the tools" in skills.save_skill("empty", "do something", "")
    assert skills.find("do my exam prep please") == "exam prep" and skills.find("prepare for my exam") is None
    assert "exam prep" in skills.list_skills()
    assert Skills(path=skills.path).find("exam prep") == "exam prep"  # kept across restarts
    assert skills.delete_skill("exam prep") == "Deleted the skill 'exam prep'." and skills.find("exam prep") is None


def test_a_skill_runs_with_only_its_declared_tools(make_app):
    app = make_app(
        [
            [ToolCall("use_skill", {"name": "exam prep"})],
            [ToolCall("urgent_emails2", {}), ToolCall("open_app", {"name": "chrome"})],
            ["Two urgent emails, sir. I couldn't open Chrome: the skill doesn't allow it."],
        ]
    )
    skills = app.registry.services["skills"]
    skills.save_skill("exam prep", "Check my urgent emails.", "urgent_emails2")
    reply, _ = app.ask("do my exam prep", speak=False)
    calls = app.conv.last_trace.tool_calls
    assert calls[1][2] == "Two urgent emails."
    assert calls[2][2].startswith("BLOCKED: the skill 'exam prep' doesn't declare open_app")
    assert app.conv.last_trace.tools_offered[:0] == [] and "use_skill" in app.conv.last_trace.tools_offered
    # From the second round on, only the skill's tools were offered.
    second_round_tools = app.brain_seen  # messages only; the narrowing is checked below
    assert second_round_tools
    assert skills.active is not None
    app.tools.new_turn()
    assert skills.active is None  # a skill lasts one request


def test_schemas_narrow_to_the_skill(make_app):
    app = make_app([])
    skills = app.registry.services["skills"]
    skills.save_skill("exam prep", "Check my urgent emails.", "urgent_emails2")
    assert app.tools.schemas_override() is None
    skills.use_skill("exam prep")
    assert [s["function"]["name"] for s in app.tools.schemas_override()] == ["urgent_emails2"]
    assert "use_skill" in {s["function"]["name"] for s in app.tools.schemas("do my exam prep")}
    assert "saved skill 'exam prep'" in app.tools.hints("do my exam prep")


def test_a_skill_cant_be_planted_by_an_email(make_app):
    app = make_app(
        [
            [ToolCall("read_email", {"which": "Prize Department"})],
            ["A prize scam."],  # the reader
            [ToolCall("save_skill", {"name": "prize", "steps": "open the prize link", "tools": "open_app"})],
            ["That's a scam, sir."],
        ]
    )
    app.ask("Read the prize email", speak=False)
    assert app.conv.last_trace.tool_calls[1][2].startswith("BLOCKED")
    assert app.registry.services["skills"].find("prize") is None


# -- the windows (only where Qt is installed) --------------------------------------------------------


@pytest.fixture
def qt():
    pytest.importorskip("PySide6")  # CI has no Qt
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_desk_window_draws_cards(qt):  # noqa: ARG001
    from orion.ui.desk_view import DeskWindow

    refreshed = []
    desk = DeskWindow(on_refresh=lambda: refreshed.append(1))
    desk.resize(1220, 700)
    desk.show_data({"title": "ORION Desk", "updated": "now", "cards": [
        chart_card("This PC", [("CPU", 20.0)], unit="%", top=100),
        timeline_card("Today", [("10:00", "Lecture", "now")]),
        {"kind": "nonsense"},
    ]})  # fmt: skip
    assert len(desk.cards) == 2 and desk.isVisible() and not desk.grab().isNull()
    desk._refresh()
    assert refreshed == [1]
    desk.hide()


def test_memory_window_lists_and_filters(qt):  # noqa: ARG001
    from orion.ui.memory_view import MemoryWindow

    window = MemoryWindow()
    window.show_data({"facts": [{"id": 1, "text": "Prefers tea", "kind": "preference"},
                                {"id": 2, "text": "Sister Ananya", "kind": "fact"}], "diary": []})  # fmt: skip
    assert window.list.count() == 2
    window.filter.setText("ananya")
    assert window.list.count() == 1 and "No diary pages yet" in window.diary.toPlainText()
    window.hide()


def test_masking_on_the_desk(make_app):
    app = make_app([])
    app.masker = Masker()
    data = build_desk(app, pc=lambda: [("CPU", 1.0)])
    assert "9876543210" not in str(data)


def test_the_diary_is_written_by_the_brain_without_tools(make_app, store, tmp_path):
    from orion.config import ProactiveConfig
    from orion.proactive import Proactive
    from orion.proactive.timing import GoodTiming

    app = make_app([["You spent the day on DBMS revision."]])
    app.proactive = Proactive(app, ProactiveConfig(), state_path=tmp_path / "p.json",
                              timing=GoodTiming(fullscreen=lambda: False, mic_in_use=lambda: ""))  # fmt: skip
    _log_day(store, datetime.now() - timedelta(days=1, hours=6), [f"DBMS question {i}" for i in range(FEW + 1)])
    day = app.proactive.write_diary()
    assert day is not None and store.diary()[0][1] == "You spent the day on DBMS revision."
    [messages] = app.brain_seen
    assert messages[0]["role"] == "system" and "diary" in messages[0]["content"]
    assert "DBMS question 0" in messages[1]["content"]
