"""ORION's running parts wired together: brain, voice, safety core, watchdog, Quiet mode."""

from __future__ import annotations

import threading
from collections.abc import Callable

from orion import __version__
from orion.brain.ollama import BrainError, OllamaBrain
from orion.brain.ollama_server import OllamaServer, is_running
from orion.config import Config
from orion.conversation import Conversation, Timing
from orion.safety import AuditLog, Gatekeeper, ToolRegistry
from orion.watchdog import Health, Watchdog

RESTARTING = "My brain is restarting, one moment."
BRAIN_DOWN = "Sorry, my brain isn't responding right now. Please check that Ollama works."


def start_brain(cfg: Config) -> tuple[OllamaServer, OllamaBrain]:
    print(f"Starting the brain ({cfg.brain.model}) ...")
    server = OllamaServer(cfg.brain)
    server.start()
    if not server.has_model():
        print(f"  {cfg.brain.model} is not downloaded yet; downloading into ./models/ollama")
        server.pull_model()
    brain = OllamaBrain(cfg.brain)
    brain.warm_up()
    return server, brain


class OrionApp:
    def __init__(self, cfg: Config, speaker=None, registry: ToolRegistry | None = None) -> None:
        self.cfg = cfg
        self.speaker = speaker
        self.audit = AuditLog()
        self.audit.prune()
        self.registry = registry or ToolRegistry()
        self.gatekeeper = Gatekeeper(self.registry, self.audit)
        self.server, self.brain = start_brain(cfg)
        self.conv = Conversation(
            brain=self.brain,
            voice=speaker,
            name=cfg.assistant.name,
            user_title=cfg.assistant.user_title,
            history_turns=cfg.brain.history_turns,
            on_text=lambda chunk: print(chunk, end="", flush=True),
        )
        self._quiet = threading.Event()
        self.watchdog = Watchdog(
            is_healthy=lambda: is_running(cfg.brain),
            restart=self._restart_brain,
            on_event=self._on_watchdog,
        )
        self.audit.record("start", version=__version__, model=cfg.brain.model)

    # -- lifecycle ---------------------------------------------------------

    def start_background(self) -> None:
        self.watchdog.start()

    def shutdown(self) -> None:
        self.watchdog.stop()
        self.audit.record("stop")
        if self.speaker is not None:
            self.speaker.close()
        self.server.stop()

    # -- talking -----------------------------------------------------------

    def say(self, text: str) -> None:
        """Speak a short system message (skipped in Quiet mode), and print it."""
        print(f"\n  [{self.cfg.assistant.name}] {text}")
        if self.speaker is not None and not self.quiet:
            self.speaker.say(text)

    def ask(
        self,
        text: str,
        turn_ended_at: float | None = None,
        cancelled: Callable[[], bool] = lambda: False,
        speak: bool = True,
    ) -> tuple[str, Timing] | None:
        """Ask the brain; if it has died, restart it, tell the user, and retry once."""
        for attempt in (1, 2):
            try:
                return self.conv.ask(text, turn_ended_at=turn_ended_at, cancelled=cancelled, speak=speak)
            except BrainError as exc:
                self.audit.record("brain_error", error=str(exc), attempt=attempt)
                if attempt == 2:
                    break
                # The watchdog announces "restarting" itself if the brain is really down.
                if self.watchdog.check_once() == Health.FAILED:
                    break
        self.say(BRAIN_DOWN)
        return None

    # -- Quiet mode and kill switch -----------------------------------------

    @property
    def quiet(self) -> bool:
        return self._quiet.is_set()

    def toggle_quiet(self) -> bool:
        """Quiet mode: ORION stops talking and ignores the talk key until toggled again."""
        if self._quiet.is_set():
            self._quiet.clear()
        else:
            self._quiet.set()
            if self.speaker is not None:
                self.speaker.stop()
        self.audit.record("quiet", on=self.quiet)
        return self.quiet

    def kill(self) -> None:
        """Kill switch: stop speaking, refuse every action, and quit."""
        if self.speaker is not None:
            self.speaker.stop()
        self.gatekeeper.halt()

    # -- watchdog ----------------------------------------------------------

    def _restart_brain(self) -> None:
        self.server.start()
        self.brain.warm_up()

    def _on_watchdog(self, status: str, detail: str) -> None:
        self.audit.record("watchdog", status=status, detail=detail)
        if status == "down":
            self.say(RESTARTING)
        elif status == "recovered":
            self.say("I'm back.")
        elif status == "failed":
            print(f"\n  [watchdog] {detail}")
