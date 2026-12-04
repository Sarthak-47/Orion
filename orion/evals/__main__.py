"""Run the evaluation suite against the real brain: python -m orion.evals"""

from __future__ import annotations

from orion.paths import LOGS, setup_local_env

setup_local_env()

import json  # noqa: E402
import sys  # noqa: E402
from datetime import datetime  # noqa: E402

from orion.app import GatedTools, start_brain  # noqa: E402
from orion.config import load_config  # noqa: E402
from orion.conversation import Conversation  # noqa: E402
from orion.evals import load_cases, score, summarize  # noqa: E402
from orion.safety import AuditLog, Gatekeeper  # noqa: E402
from orion.tools import build_registry  # noqa: E402
from orion.tools.reminders import Reminders  # noqa: E402


class RecordingTools(GatedTools):
    """ORION's real tools through the real gatekeeper, remembering which ones were used."""

    def __init__(self, gatekeeper: Gatekeeper) -> None:
        super().__init__(gatekeeper)
        self.used: list[str] = []

    def run(self, call, reason: str, context: str = "") -> str:
        self.used.append(call.name)
        return super().run(call, reason, context)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    cfg = load_config()
    server, brain = start_brain(cfg)
    # The evals test the weather tool, so they run with the internet allowed.
    gatekeeper = Gatekeeper(
        # Evals use their own reminder file, so they never touch your real reminders.
        build_registry(cfg.tools, reminders=Reminders(path=LOGS / "evals" / "reminders.json")),
        AuditLog(LOGS / "evals" / "audit"),
        internet_allowed=lambda: True,
        # Actions only say what they would do: an eval never opens, types, closes or creates anything.
        pretend_actions=True,
    )
    # Same tool selection by meaning as the app.
    from orion.meaning import shared_embedder
    from orion.tools.selector import ToolSelector

    selector = ToolSelector(shared_embedder().embed)
    results = []
    try:
        for case in load_cases():
            # A fresh conversation per case, so cases don't influence each other.
            tools = RecordingTools(gatekeeper)
            tools.selector = selector
            conv = Conversation(
                brain=brain,
                tools=tools,
                mask=tools.masker.mask,  # same masking as the app
            )
            reply, timing = conv.ask(case.input)
            problems = score(case, reply, timing.first_text, tools_used=tools.used)
            results.append(
                {
                    "id": case.id,
                    "input": case.input,
                    "reply": reply,
                    "first_text": timing.first_text,
                    "tools": tools.used,
                    "problems": problems,
                }
            )
            print(f"  {'PASS' if not problems else 'FAIL'}  {case.id}", flush=True)
    finally:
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
