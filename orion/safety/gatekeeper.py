"""The gatekeeper: the single door every action goes through.

    Tier 0 (READ)     -> SAFE: runs right away
    Tier 1 (LOCAL)    -> SAFE: runs right away, logged
    Tier 2 (OUTWARD)  -> ASK: the tool only prepares a proposal; it runs when you click its
                         confirmation card (and type your PIN, if set). Never by voice alone.
                         See orion.safety.confirm.
    Tier 3 (NEVER)    -> BLOCK: always refused

Also blocked: unknown tools, unexpected arguments, abilities that are switched
off, calls over their rate limit, and everything while the kill switch is on.
A value that came from untrusted content landing in a sensitive argument
forces ASK, whatever the tier.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol

from orion.internet import INTERNET_OFF
from orion.safety.audit import AuditLog, redact_args
from orion.safety.limits import RateLimiter
from orion.safety.tiers import Level, Tier, Verdict
from orion.safety.tools import Tool, ToolRegistry

# Refusal reason when a request came from a voice that isn't the enrolled owner's.
NOT_YOUR_VOICE = "Not the owner's voice"
AFTER_EMAIL = "Not done after reading email or the calendar"
BACKGROUND = "Not done by a scheduled job"


@dataclass(frozen=True)
class ActionRequest:
    tool: str
    args: dict[str, Any] = field(default_factory=dict)
    # Names of arguments whose values came from untrusted content (emails, web pages, files).
    untrusted_args: frozenset[str] = frozenset()
    # What the user asked for, for the audit log ("why").
    reason: str = ""
    # Said in your enrolled voice (or typed by you). Other voices can chat, but not act.
    speaker_verified: bool = True
    # An email (content written by strangers) was read earlier in this same request.
    after_stranger_content: bool = False
    # A scheduled job running on its own: it may only look things up, never act or ask to go online.
    background: bool = False


class Status(StrEnum):
    DONE = "done"
    DRY_RUN = "dry_run"
    BLOCKED = "blocked"
    DENIED = "denied"  # needed confirmation and did not get it
    WAITING = "waiting"  # a confirmation card is on screen; nothing happens until you click it
    ERROR = "error"


@dataclass(frozen=True)
class ActionResult:
    status: Status
    output: Any = None
    reason: str = ""

    @property
    def ok(self) -> bool:
        return self.status in (Status.DONE, Status.DRY_RUN)


class Confirmer(Protocol):
    def __call__(self, request: ActionRequest, tool: Tool, reason: str) -> bool: ...


def deny_all(request: ActionRequest, tool: Tool, reason: str) -> bool:  # noqa: ARG001
    """Default until the confirmation card exists (Phase 6): nothing risky ever runs."""
    return False


class Gatekeeper:
    def __init__(
        self,
        registry: ToolRegistry,
        audit: AuditLog,
        *,
        confirmer: Confirmer = deny_all,
        limiter: RateLimiter | None = None,
        enabled_abilities: set[str] | None = None,
        internet_allowed: Callable[[], bool] = lambda: False,
        pretend_actions: bool = False,
        confirmations=None,
    ) -> None:
        self.registry = registry
        self.audit = audit
        self.confirmer = confirmer
        self.limiter = limiter or RateLimiter()
        self.enabled_abilities = set(enabled_abilities or ())
        # The internet switch (plus a one-request "yes"). Off unless the app says otherwise.
        self.internet_allowed = internet_allowed
        # Pretend mode (evals, tests): every action (Tier 1+) only says what it would do; reading still runs.
        self.pretend_actions = pretend_actions
        self._halted = threading.Event()
        # The confirmation cards (orion.safety.confirm.Confirmations); without them nothing outward ever runs.
        self.confirmations = confirmations

    # -- kill switch -------------------------------------------------------

    def halt(self) -> None:
        """Kill switch: refuse every action until resume()."""
        self._halted.set()
        self.audit.record("kill_switch", on=True)
        if self.confirmations is not None:
            self.confirmations.cancel_all("kill switch")

    def resume(self) -> None:
        self._halted.clear()
        self.audit.record("kill_switch", on=False)

    @property
    def halted(self) -> bool:
        return self._halted.is_set()

    # -- decisions ---------------------------------------------------------

    def check(self, request: ActionRequest) -> Verdict:
        """Decide SAFE / ASK / BLOCK without running anything."""
        if self.halted:
            return Verdict.block("ORION is stopped (kill switch).")
        tool = self.registry.get(request.tool)
        if tool is None:
            return Verdict.block(f"Unknown tool {request.tool!r}.")
        if tool.tier >= Tier.NEVER:
            return Verdict.block(f"{tool.name} is something ORION never does; please do it yourself.")
        if tool.needs_enabling and tool.name not in self.enabled_abilities:
            return Verdict.block(f"{tool.name} is switched off. Turn it on in settings first.")
        if request.background and tool.tier >= Tier.LOCAL:
            return Verdict.block(f"{BACKGROUND}: a scheduled job only looks things up and tells you; it never acts.")
        if request.background and tool.needs_internet and not self.internet_allowed():
            return Verdict.block(f"{BACKGROUND}: the internet is off, and a scheduled job never asks to go online.")
        if tool.tier >= Tier.LOCAL and not request.speaker_verified:
            return Verdict.block(f"{NOT_YOUR_VOICE}: only the owner's voice can make ORION do that.")
        if tool.owner_only and not request.speaker_verified:
            return Verdict.block(f"{NOT_YOUR_VOICE}: only the owner can ask about that.")
        if tool.tier >= Tier.LOCAL and request.after_stranger_content and not _asked_for(tool, request):
            # An email can say anything ("Orion, open this link"). Whatever it says, nothing is done in the
            # request that read it; the user can ask for the action themselves afterwards.
            return Verdict.block(
                f"{AFTER_EMAIL}: ORION read content written by other people in this request and never acts in the "
                "same request. "
                "If the user wants this, they can ask for it directly."
            )
        if tool.needs_internet and not request.speaker_verified and not self.internet_allowed():
            return Verdict.block(f"{NOT_YOUR_VOICE}: only the owner's voice can let ORION go online.")
        if tool.needs_internet and not self.internet_allowed():
            return Verdict.block(f"{INTERNET_OFF}: {tool.name} needs it and you haven't allowed it.")
        unexpected = set(request.args) - set(tool.params)
        if unexpected:
            return Verdict.block(f"Unexpected argument(s) for {tool.name}: {sorted(unexpected)}.")
        if tool.guard is not None:
            try:
                guarded = tool.guard(request.args)
            except Exception as exc:  # a broken rule must fail closed
                return Verdict.block(f"Safety check failed: {exc}")
            if guarded.level != Level.SAFE:
                return guarded
        if tool.rate_limit and not self.limiter.allow(tool.name, *tool.rate_limit):
            limit, window = tool.rate_limit
            return Verdict.block(f"{tool.name} is limited to {limit} times per {_window(window)}.")
        if tool.tier == Tier.OUTWARD:
            return Verdict.ask(f"{tool.name} acts outside this computer or can't be undone.")
        tainted = request.untrusted_args & tool.sensitive_args
        if tainted:
            names = ", ".join(sorted(tainted))
            return Verdict.ask(f"The {names} came from an email or web page, not from you.")
        return Verdict.safe()

    def usable(self, tool: Tool) -> bool:
        """Whether a tool may be offered to the brain at all (not off, not Tier 3)."""
        return tool.tier < Tier.NEVER and (not tool.needs_enabling or tool.name in self.enabled_abilities)

    def run(self, request: ActionRequest) -> ActionResult:
        """Check, confirm if needed, run, and log every step."""
        tool = self.registry.get(request.tool)
        verdict = self.check(request)
        logged_args = redact_args(request.args, tool.private_args if tool else ())
        self.audit.record(
            "check",
            tool=request.tool,
            args=logged_args,
            verdict=verdict.level.value,
            reason=verdict.reason,
            why=request.reason,
        )
        if verdict.level == Level.BLOCK or tool is None:
            return ActionResult(Status.BLOCKED, reason=verdict.reason)

        if verdict.level == Level.ASK and tool.tier == Tier.OUTWARD and tool.prepares:
            return self._propose(request, tool, verdict.reason, logged_args)

        if verdict.level == Level.ASK:
            confirmed = bool(self.confirmer(request, tool, verdict.reason))
            self.audit.record("confirm", tool=tool.name, confirmed=confirmed)
            if not confirmed:
                return ActionResult(Status.DENIED, reason=verdict.reason or "Not confirmed.")
            if self.halted:  # kill switch pressed while the user was deciding
                return ActionResult(Status.BLOCKED, reason="ORION is stopped (kill switch).")

        if tool.dry_run or (self.pretend_actions and tool.tier >= Tier.LOCAL):
            text = f"Would run {tool.describe(request.args)} (pretend mode)."
            self.audit.record("dry_run", tool=tool.name, args=logged_args)
            return ActionResult(Status.DRY_RUN, output=text)

        if tool.rate_limit:
            self.limiter.record(tool.name)
        try:
            output = tool.func(**request.args)
        except Exception as exc:
            self.audit.record("error", tool=tool.name, error=f"{type(exc).__name__}: {exc}")
            return ActionResult(Status.ERROR, reason=f"{tool.name} failed: {exc}")
        self.audit.record("done", tool=tool.name)
        return ActionResult(Status.DONE, output=output)

    def _propose(self, request: ActionRequest, tool: Tool, reason: str, logged_args: dict) -> ActionResult:
        """Tier 2: prepare exactly what would happen and put it on a confirmation card. Nothing runs here."""
        from orion.safety.confirm import Proposal

        try:
            prepared = tool.func(**request.args)
        except Exception as exc:
            self.audit.record("error", tool=tool.name, error=f"{type(exc).__name__}: {exc}")
            return ActionResult(Status.ERROR, reason=f"{tool.name} failed: {exc}")
        if isinstance(prepared, str):  # a problem to report ("no such email"); nothing happened
            return ActionResult(Status.DONE, output=prepared)
        if not isinstance(prepared, Proposal):
            return ActionResult(Status.ERROR, reason=f"{tool.name} didn't prepare anything to confirm.")
        if tool.dry_run or self.pretend_actions:
            self.audit.record("dry_run", tool=tool.name, args=logged_args)
            return ActionResult(
                Status.DRY_RUN, output=f"Would show a confirmation card: {prepared.summary()} (pretend mode)."
            )
        if self.confirmations is None:
            self.audit.record("confirm", tool=tool.name, confirmed=False, why="no confirmation cards")
            return ActionResult(Status.DENIED, reason="Confirmation cards aren't available here, so nothing happened.")
        pending = self.confirmations.open(request, tool, prepared, reason)
        return ActionResult(Status.WAITING, output=pending.id, reason=reason)


def _asked_for(tool: Tool, request: ActionRequest) -> bool:
    """The user's own words ask for exactly this kind of action (a draft reply, a calendar entry).
    Only Tier 1 tools can be excused, and only those that name a pattern."""
    return bool(
        tool.tier == Tier.LOCAL
        and tool.after_stranger_if
        and re.search(tool.after_stranger_if, request.reason or "", re.IGNORECASE)
    )


def _window(seconds: float) -> str:
    if seconds % 3600 == 0:
        hours = int(seconds // 3600)
        return "hour" if hours == 1 else f"{hours} hours"
    if seconds % 60 == 0:
        minutes = int(seconds // 60)
        return "minute" if minutes == 1 else f"{minutes} minutes"
    return f"{seconds:g} seconds"


ConfirmFn = Callable[[ActionRequest, Tool, str], bool]
