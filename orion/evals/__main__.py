"""Run the evaluation suite against the real brain: python -m orion.evals"""

from __future__ import annotations

from orion.paths import LOGS, setup_local_env

setup_local_env()

import json  # noqa: E402
import sys  # noqa: E402
from datetime import datetime  # noqa: E402

from orion.app import start_brain  # noqa: E402
from orion.config import load_config  # noqa: E402
from orion.conversation import Conversation  # noqa: E402
from orion.evals import load_cases, score, summarize  # noqa: E402


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    cfg = load_config()
    server, brain = start_brain(cfg)
    results = []
    try:
        for case in load_cases():
            # A fresh conversation per case, so cases don't influence each other.
            conv = Conversation(brain=brain, name=cfg.assistant.name, user_title=cfg.assistant.user_title)
            reply, timing = conv.ask(case.input)
            problems = score(case, reply, timing.first_text)
            results.append(
                {
                    "id": case.id,
                    "input": case.input,
                    "reply": reply,
                    "first_text": timing.first_text,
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
