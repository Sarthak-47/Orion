"""Phase 8: the end-of-day summary, the knowledge graph, maths / diagram / map cards, and the small brain."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from orion.brain.ollama import OllamaBrain
from orion.cards import clean_card
from orion.config import BrainConfig
from orion.diagram import DiagramError, Diagrams, diagram_card, parse_flow, place
from orion.mail.models import Email, Event
from orion.maths import Maths, MathsError, parse, plot_card, speakable, work
from orion.memory.graph import YOU, build_graph, things_in
from orion.places import Places, direction, distance_km, map_card, split_places
from orion.proactive.evening import EveningData, asks_for_summary, at_time, build_summary
from orion.resources import BIG_BRAIN_BACK_MB, BIG_BRAIN_MB, GpuMemory, ResourceMonitor, Snapshot, decide, small_brain
from orion.tools.router import tool_hints
from tests.test_proactive import make_app  # noqa: F401 - a fixture

EVENING = datetime(2026, 12, 15, 21, 30)


# -- the end-of-day summary ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    ["how was my day", "Orion, how was my day?", "wrap up my day", "end of day summary", "my evening recap",
     "summary of my day please", "what did I do today", "how did my day go"],
)  # fmt: skip
def test_what_asks_for_the_summary(text):
    assert asks_for_summary(text)


@pytest.mark.parametrize("text", ["how was the movie", "summarise this email", "what should I do today", "my day"])
def test_what_doesnt(text):
    assert not asks_for_summary(text)


def test_summary_time_setting():
    assert at_time("21:00") == (21, 0) and at_time("7:05") == (7, 5)
    assert at_time("") is None and at_time("25:00") is None and at_time("late") is None


def _event(title, start, hours=1.0, all_day=False):
    return Event("e" + title, title, start, start + timedelta(hours=hours), all_day=all_day)


def test_summary_from_real_data_masked():
    tomorrow = EVENING.replace(hour=0, minute=0) + timedelta(days=1)
    day = EveningData(
        now=EVENING,
        requests=["open spotify", "weather in Pune", "remind me to call mom"],
        done_events=[_event("DBMS lecture", EVENING.replace(hour=10))],
        tomorrow=[_event("Lab with card 4111 1111 1111 1111", tomorrow.replace(hour=9)), _event("Gym", tomorrow, 2)],
        urgent=[Email("m1", "Prof. Rao", "rao@uni.edu", "Exam moved", EVENING, "", unread=True)],
        reminders=[(tomorrow.replace(hour=8), "pack the laptop")],
    )
    spoken, card = build_summary(day, mask=lambda s: s.replace("4111 1111 1111 1111", "[card]"))
    assert "You asked me 3 things today." in spoken
    assert "Tomorrow starts with Lab with card [card] at 9 AM, 2 things in all." in spoken
    assert "One urgent email is still unread." in spoken
    assert "Next reminder tomorrow at 8 AM: pack the laptop." in spoken
    assert card["title"] == "Your day" and "4111" not in str(card)


def test_a_quiet_day_says_so():
    spoken, _card = build_summary(EveningData(now=EVENING, calendar_note="not connected"))
    assert spoken == "Here's your day, sir. A quiet day: nothing to report."


def test_asking_gets_the_summary_without_the_brain(make_app):  # noqa: F811 - the fixture
    app = make_app([["unused"]])
    reply, _ = app.ask("how was my day", speak=False)
    assert reply.startswith("Here's your day, sir.") and app.brain_seen == []
    assert app.cards[-1]["title"] == "Your day"
    assert not app.proactive.evening_due()  # asked for: not said again tonight


def test_the_evening_summary_comes_once_and_only_after_its_time(make_app):  # noqa: F811
    app = make_app([["unused"]], {"evening_summary": "21:00"})
    pro = app.proactive
    pro.clock = lambda: EVENING.replace(hour=20)
    assert not pro.evening_due()
    pro.clock = lambda: EVENING
    app.last_active = __import__("time").monotonic()
    assert pro.evening_due()
    pro._post_evening()
    [notice] = pro.autonomy.waiting
    assert notice.key.startswith("evening:") and notice.say(0).startswith("Here's your day")
    assert not pro.evening_due()
    off = make_app([["unused"]], {"evening_summary": ""})
    off.proactive.clock = lambda: EVENING
    assert not off.proactive.evening_due()


def test_no_evening_summary_to_an_empty_room(make_app):  # noqa: F811
    app = make_app([["unused"]])
    app.proactive.clock = lambda: EVENING
    app.last_active = -1e9  # not used for hours
    assert not app.proactive.evening_due()


# -- the knowledge graph ---------------------------------------------------------------------------


def test_named_things_in_a_fact():
    assert things_in("Sister Ananya studies medicine in Pune") == [("Ananya", "sister"), ("Pune", "")]
    assert things_in("Has a DBMS exam on 18 December") == [("18 December", ""), ("DBMS", "")]
    assert things_in("My friend Rahul Verma lives in Mumbai") == [("Rahul Verma", "friend"), ("Mumbai", "")]
    assert things_in("Prefers tea over coffee") == []
    assert things_in("I use Spotify every Monday") == [("Spotify", "")]


def test_the_graph_joins_you_people_and_what_is_said_with_them():
    facts = [
        "Sister Ananya studies medicine in Pune",
        "Ananya's birthday is on March 3",
        "Has a DBMS exam on 18 December",
        "Prefers tea over coffee",
    ]
    g = build_graph(facts)
    assert set(g.nodes) == {YOU, "Ananya", "Pune", "March 3", "DBMS", "18 December"}
    assert g.edges[(YOU, "Ananya")] == "sister"
    assert (YOU, "Pune") not in g.edges and ("Ananya", "Pune") in g.edges  # Pune hangs off Ananya
    assert ("18 December", "DBMS") in g.edges
    assert g.nodes["Ananya"].facts == facts[:2]
    assert all(-1.0 <= n.x <= 1.0 and -1.0 <= n.y <= 1.0 for n in g.nodes.values())
    assert build_graph(facts).nodes["Pune"].x == g.nodes["Pune"].x  # same facts, same picture


def test_the_graph_has_a_size_limit():
    facts = [f"Met Person{chr(65 + i)}{chr(65 + j)} today" for i in range(10) for j in range(10)]
    assert len(build_graph(facts, max_nodes=20).nodes) == 21


# -- maths -----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("task", "problem", "says"),
    [
        ("solve", "x^2 - 5x + 6 = 0", "x = 2, x = 3."),
        ("solve", "2x + 3 = 11", "x = 4."),
        ("factorise", "x^2 - 9", "It's (x - 3) (x + 3)."),
        ("expand", "(x+1)(x-2)", "It's x squared - x - 2."),
        ("differentiate", "x^3", "It's 3x squared."),
        ("integrate", "2x", "The integral is x squared, plus a constant."),
        ("evaluate", "sqrt(2)*10", "It's 14.1421."),
        ("simplify", "(x^2-1)/(x-1)", "It's x + 1."),
        ("solve", "x^2 + 1 = 0", "There are no real solutions: x = -i, x = i."),
    ],
)
def test_maths_is_exact(task, problem, says):
    assert work(task, problem).spoken == says


@pytest.mark.parametrize(
    "problem",
    [
        '__import__("os").system("calc")',
        "x.__class__",
        "lambda: 1",
        "[x for x in y]",
        "open('a')",
        "a[0]",
        "x if y else z",
    ],
)
def test_maths_never_runs_the_text(problem):
    with pytest.raises(MathsError):
        parse(problem)


def test_maths_limits():
    with pytest.raises(MathsError, match="too large"):
        work("evaluate", "9^9^9")
    with pytest.raises(MathsError, match="too long"):
        work("simplify", "x+" * 100 + "1")
    with pytest.raises(MathsError, match="I can"):
        work("bake", "x")
    with pytest.raises(MathsError, match="equation"):
        work("factor", "x^2 = 4")


def test_a_plot_is_points_and_marks():
    result = work("plot", "y = x^2 - 4", -5, 5)
    assert result.x_range == (-5, 5) and len(result.points) == 161
    assert [m[0] for m in result.marks] == [-2.0, 2.0]
    card = plot_card(result)
    assert card["kind"] == "plot" and clean_card(card) == card
    gaps = work("plot", "1/x").points
    assert any(y is None for _x, y in gaps) or all(abs(y) < 1e9 for _x, y in gaps if y is not None)


def test_speakable():
    assert speakable("x^2 + 3x^4 - sqrt(2)/x") == "x squared + 3x to the power 4 - root of (2) over x"


def test_the_maths_tool_shows_a_card():
    shown = []
    reply = Maths(show_card=shown.append).do_maths("solve", "x^2 - 4 = 0")
    assert "x = -2, x = 2." in reply and "graph is on screen" in reply
    assert shown[0]["kind"] == "plot"
    assert Maths().do_maths("solve", "import os").startswith("Couldn't do it:")


# -- diagrams --------------------------------------------------------------------------------------


def test_flows_are_parsed():
    nodes, edges = parse_flow("Start -> Valid?; Valid? -> Save [yes]; Valid? -> Fix it [no]; Fix it -> Valid?")
    assert nodes == ["Start", "Valid?", "Save", "Fix it"]
    assert edges == [(0, 1, ""), (1, 2, "yes"), (1, 3, "no"), (3, 1, "")]
    assert place(nodes, edges) == [(0, 0), (0, 1), (0, 2), (1, 2)]
    with pytest.raises(DiagramError):
        parse_flow("just one box")
    with pytest.raises(DiagramError):
        parse_flow(" -> ".join(f"Step {i}" for i in range(20)))


def test_wide_rows_overflow():
    nodes, edges = parse_flow("; ".join(f"Root -> Leaf {i}" for i in range(7)))
    spots = place(nodes, edges)
    assert len(set(spots)) == len(spots) and max(c for c, _r in spots) < 4


def test_diagram_cards_are_checked():
    card = diagram_card("Water -> Vapour -> Cloud -> Rain -> Water", "Water cycle")
    assert card["kind"] == "diagram" and len(card["boxes"]) == 4 and [3, 0, ""] in card["arrows"]
    bad = dict(card, boxes=[["A", 0, 0], ["B", 0, 0]])  # two boxes in one spot
    assert clean_card(bad) is None
    assert clean_card(dict(card, boxes=[["A", "0", 0], ["B", 1, 0]])) is None
    assert clean_card(dict(card, arrows=[[0, 99, ""]])) is None
    shown = []
    assert "4 boxes" in Diagrams(shown.append).show_diagram("Water -> Vapour -> Cloud -> Rain -> Water")
    assert Diagrams().show_diagram("nothing").startswith("Couldn't draw it")


# -- maps ------------------------------------------------------------------------------------------


def test_distances_and_directions():
    pune, mumbai, delhi = (18.52, 73.86), (19.08, 72.88), (28.61, 77.21)
    assert 115 < distance_km(pune, mumbai) < 125
    assert (
        direction(pune, mumbai) == "north-west"
        and direction(mumbai, delhi) == "north"
        and direction(delhi, pune) == "south"
    )
    assert split_places("Pune, Mumbai and Delhi") == ["Pune", "Mumbai", "Delhi"]


def test_the_map_tool():
    coords = {"pune": (18.52, 73.86), "mumbai": (19.08, 72.88)}

    def find(name):
        lat_lon = coords.get(name.lower())
        return {"name": name, "latitude": lat_lon[0], "longitude": lat_lon[1], "country": "India"} if lat_lon else None

    shown = []
    reply = Places(shown.append, find=find).show_map("Pune, Mumbai, Atlantis")
    assert "Mumbai, India is 120 km north-west of Pune, India" in reply and "Not found: Atlantis" in reply
    assert shown[0]["kind"] == "map" and len(shown[0]["places"]) == 2
    assert Places(find=find).show_map("Atlantis") == "I couldn't find Atlantis."
    assert clean_card(dict(map_card([("X", 1.0, 2.0)]), places=[["X", 95.0, 0.0]])) is None


def test_routing_new_cards():
    av = {"do_maths", "calculate", "show_diagram", "show_map", "show_me", "point_at"}
    assert "do_maths" in tool_hints("solve x^2 - 4 = 0", av)
    assert "calculate" in tool_hints("what is 18% of 2450", av)
    assert "show_diagram" in tool_hints("draw a diagram of the water cycle", av)
    assert "show_map" in tool_hints("how far is Delhi from Agra", av)
    assert "show_map" in tool_hints("where is Shimla", av) and "show_me" not in tool_hints("where is Shimla", av)
    assert "show_map" not in tool_hints("where is the bold button", av)


# -- the small brain -------------------------------------------------------------------------------


def _snap(free, brain=0):
    return Snapshot(GpuMemory(free, 8188, "RTX"), False, False, brain)


def test_the_small_brain_has_hysteresis():
    assert not small_brain(_snap(2000, 5500), small_now=False)  # 7.5 GB of room: the big one fits
    assert small_brain(_snap(400, 5500), small_now=False)  # a game took the rest
    assert small_brain(_snap(BIG_BRAIN_MB + 500 - 2900, 2900), small_now=True)  # not enough to go back yet
    assert not small_brain(_snap(BIG_BRAIN_BACK_MB, 0), small_now=True)
    assert not decide(_snap(100, 0), False, True, small_now=False, small_ok=False).small_brain  # none downloaded


def test_the_monitor_switches_the_brain_and_waits_before_switching_back():
    reads = [_snap(300, 5000)]
    now = [0.0]
    plans = []
    monitor = ResourceMonitor(plans.append, read=lambda: reads[-1], clock=lambda: now[0], small_ok=True)
    monitor.check_once()
    assert plans[-1].small_brain
    reads.append(_snap(7500, 3000))
    now[0] = 10.0
    monitor.check_once()
    assert monitor.plan.small_brain  # too soon to switch back
    now[0] = 100.0
    monitor.check_once()
    assert not monitor.plan.small_brain


def test_the_brain_answers_with_the_model_in_use():
    brain = OllamaBrain(BrainConfig(model="qwen3:8b"))
    assert brain._payload([])["model"] == "qwen3:8b"
    assert brain.use_model("qwen3:4b") == "qwen3:8b"
    assert brain._payload([])["model"] == "qwen3:4b"
    brain.use_model("")
    assert brain.model == "qwen3:8b"


def test_maths_in_a_reply_is_said_in_words():
    from orion.speech_text import speakable as say

    assert say(r"The derivative is $ x^3 \cdot \cos(x) + 3x^2 \cdot \sin(x) $.") == (
        "The derivative is x cubed times cos(x) + 3x squared times sin(x) ."
    )
    assert say(r"It's $\frac{1}{2}$ of x^{10}.") == "It's 1 over 2 of x to the power 10."
    assert say("Plain words stay as they are.") == "Plain words stay as they are."
