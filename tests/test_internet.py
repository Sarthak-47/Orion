"""The internet switch: off by default, only your words flip it, and ORION asks before going online."""

import pytest

import orion.app as app_module
from orion.brain.base import ToolCall
from orion.config import Config
from orion.internet import (
    ASK,
    DECLINED,
    IS_OFF,
    OFF,
    ON,
    STATUS,
    WENT_OFF,
    WENT_ON,
    parse_command,
    yes_or_no,
)
from orion.safety import ActionRequest, AuditLog, Gatekeeper, Tier, ToolRegistry

# -- understanding you -------------------------------------------------------------


@pytest.mark.parametrize(
    "text, command",
    [
        ("turn on the internet", ON),
        ("Switch the internet on", ON),
        ("go online", ON),
        ("you can use the internet", ON),
        ("enable internet access please", ON),
        ("turn off the internet", OFF),
        ("go offline", OFF),
        ("stay offline", OFF),
        ("don't use the internet", OFF),
        ("is the internet on?", STATUS),
        ("are you online", STATUS),
    ],
)
def test_switch_commands(text, command):
    assert parse_command(text) == command


@pytest.mark.parametrize(
    "text",
    [
        "how do I turn on the internet on my phone",
        "turn on the internet on my laptop",
        "what is the internet",
        "what's the weather in Pune",
        "tell me about online games",
        "write me a long essay about why people should go online less often and spend time outside",
    ],
)
def test_other_sentences_are_not_switch_commands(text):
    assert parse_command(text) is None


def test_yes_and_no_answers():
    assert yes_or_no("yes") and yes_or_no("Yeah, go ahead") and yes_or_no("sure")
    assert yes_or_no("no") is False and yes_or_no("nope, stay offline") is False and yes_or_no("not now") is False
    assert yes_or_no("what's the time?") is None


# -- the gatekeeper enforces it -------------------------------------------------------


def test_gatekeeper_refuses_internet_tools_while_off(tmp_path):
    registry = ToolRegistry()
    registry.tool(Tier.READ, name="weather", needs_internet=True)(lambda city="": "sunny")
    state = {"on": False}
    gk = Gatekeeper(registry, AuditLog(tmp_path / "audit"), internet_allowed=lambda: state["on"])
    assert gk.run(ActionRequest("weather", {"city": "Pune"})).reason.startswith("The internet is off")
    state["on"] = True
    assert gk.run(ActionRequest("weather", {"city": "Pune"})).output == "sunny"


def test_gatekeeper_defaults_to_internet_off(tmp_path):
    registry = ToolRegistry()
    registry.tool(Tier.READ, name="web", needs_internet=True)(lambda: "page")
    assert not Gatekeeper(registry, AuditLog(tmp_path / "a")).run(ActionRequest("web")).ok


def test_the_brain_has_no_tool_to_flip_the_switch():
    from orion.config import ToolsConfig
    from orion.tools import build_registry

    names = {t.name for t in build_registry(ToolsConfig())}
    assert not any("internet" in n or "online" in n for n in names)


# -- the whole flow, with a fake brain ------------------------------------------------


class FakeBrain:
    def __init__(self, rounds):
        self.rounds = list(rounds)

    def stream_reply(self, messages, tools=None):
        yield from self.rounds.pop(0)

    def warm_up(self):
        pass


class FakeServer:
    def stop(self):
        pass


@pytest.fixture
def make_app(monkeypatch, tmp_path):
    saved = []
    monkeypatch.setattr(app_module, "save_user_settings", lambda updates: saved.append(updates))
    monkeypatch.setattr(app_module, "AuditLog", lambda: AuditLog(tmp_path / "audit"))
    calls = []

    def build(rounds, internet=False):
        monkeypatch.setattr(app_module, "start_brain", lambda cfg: (FakeServer(), FakeBrain(rounds)))
        registry = ToolRegistry()

        def weather(city: str = "") -> str:
            calls.append(city)
            return f"{city}: 30°C, sunny."

        registry.tool(Tier.READ, name="weather", needs_internet=True)(weather)
        cfg = Config()
        cfg.tools.fast_path = False
        cfg.tools.internet = internet
        return app_module.OrionApp(cfg, registry=registry)

    build.saved = saved
    build.calls = calls
    return build


WEATHER = [ToolCall("weather", {"city": "Pune"})]


def test_asks_first_and_yes_covers_only_that_request(make_app):
    app = make_app([WEATHER, WEATHER, ["It's 30 degrees and sunny in Pune, sir."]])
    assert app.ask("What's the weather in Pune?")[0] == ASK
    assert make_app.calls == []  # nothing went online yet
    reply, _ = app.ask("yes")
    assert reply == "It's 30 degrees and sunny in Pune, sir." and make_app.calls == ["Pune"]
    assert app.internet is False and make_app.saved == []  # the switch didn't change


def test_no_means_stay_offline(make_app):
    app = make_app([WEATHER])
    app.ask("What's the weather in Pune?")
    assert app.ask("no thanks")[0] == DECLINED
    assert make_app.calls == []


def test_something_else_drops_the_question(make_app):
    app = make_app([WEATHER, ["Four, sir."]])
    app.ask("What's the weather in Pune?")
    assert app.ask("What is 2 plus 2?")[0] == "Four, sir."
    assert app._pending is None


def test_voice_switch_turns_it_on_saves_it_and_then_no_asking(make_app):
    app = make_app([WEATHER, ["Sunny in Pune, sir."]])
    assert app.ask("turn on the internet")[0] == WENT_ON
    assert app.internet is True and make_app.saved == [{"tools": {"internet": True}}]
    assert app.ask("What's the weather in Pune?")[0] == "Sunny in Pune, sir."
    assert app.ask("go offline")[0] == WENT_OFF
    assert app.internet is False and make_app.saved[-1] == {"tools": {"internet": False}}


def test_status_and_saved_state(make_app):
    app = make_app([], internet=False)
    assert app.ask("is the internet on?")[0] == IS_OFF
    app2 = make_app([], internet=True)  # a saved "on" from last time stays on
    assert app2.internet is True
