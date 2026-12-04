"""Phase 3a actions: quick commands, app control, reminders and timers."""

from datetime import datetime

import pytest

from orion.quick_commands import match
from orion.tools.apps import App, AppCatalog, AppControl
from orion.tools.reminders import Reminders, announcement, parse_clock

# -- quick commands -----------------------------------------------------------------

APPS = {"spotify", "chrome", "notepad", "vs code"}
is_app = lambda name: name.lower() in APPS  # noqa: E731


@pytest.mark.parametrize(
    "text, tool, args",
    [
        ("open spotify", "open_app", {"name": "spotify"}),
        ("Orion, close chrome please", "close_app", {"name": "chrome"}),
        ("switch to vs code", "switch_to_app", {"name": "vs code"}),
        ("pause the music", "play_pause", {}),
        ("resume", "play_pause", {}),
        ("next song", "next_track", {}),
        ("previous track", "previous_track", {}),
        ("set a timer for 10 minutes", "set_timer", {"minutes": 10.0, "label": ""}),
        ("timer for 30 seconds", "set_timer", {"minutes": 0.5, "label": ""}),
        ("set a timer for an hour for the laundry", "set_timer", {"minutes": 60.0, "label": "the laundry"}),
    ],
)
def test_quick_commands(text, tool, args):
    q = match(text, is_app)
    assert q is not None and q.tool == tool and q.args == args


@pytest.mark.parametrize(
    "text",
    [
        "open the file notes.txt",
        "start a timer",
        "play despacito",
        "stop",
        "go back",
        "close the door",
        "open photoshop",
    ],
)
def test_everything_else_goes_to_the_brain(text):
    assert match(text, is_app) is None


# -- app control (fake Start menu, nothing is launched) -----------------------------


@pytest.fixture
def apps():
    catalog = AppCatalog(
        loader=lambda: [
            App("Spotify", "spotify!app"),
            App("Google Chrome", "chrome"),
            App("Visual Studio Code", "code"),
            App("Registry Editor", "regedit"),
            App("Notepad", "notepad"),
        ]
    )
    launched = []
    return AppControl(catalog, launch=launched.append, wait=0), launched


def test_names_and_aliases_resolve(apps):
    ac, _ = apps
    assert ac.catalog.find("chrome").name == "Google Chrome"
    assert ac.catalog.find("vs code").name == "Visual Studio Code"
    assert ac.catalog.find("the spotify app").name == "Spotify"
    assert ac.catalog.find("photoshop") is None


def test_open_launches_only_start_menu_apps_and_never_system_tools(apps, monkeypatch):
    import orion.tools.apps as mod

    monkeypatch.setattr(mod, "_windows_of", lambda _n: [])
    ac, launched = apps
    assert "Starting Spotify" in ac.open_app("spotify")  # (no real window appears in a test)
    assert [a.name for a in launched] == ["Spotify"]
    assert "still starting" in ac.open_app("spotify")  # no second copy
    assert "system tool" in ac.open_app("registry editor")
    assert "system tool" in ac.open_app("powershell")
    assert "No app called" in ac.open_app("photoshop")
    assert len(launched) == 1


# -- reminders and timers -------------------------------------------------------------


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


@pytest.fixture
def rem(tmp_path):
    clock = Clock(datetime(2026, 12, 4, 17, 0).timestamp())
    fired = []
    r = Reminders(path=tmp_path / "reminders.json", clock=clock, on_due=lambda item, late: fired.append((item, late)))
    return r, clock, fired, tmp_path


def test_parse_clock_today_or_tomorrow():
    now = datetime(2026, 12, 4, 17, 0)
    assert parse_clock("18:30", now) == datetime(2026, 12, 4, 18, 30)
    assert parse_clock("6 pm", now) == datetime(2026, 12, 4, 18, 0)
    assert parse_clock("9am", now) == datetime(2026, 12, 5, 9, 0)  # already passed today
    assert parse_clock("12 am", now) == datetime(2026, 12, 5, 0, 0)
    assert parse_clock("25:00", now) is None and parse_clock("teatime", now) is None


def test_timer_fires_once_and_is_removed(rem):
    r, clock, fired, _ = rem
    assert "Timer 1 set: tea" in r.set_timer(10, "tea")
    clock.t += 9 * 60
    assert r.check_due() == []
    clock.t += 2 * 60
    assert [i.text for i in r.check_due()] == ["tea"]
    assert r.check_due() == [] and "No reminders" in r.list_reminders()
    assert announcement(fired[0][0], False) == "Sir, your tea is done."


def test_reminder_at_a_clock_time_and_listing(rem):
    r, clock, _, _ = rem
    assert "Reminder 1 set: call mom" in r.set_reminder("call mom", at_time="6 pm")
    assert "Reminder 2 set" in r.set_reminder("drink water", minutes_from_now=30)
    listing = r.list_reminders()
    assert listing.index("drink water") < listing.index("call mom")  # soonest first
    assert "When should I remind" in r.set_reminder("something")
    assert "Couldn't understand" in r.set_reminder("x", at_time="teatime")


def test_reminders_survive_a_restart_and_missed_ones_are_announced(rem):
    r, clock, _, tmp_path = rem
    r.set_reminder("call mom", at_time="18:00")
    later = Clock(datetime(2026, 12, 4, 19, 0).timestamp())  # ORION was off at 18:00
    fired = []
    r2 = Reminders(path=tmp_path / "reminders.json", clock=later, on_due=lambda item, late: fired.append((item, late)))
    r2.check_due(missed=True)
    assert len(fired) == 1 and fired[0][1] is True
    assert "While I was off" in announcement(*fired[0]) and "06:00 PM" in announcement(*fired[0])


def test_cancel_by_number_words_or_all(rem):
    r, *_ = rem
    r.set_timer(5, "eggs")
    r.set_reminder("call mom", minutes_from_now=60)
    r.set_reminder("gym", minutes_from_now=90)
    assert "eggs" in r.cancel_reminder("1")
    assert "call mom" in r.cancel_reminder("mom")
    assert "No reminder matches" in r.cancel_reminder("dentist")
    assert "gym" in r.cancel_reminder("all")


def test_limits(rem):
    r, *_ = rem
    assert "between" in r.set_timer(0)
    assert "between" in r.set_timer(10**9)


# -- the app: quick commands go through the gatekeeper and respect the voice -----------


def test_quick_command_needs_the_owners_voice(make_app):  # noqa: F811
    from orion.app import ONLY_OWNER
    from orion.safety import Tier

    app = make_app([])
    app.registry.tool(Tier.LOCAL, name="play_pause")(lambda: "Pressed play/pause.")
    assert app.ask("pause the music")[0] == "Done, sir."
    assert app.ask("pause the music", verified=False)[0] == ONLY_OWNER


from tests.test_internet import make_app  # noqa: E402, F401  (fixture)


def test_extra_words_around_app_names(apps):
    ac, _ = apps
    for said in ("my chrome tab", "the chrome browser", "chrome tabs", "the spotify app"):
        assert ac.catalog.find(said) is not None, said


@pytest.mark.parametrize(
    "said, code",
    [
        ("every day", "daily"),
        ("weekdays", "weekdays"),
        ("every weekday", "weekdays"),
        ("weekends", "weekends"),
        ("weekly", "weekly"),
        ("every 2 hours", "every:120"),
        ("every 30 minutes", "every:30"),
        ("every hour", "every:60"),
        ("", ""),
    ],
)
def test_repeat_phrases(said, code):
    from orion.tools.reminders import parse_repeat

    assert parse_repeat(said) == code


def test_bad_or_too_frequent_repeats_are_refused():
    from orion.tools.reminders import parse_repeat

    assert parse_repeat("every 1 minute") is None and parse_repeat("sometimes") is None


def test_weekday_reminder_skips_the_weekend_and_repeats(rem):
    from datetime import datetime as dt

    r, clock, fired, _ = rem
    clock.t = dt(2026, 12, 4, 17, 0).timestamp()  # a Friday
    assert "repeating on weekdays" in r.set_reminder("stand-up", at_time="9 am", repeat="weekdays")
    assert dt.fromtimestamp(r._items[0].due) == dt(2026, 12, 7, 9, 0)  # Saturday 9 am skipped -> Monday
    clock.t = dt(2026, 12, 7, 9, 0, 1).timestamp()
    r.check_due()
    assert len(fired) == 1 and dt.fromtimestamp(r._items[0].due) == dt(2026, 12, 8, 9, 0)  # back on Tuesday


def test_hourly_repeat_after_orion_was_off_skips_to_the_next_future_time(rem):
    r, clock, fired, _ = rem
    start = clock.t
    r.set_reminder("drink water", repeat="every 2 hours")
    clock.t = start + 7 * 3600  # off for 7 hours
    r.check_due(missed=True)
    assert len(fired) == 1  # mentioned once, not three times
    assert r._items[0].due == start + 8 * 3600


# -- routines -------------------------------------------------------------------------


@pytest.fixture
def routines(tmp_path):
    from orion.tools.routines import Routines

    ran = []
    known = {"open vs code", "set the volume to 30", "close spotify", "pause the music"}
    r = Routines(
        path=tmp_path / "routines.json",
        understands=lambda step: step.lower() in known,
        run_step=lambda step: ran.append(step) or "done",
    )
    return r, ran


def test_save_and_run_a_routine(routines):
    r, ran = routines
    msg = r.save_routine("Study Mode", "open VS Code, set the volume to 30 and close Spotify")
    assert "Saved the study mode routine (3 steps)" in msg
    assert "Ran the study mode routine" in r.run_routine("study mode")
    assert ran == ["open VS Code", "set the volume to 30", "close Spotify"]


def test_unknown_steps_are_refused_when_saving(routines):
    r, _ = routines
    msg = r.save_routine("chaos", "open vs code; delete my files")
    assert msg.startswith("Not saved") and "delete my files" in msg
    assert r.names() == []


def test_phrases_that_run_a_routine(routines):
    r, _ = routines
    r.save_routine("study mode", "pause the music")
    for said in ("study mode", "Start study mode", "run my study mode routine", "please activate study mode"):
        assert r.find(said) == "study mode", said
    assert r.find("what is study mode") is None


def test_routines_persist_and_delete(routines, tmp_path):
    from orion.tools.routines import Routines

    r, _ = routines
    r.save_routine("focus", "pause the music")
    again = Routines(path=tmp_path / "routines.json")
    assert again.names() == ["focus"]
    assert "Deleted" in again.delete_routine("focus") and again.names() == []


def test_a_routine_runs_through_the_gatekeeper_and_needs_your_voice(make_app):  # noqa: F811
    from orion.app import ONLY_OWNER
    from orion.safety import Tier
    from orion.tools.routines import Routines

    app = make_app([])
    pressed = []
    app.registry.tool(Tier.LOCAL, name="play_pause")(lambda: pressed.append(1) or "Pressed play/pause.")
    routines = Routines(path=app.audit.folder / "routines.json")
    app.registry.tool(Tier.LOCAL, name="run_routine")(routines.run_routine)
    app.routines = routines
    routines.understands, routines.run_step = app._step_understood, app._run_step
    assert "Saved" in routines.save_routine("quiet time", "pause the music")
    assert "Ran the quiet time routine" in app.ask("quiet time")[0] and pressed == [1]
    assert app.ask("quiet time", verified=False)[0] == ONLY_OWNER and pressed == [1]
