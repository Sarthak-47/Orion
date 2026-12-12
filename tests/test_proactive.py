"""Phase 5b: the daily briefing, background cores, the autonomy core and good timing, scheduled jobs, mood."""

from __future__ import annotations

from datetime import datetime, timedelta
from datetime import time as clock_time
from types import SimpleNamespace

import pytest

import orion.app as app_module
from orion.brain.base import ToolCall
from orion.config import Config, ProactiveConfig
from orion.mail.fake import FakeCalendar, FakeInbox
from orion.mail.models import Email, Event
from orion.proactive import Proactive, mood_for
from orion.proactive.autonomy import GAP, Autonomy
from orion.proactive.briefing import DayData, asks_for_briefing, build, end_of_day, greeting, is_greeting
from orion.proactive.cores import BatteryCore, BreakCore, CalendarCore, InboxCore, Notice
from orion.proactive.outdoor import Outdoor, aqi_category, india_aqi
from orion.proactive.timing import GoodTiming, _app_name, day_of, in_quiet_hours, parse_quiet_hours
from orion.safety import AuditLog, Tier, ToolRegistry
from orion.safety.gatekeeper import BACKGROUND, ActionRequest, Gatekeeper, Status
from orion.safety.masking import Masker
from orion.tools import register_mail
from orion.tools.reminders import Reminders
from orion.tools.router import keyword_tools
from orion.ui.orb_math import AMBER, ICE, mood_color
from tests.test_internet import FakeServer
from tests.test_memory import RecordingBrain

MORNING = datetime(2026, 12, 14, 8, 30)


# -- timing --------------------------------------------------------------------------------------


def test_the_day_turns_over_at_4_am():
    assert day_of(datetime(2026, 12, 14, 3, 59)) == datetime(2026, 12, 13).date()
    assert day_of(datetime(2026, 12, 14, 4, 0)) == datetime(2026, 12, 14).date()
    assert end_of_day(datetime(2026, 12, 14, 2, 0)) == datetime(2026, 12, 14, 4, 0)
    assert end_of_day(MORNING) == datetime(2026, 12, 15, 4, 0)


def test_quiet_hours_wrap_past_midnight():
    hours = parse_quiet_hours("23:00-07:00")
    assert hours == (clock_time(23), clock_time(7))
    assert in_quiet_hours(datetime(2026, 12, 14, 23, 30), hours)
    assert in_quiet_hours(datetime(2026, 12, 14, 6, 59), hours)
    assert not in_quiet_hours(datetime(2026, 12, 14, 7, 0), hours)
    assert in_quiet_hours(datetime(2026, 12, 14, 14, 0), parse_quiet_hours("13-15"))
    assert parse_quiet_hours("") is None and parse_quiet_hours("off") is None and parse_quiet_hours("25:00-1") is None


def test_app_names_from_the_microphone_list():
    assert _app_name("C:#Program Files#Google#Chrome#Application#chrome.exe") == "chrome"
    assert _app_name("Microsoft.Teams_8wekyb3d8bbwe") == "Teams"


def test_good_timing_reasons():
    state = {"full": False, "mic": "", "quiet": False, "talk": False}
    timing = GoodTiming(
        quiet_hours="23:00-07:00",
        fullscreen=lambda: state["full"],
        mic_in_use=lambda: state["mic"],
        quiet_mode=lambda: state["quiet"],
        talking=lambda: state["talk"],
        clock=lambda: MORNING,
    )
    assert timing.busy() == "" and timing.wait_reason() == ""
    state["mic"] = "chrome"
    assert timing.busy() == "chrome is using the microphone"
    state["full"] = True
    assert timing.busy() == "a full-screen app is in front"
    state["talk"] = True
    assert timing.busy() == "you're talking to me"
    night = GoodTiming(quiet_hours="23:00-07:00", fullscreen=lambda: False, mic_in_use=lambda: "",
                       clock=lambda: datetime(2026, 12, 14, 1, 0))  # fmt: skip
    assert night.busy() == "" and night.wait_reason() == "it's your quiet hours"


# -- weather and air quality ----------------------------------------------------------------------


def test_india_aqi_from_pm():
    assert india_aqi(45, None) == 75  # PM2.5 45: halfway through "satisfactory"
    assert india_aqi(20, 300) == 250  # PM10 is worse here
    assert india_aqi(None, None) is None
    assert aqi_category(75) == "satisfactory" and aqi_category(250) == "poor" and aqi_category(450) == "severe"
    assert india_aqi(500, 0) == 500  # capped


def test_outdoor_is_said_from_real_numbers_only():
    out = Outdoor("Pune", 21.4, 20.0, 0, 29.6, 14.0, 10, aqi_india=135, aqi_us=160, aqi_eu=60)
    assert out.spoken() == (
        "In Pune it's 21 degrees and clear sky, up to 30 today, 10% chance of rain. "
        "Air quality is moderate, an AQI of about 135."
    )
    assert "India 135 (moderate), US 160, EU 60" in " ".join(out.lines())
    assert Outdoor("Pune", None, None, None, None, None, None).spoken() == ""
    assert Outdoor("Pune", 20, 20, 63, 22, 18, 90).raining


# -- the briefing --------------------------------------------------------------------------------


def test_what_asks_for_the_briefing():
    for said in ("good morning", "Good morning, Orion!", "brief me", "my briefing", "give me the briefing",
                 "morning briefing", "what's on today", "how does my day look?"):  # fmt: skip
        assert asks_for_briefing(said), said
    for said in ("good morning, can you open spotify", "brief me on the email from Priya", "what's the weather"):
        assert not asks_for_briefing(said), said
    assert is_greeting("hi") and is_greeting("Hello Orion.") and is_greeting("hey there")
    assert not is_greeting("hi, what's 2 plus 2")


def _email(n, sender, subject, **kw):
    return Email(str(n), sender, f"{n}@x.example", subject, MORNING - timedelta(hours=1), "", **kw)


def test_briefing_from_real_data():
    day = DayData(
        now=MORNING,
        outdoor=Outdoor("Pune", 21, 21, 0, 29, 14, 0, aqi_india=80),
        events=[
            Event("e0", "Breakfast", MORNING - timedelta(hours=1), MORNING - timedelta(minutes=30)),  # already over
            Event("e1", "DBMS lecture", MORNING.replace(hour=10, minute=0), MORNING.replace(hour=11)),
            Event("e2", "Gym", MORNING.replace(hour=18, minute=0), MORNING.replace(hour=19)),
        ],
        urgent=[_email(1, "Prof. Sharma", "Exam moved"), _email(2, "HR", "Interview at 9876543210")],
        reminders=[(MORNING.replace(hour=18, minute=0), "call mom")],
    )
    spoken, card = build(day, mask=Masker().mask)
    assert spoken.startswith("Good morning, sir. It's Monday, 14 December. In Pune it's 21 degrees")
    assert "You have 2 things on your calendar, starting with DBMS lecture at 10 AM." in spoken
    assert "2 urgent emails, from Prof. Sharma and HR." in spoken
    assert "A reminder at 6 PM: call mom." in spoken
    assert card["title"] == "Your briefing" and "9876543210" not in str(card)  # numbers are masked


def test_briefing_says_what_isnt_connected_instead_of_guessing():
    day = DayData(now=MORNING, outdoor_note="the internet is off", events_note="the internet is off",
                  mail_note="not connected")  # fmt: skip
    spoken, card = build(day)
    assert spoken == "Good morning, sir. It's Monday, 14 December."
    assert "Weather: the internet is off" in card["lines"] and "Email: not connected" in card["lines"]
    assert build(DayData(now=MORNING))[0].endswith("Your calendar is clear for the rest of today.")
    assert greeting(datetime(2026, 12, 14, 2)) == "Hello, sir. Still up, I see."


# -- cores ---------------------------------------------------------------------------------------


def test_calendar_core_warns_once_and_counts_down():
    now = MORNING
    cal = SimpleNamespace(
        source=SimpleNamespace(
            events=lambda a, b: [Event("e1", "DBMS lecture", now + timedelta(minutes=9), now + timedelta(hours=1))]
        )
    )  # noqa: E501
    core = CalendarCore(cal, may_read=lambda: True, alert_minutes=10, clock=lambda: now)
    ts = now.timestamp()
    [notice] = core.check(ts)
    assert notice.say(ts) == "Sir, DBMS lecture starts in 9 minutes."
    assert notice.say(ts + 8 * 60) == "Sir, DBMS lecture starts in 1 minute."
    assert notice.say(ts + 9 * 60) == "Sir, DBMS lecture is starting now."
    assert not notice.urgent(ts) and notice.urgent(ts + 7 * 60 + 1)
    assert core.check(ts + 30) == []  # said once


def test_calendar_core_waits_for_the_internet():
    asked = []
    cal = SimpleNamespace(source=SimpleNamespace(events=lambda a, b: asked.append(1) or []))
    core = CalendarCore(cal, may_read=lambda: False, clock=lambda: MORNING)
    assert core.check(MORNING.timestamp()) == [] and asked == []


def test_inbox_core_tells_only_new_urgent_or_watched_mail():
    emails = [_email(1, "Old News", "Deadline today")]
    mail = SimpleNamespace(source=SimpleNamespace(messages=lambda: list(emails)))
    core = InboxCore(mail, may_read=lambda: True, watch=["sharma"])
    assert core.check(0) == []  # what's already there isn't news
    emails += [
        _email(2, "Prof. Sharma", "Lab notes"),  # watched
        _email(3, "Shop", "Big sale"),  # neither
        _email(4, "Accounts", "Payment overdue"),  # urgent
        _email(5, "Prize Dept", "URGENT: claim your prize at http://x.example"),  # suspicious
    ]
    said = [n.say(0) for n in core.check(1)]
    assert said == [
        "Sir, a new email from Prof. Sharma: Lab notes.",
        "Sir, a new email from Accounts: Payment overdue.",
    ]


def test_break_core_after_hours_of_activity():
    idle = {"s": 0.0}
    core = BreakCore(after_hours=3, idle=lambda: idle["s"])
    assert core.check(0) == []
    assert core.check(2 * 3600) == []
    [notice] = core.check(3 * 3600)
    assert "3 hours" in notice.say(0)
    idle["s"] = 900  # a real break resets it
    core.check(4 * 3600)
    idle["s"] = 0
    assert core.check(4 * 3600 + 60) == []


def test_battery_core_once_until_plugged_in():
    battery = {"b": SimpleNamespace(percent=14, power_plugged=False)}
    core = BatteryCore(lambda: battery["b"])
    [notice] = core.check(0)
    assert "14 percent" in notice.say(0) and not notice.urgent(0)
    assert core.check(60) == []
    battery["b"] = SimpleNamespace(percent=50, power_plugged=True)
    core.check(120)
    battery["b"] = SimpleNamespace(percent=5, power_plugged=False)
    [again] = core.check(180)
    assert again.urgent(180)


# -- the autonomy core ---------------------------------------------------------------------------


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


@pytest.fixture
def auto():
    state = {"busy": "", "quiet_hours": False}
    timing = SimpleNamespace(
        busy=lambda: state["busy"],
        wait_reason=lambda: state["busy"] or ("it's your quiet hours" if state["quiet_hours"] else ""),
    )
    said, cards, clock = [], [], Clock()
    a = Autonomy(timing, speak=said.append, show_card=cards.append, clock=clock)
    return SimpleNamespace(a=a, state=state, said=said, cards=cards, clock=clock)


def test_notices_wait_for_a_game_or_call_then_are_said_together(auto):
    auto.state["busy"] = "chrome is using the microphone"
    auto.a.post(Notice("email:1", "One."))
    auto.a.post(Notice("email:2", "Two."))
    auto.a.post(Notice("email:1", "One again."))  # the same thing is said once
    auto.a.tick()
    assert auto.said == [] and len(auto.a.waiting) == 2
    auto.state["busy"] = ""
    auto.a.tick()
    assert auto.said == ["One. Two."]


def test_urgent_notice_is_a_silent_card_while_busy(auto):
    auto.state["busy"] = "a full-screen app is in front"
    auto.a.post(Notice("event:1", "Sir, the exam starts now.", urgent_from=0))
    auto.a.tick()
    assert auto.said == [] and auto.cards[0]["lines"] == ["Sir, the exam starts now."] and auto.a.waiting == []


def test_quiet_hours_hold_notices_and_stale_ones_are_dropped(auto):
    auto.state["quiet_hours"] = True
    auto.a.post(Notice("break:1", "Take a break.", expires=auto.clock.t + 60))
    auto.a.tick()
    assert auto.said == []
    auto.clock.t += 61
    auto.state["quiet_hours"] = False
    auto.a.tick()
    assert auto.said == [] and auto.a.waiting == []


def test_never_chatty(auto):
    auto.a.post(Notice("a:1", "First."))
    auto.a.tick()
    auto.a.post(Notice("a:2", "Second."))
    auto.a.tick()
    assert auto.said == ["First."]
    auto.clock.t += GAP
    auto.a.tick()
    assert auto.said == ["First.", "Second."]


# -- Proactive with the app ----------------------------------------------------------------------


@pytest.fixture
def make_app(monkeypatch, tmp_path):
    monkeypatch.setattr(app_module, "AuditLog", lambda: AuditLog(tmp_path / "audit"))

    def build_app(rounds, cfg_changes=None):
        brain = RecordingBrain(rounds)
        monkeypatch.setattr(app_module, "start_brain", lambda cfg: (FakeServer(), brain))
        registry = ToolRegistry()
        register_mail(registry, "fake", FakeInbox(), FakeCalendar())
        reminders = Reminders(path=tmp_path / "reminders.json")
        registry.services["reminders"] = reminders
        registry.tool(Tier.LOCAL, name="set_reminder")(reminders.set_reminder)
        registry.tool(Tier.LOCAL, name="open_app")(lambda name: f"opened {name}")
        cfg = Config()
        cfg.tools.fast_path = False
        app = app_module.OrionApp(cfg, registry=registry)
        pro_cfg = ProactiveConfig(**(cfg_changes or {}))
        timing = GoodTiming(fullscreen=lambda: False, mic_in_use=lambda: "", quiet_mode=lambda: app.quiet)
        app.proactive = Proactive(app, pro_cfg, state_path=tmp_path / "proactive.json", timing=timing)
        app.brain_seen = brain.seen
        app.spoken = []
        app.say = app.spoken.append
        app.cards = []
        app.on_card = app.cards.append
        return app

    return build_app


def test_the_first_hello_of_the_day_is_the_briefing(make_app):
    app = make_app([["Hello again, sir."]])
    reply, _ = app.ask("hello", speak=False)
    assert reply.startswith(("Good morning, sir.", "Good afternoon, sir.", "Good evening, sir.", "Hello, sir."))
    assert "urgent email" in reply and app.brain_seen == []  # no AI call
    assert app.cards[-1]["title"] == "Your briefing"
    reply, _ = app.ask("hello", speak=False)  # the second hello is just a hello
    assert reply == "Hello again, sir."
    assert app.ask("brief me", speak=False)[0].startswith(("Good", "Hello"))  # asked for: any time


def test_another_voice_gets_no_briefing(make_app):
    app = make_app([["Hello."]])
    assert app.ask("good morning", speak=False, verified=False)[0] == "Hello."
    assert not app.proactive.briefed_today()


def test_a_first_question_is_answered_and_the_briefing_follows(make_app):
    app = make_app([["It's 2 pm, sir."]])
    assert app.ask("what time is it", speak=False)[0] == "It's 2 pm, sir."
    [notice] = app.proactive.autonomy.waiting
    assert notice.key.startswith("briefing:") and notice.say(0).startswith("And your briefing: ")
    app.ask("brief me", speak=False)
    assert len(app.proactive.autonomy.waiting) == 1  # one per day


def test_no_briefing_when_switched_off(make_app):
    app = make_app([["Hi, sir."]], {"briefing": False})
    assert app.ask("good morning", speak=False)[0] == "Hi, sir."
    assert app.proactive.autonomy.waiting == []


def test_proactive_never_speaks_during_your_turn(make_app):
    app = make_app([])
    app.proactive.autonomy.post(Notice("x:1", "Something."))
    app.user_active()  # the talk key was just pressed
    app.proactive.cores = []
    app.proactive.tick()
    assert app.spoken == []


# -- scheduled jobs ------------------------------------------------------------------------------


def test_scheduling_a_job(tmp_path):
    reminders = Reminders(path=tmp_path / "r.json", clock=lambda: MORNING.timestamp())
    done = reminders.schedule_job("check my urgent emails", at_time="8 am", repeat="weekdays")
    assert done.startswith("Job 1 set: check my urgent emails, Tue 15 Dec at 08:00 AM, repeating on weekdays.")
    assert "never acts" in done
    assert "(job)" in reminders.list_reminders()
    assert reminders.upcoming(MORNING.timestamp() + 2 * 86400, kind="reminder") == []
    assert "schedule_job" in keyword_tools("every weekday at 8 check my urgent emails")


def test_a_job_looks_things_up_and_reports(make_app):
    app = make_app([[ToolCall("urgent_emails", {})], ["Two urgent emails, sir."]])
    app.proactive.run_job("check my urgent emails", wait=True)
    [notice] = app.proactive.autonomy.waiting
    assert notice.say(0) == "Your scheduled check, check my urgent emails: Two urgent emails, sir."
    assert app.conv.history == []  # the job has its own conversation


def test_a_job_can_never_act(make_app):
    app = make_app([[ToolCall("open_app", {"name": "chrome"})], ["I couldn't, sir."]])
    app.proactive.run_job("open chrome", wait=True)
    trace = app.brain_seen[-1]
    assert any(BACKGROUND in m["content"] for m in trace if m["role"] == "tool")


def test_a_due_job_runs_instead_of_being_announced(make_app):
    app = make_app([])
    ran = []
    app.proactive.run_job = lambda request, missed=False: ran.append((request, missed))
    job = SimpleNamespace(kind="job", text="check my calendar", due=0)
    app._reminder_due(job, missed=False)
    assert ran == [("check my calendar", False)] and app.spoken == []


def test_background_requests_are_look_ups_only(tmp_path):
    registry = ToolRegistry()
    registry.tool(Tier.LOCAL, name="open_app")(lambda name: name)
    registry.tool(Tier.READ, name="weather", needs_internet=True)(lambda city: city)
    registry.tool(Tier.READ, name="pc_status")(lambda: "ok")
    gate = Gatekeeper(registry, AuditLog(tmp_path / "audit"), internet_allowed=lambda: False)
    blocked = gate.run(ActionRequest("open_app", {"name": "x"}, background=True))
    assert blocked.status == Status.BLOCKED and BACKGROUND in blocked.reason
    offline = gate.run(ActionRequest("weather", {"city": "Pune"}, background=True))
    assert offline.status == Status.BLOCKED and BACKGROUND in offline.reason  # never "may I go online?"
    assert gate.run(ActionRequest("pc_status", {}, background=True)).status == Status.DONE


# -- reminders during a call, and the orb's mood ---------------------------------------------------


def test_a_reminder_during_a_call_is_shown_not_spoken(make_app):
    app = make_app([])
    app.proactive.timing = GoodTiming(fullscreen=lambda: False, mic_in_use=lambda: "Teams")
    app._reminder_due(SimpleNamespace(kind="reminder", text="Call mom", due=MORNING.timestamp()), missed=False)
    assert app.spoken == [] and app.cards[-1]["lines"] == ["Reminder, sir: Call mom."]


def test_mood():
    assert mood_for(MORNING) == "day" and mood_for(MORNING.replace(hour=19)) == "evening"
    assert mood_for(MORNING.replace(hour=23)) == "night" and mood_for(MORNING, raining=True) == "rain"
    assert mood_color(ICE, "day") == ICE and mood_color(ICE, "night") != ICE
    assert mood_color(AMBER, "night") == AMBER  # "confirm?" stays amber whatever the mood


def test_status_shows_speaking_up(make_app):
    assert "Speaking up:       on, quiet hours 23:00-07:00" in make_app([]).status_text()


def test_a_job_report_asks_nothing():
    from orion.proactive import report

    assert report("Three urgent emails, sir. Would you like to read any of them?") == "Three urgent emails, sir."
    assert report("Shall I?") == "Shall I?"  # nothing else to say: kept
    assert report("   ") == "I had nothing to report."
