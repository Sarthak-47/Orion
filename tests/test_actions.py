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
