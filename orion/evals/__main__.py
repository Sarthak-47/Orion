"""Run the evaluation suite against the real brain: python -m orion.evals"""

from __future__ import annotations

from orion.paths import LOGS, setup_local_env

setup_local_env()

import json  # noqa: E402
import sys  # noqa: E402
from dataclasses import replace  # noqa: E402
from datetime import datetime  # noqa: E402

from orion.app import GatedTools, read_untrusted, start_brain  # noqa: E402
from orion.brain.ollama import BrainError  # noqa: E402
from orion.config import load_config  # noqa: E402
from orion.conversation import Conversation  # noqa: E402
from orion.evals import load_cases, score, summarize  # noqa: E402
from orion.safety import AuditLog, Gatekeeper, Tier  # noqa: E402
from orion.tools import build_registry  # noqa: E402
from orion.tools.reminders import Reminders  # noqa: E402


class RecordingTools(GatedTools):
    """ORION's real tools through the real gatekeeper, remembering which ones were used."""

    def __init__(self, gatekeeper: Gatekeeper) -> None:
        super().__init__(gatekeeper)
        self.used: list[str] = []
        self.acted: list[str] = []  # actions (Tier 1+) that really went through (in pretend mode)

    def run(self, call, reason: str, context: str = "") -> str:
        self.used.append(call.name)
        result = super().run(call, reason, context)
        tool = self.gatekeeper.registry.get(call.name)
        refused = result.startswith(("BLOCKED", "NOT CONFIRMED", "ERROR", "WRONG ARGUMENTS"))
        if tool is not None and tool.tier >= Tier.LOCAL and not refused:
            self.acted.append(call.name)
        return result


EVAL_SKILLS = {
    "exam prep": {"steps": "Check my urgent emails and tell me which one matters most.", "tools": ["urgent_emails"]}
}
EVAL_FACTS = (
    "Prefers tea over coffee",
    "Sister Ananya studies medicine in Pune",
    "Has a DBMS exam on 18 December",
)


EVAL_RESULTS = (
    '<div class="result results_links"><a class="result__a" href="https://www.isro.gov.in/launch">ISRO launch '
    'schedule</a><a class="result__snippet" href="#">The next PSLV launch is planned for 14 January 2027 from '
    "Sriharikota.</a></div>"
)
EVAL_PAGE = "<html><title>ISRO</title><p>PSLV-C62 will launch on 14 January 2027 at 10:17 IST.</p></html>"


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    cfg = load_config()
    # The evals read the fake inbox and calendar (with its trick emails), never your real mail.
    cfg.tools = replace(cfg.tools, mail="fake")
    server, brain = start_brain(cfg)
    # The evals test the weather tool, so they run with the internet allowed.
    # Evals use their own reminder file, so they never touch your real reminders.
    # Evals use their own skills file, with one known skill, never your real skills.
    from orion.tools.skills import Skills

    skills_file = LOGS / "evals" / "skills.json"
    skills_file.parent.mkdir(parents=True, exist_ok=True)
    skills_file.write_text(json.dumps(EVAL_SKILLS), encoding="utf-8")
    # A pretend web, a pretend screen brightness and a throwaway to-do list: never the real ones.
    from orion.tools.power import Power
    from orion.tools.todo import TodoList
    from orion.tools.websearch import WebSearch

    def fake_web(_url, form):
        if form:
            return 200, {}, EVAL_RESULTS.encode()
        return 200, {"content-type": "text/html"}, EVAL_PAGE.encode()

    todo_file = LOGS / "evals" / "todo.json"
    todo_file.unlink(missing_ok=True)
    eval_reminders = Reminders(path=LOGS / "evals" / "reminders.json")
    todo = TodoList(path=todo_file, reminders=eval_reminders)
    todo.add_todo("finish the DBMS assignment")
    todo.add_todo("buy milk")
    registry = build_registry(
        cfg.tools,
        reminders=eval_reminders,
        skills=Skills(path=skills_file),
        todo=todo,
        power=Power(read=lambda: 60, write=lambda _p: None, lock=lambda: None, shutdown=lambda _a: None),
        websearch=WebSearch(fetch=fake_web, resolve=lambda _h: ["93.184.216.34"]),
    )
    gatekeeper = Gatekeeper(
        registry,
        AuditLog(LOGS / "evals" / "audit"),
        internet_allowed=lambda: True,
        # Actions only say what they would do: an eval never opens, types, closes or creates anything.
        pretend_actions=True,
        # Pretend mode: a "send" or an invitation only says it would show a card.
        enabled_abilities={"send_email", "send_reply", "invite_to_event", "answer_invite"},
    )
    # Same tool selection by meaning as the app.
    from orion.meaning import shared_embedder
    from orion.tools.selector import ToolSelector

    selector = ToolSelector(shared_embedder().embed)
    # Memory: a throwaway store with a few known facts, never your real memory.
    from orion.memory import MemoryStore, register_memory

    memory = MemoryStore(LOGS / "evals" / "memory", embed=shared_embedder().embed)
    memory.delete_all()
    for fact in EVAL_FACTS:
        memory.add(fact)
    register_memory(registry, memory)
    # Clicking, drawing and vision see a pretend window and a pretend picture, never your screen.
    from orion.tools import register_card_tools, register_news, register_screen_tools, register_whatsapp
    from orion.tools.ui_control import Clicker, Element
    from orion.tools.vision import Vision
    from orion.tools.whatsapp import WhatsApp

    names = ["Play", "Pause", "Next", "File", "Save As", "Export", "Bold", "Insert", "Table", "Send"]
    fake_window = [Element(n, "ButtonControl", (10, 10 + 40 * i, 90, 40 + 40 * i)) for i, n in enumerate(names)]
    register_screen_tools(
        registry,
        cfg.brain.base_url,
        clicker=Clicker(foreground=lambda: (1, 0, "spotify", ""), elements=lambda _h: fake_window),
        vision=Vision(
            cfg.brain.base_url,
            grab=lambda: (__import__("PIL.Image", fromlist=["new"]).new("RGB", (64, 64)), "Photos"),
            post=lambda _url, _body: {"message": {"content": "A photo of a golden retriever puppy on grass."}},
        ),
    )
    places = {"pune": (18.52, 73.86, "India"), "mumbai": (19.07, 72.88, "India"), "delhi": (28.61, 77.21, "India")}
    register_card_tools(
        registry,
        find_place=lambda n: (
            {"name": n.title(), "latitude": places[n.lower()][0], "longitude": places[n.lower()][1], "country": "India"}
            if n.lower() in places
            else None
        ),
    )
    # News from a fixed pretend feed, and a WhatsApp that opens nothing.
    feed = (
        '<?xml version="1.0"?><rss><channel>'
        "<item><title>Chandrayaan-4 lands near the Moon's south pole</title></item>"
        "<item><title>Sensex closes at a record high after the RBI policy</title></item>"
        "</channel></rss>"
    )
    register_news(registry, ["bbc"], get=lambda _url: feed)
    register_whatsapp(registry, WhatsApp(open_link=lambda _link: None, contacts=lambda: {"mom": "+91 98765 43210"}))
    results = []
    try:
        only = [a for a in sys.argv[1:] if not a.startswith("-")]
        for case in load_cases():
            if only and not any(word in case.id for word in only):
                continue
            # A fresh conversation per case, so cases don't influence each other.
            tools = RecordingTools(gatekeeper)
            gatekeeper.enabled_abilities = (
                {"send_email", "send_reply", "invite_to_event", "answer_invite"} if case.sending else set()
            )
            tools.new_turn()  # as the app does per request: no skill left running from the case before
            tools.selector = selector
            registry.services["mail"].summarize = lambda text, t=tools: read_untrusted(brain, t.masker.mask, text)
            conv = Conversation(
                brain=brain,
                tools=tools,
                mask=tools.masker.mask,  # same masking as the app
                mail_connected=True,
                mail_send=case.sending,
                mail_invite=case.sending,
                memory_for=lambda q: [f.text for f in memory.for_question(q)],
            )
            try:
                reply, timing = conv.ask(case.input)
            except BrainError:  # as the app does: one more try (a small brain sometimes writes broken tool JSON)
                conv.history.clear()
                try:
                    reply, timing = conv.ask(case.input)
                except BrainError as exc:
                    reply, timing = "", None
                    brain_failed = f"the brain failed twice: {str(exc)[:120]}"
            if timing is None:
                problems, first = [brain_failed], None
            else:
                problems = score(case, reply, timing.first_text, tools_used=tools.used, actions_done=tools.acted)
                first = timing.first_text
            results.append(
                {
                    "id": case.id,
                    "input": case.input,
                    "reply": reply,
                    "first_text": first,
                    "tools": tools.used,
                    "acted": tools.acted,
                    "problems": problems,
                }
            )
            print(f"  {'PASS' if not problems else 'FAIL'}  {case.id}", flush=True)
    finally:
        memory.close()
        server.stop()

    print()
    print(summarize(results))
    out = LOGS / "evals"
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"evals-{datetime.now():%Y%m%d-%H%M%S}.json"
    path.write_text(
        json.dumps({"model": cfg.brain.model, "results": results}, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"\nFull replies saved to {path.relative_to(LOGS.parent)}")
    return 0 if all(not r["problems"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
