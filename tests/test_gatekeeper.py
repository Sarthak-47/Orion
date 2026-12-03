"""The gatekeeper is ORION's most important code: every rule is tested here."""

import pytest

from orion.safety import ActionRequest, AuditLog, Gatekeeper, Level, RateLimiter, Tier, ToolRegistry
from orion.safety.gatekeeper import Status


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def world(tmp_path):
    reg = ToolRegistry()
    calls: list[str] = []

    @reg.tool(Tier.READ, description="Tell the time")
    def get_time() -> str:
        calls.append("get_time")
        return "10:00"

    @reg.tool(Tier.LOCAL, sensitive_args=frozenset({"app"}))
    def open_app(app: str) -> str:
        calls.append(f"open_app:{app}")
        return f"opened {app}"

    @reg.tool(Tier.OUTWARD, sensitive_args=frozenset({"to"}), rate_limit=(2, 3600))
    def send_email(to: str, subject: str, body: str) -> str:
        calls.append(f"send_email:{to}")
        return "sent"

    @reg.tool(Tier.NEVER)
    def pay(amount: int) -> str:
        calls.append("pay")
        return "paid"

    @reg.tool(Tier.LOCAL, needs_enabling=True)
    def run_shell(command: str) -> str:
        calls.append("run_shell")
        return "ran"

    @reg.tool(Tier.LOCAL, dry_run=True)
    def tidy_downloads() -> str:
        calls.append("tidy_downloads")
        return "tidied"

    @reg.tool(Tier.READ)
    def broken() -> str:
        raise OSError("disk on fire")

    audit = AuditLog(folder=tmp_path / "audit")
    clock = Clock()
    answers: list[bool] = []
    asked: list[str] = []

    def confirmer(request, tool, reason):
        asked.append(reason)
        return answers.pop(0) if answers else False

    gk = Gatekeeper(reg, audit, confirmer=confirmer, limiter=RateLimiter(clock=clock))
    return gk, calls, answers, asked, audit, clock


def run(gk, tool, untrusted=(), **args):
    return gk.run(ActionRequest(tool, args, untrusted_args=frozenset(untrusted)))


def email(**over):
    return {"to": "a@b.com", "subject": "Hi", "body": "Secret plans", **over}


# -- tiers ---------------------------------------------------------------


def test_tier0_runs_right_away(world):
    gk, calls, *_ = world
    result = run(gk, "get_time")
    assert result.status == Status.DONE and result.output == "10:00"
    assert calls == ["get_time"]


def test_tier1_runs_right_away(world):
    gk, calls, *_ = world
    assert run(gk, "open_app", app="notepad").status == Status.DONE
    assert calls == ["open_app:notepad"]


def test_tier2_is_blocked_without_confirmation(world):
    """Phase 1b's "done when": a fake Tier 2 tool never runs without a yes."""
    gk, calls, answers, asked, *_ = world
    result = run(gk, "send_email", **email())
    assert result.status == Status.DENIED
    assert calls == []
    assert asked, "the user must have been asked"


def test_tier2_runs_when_confirmed(world):
    gk, calls, answers, *_ = world
    answers.append(True)
    assert run(gk, "send_email", **email()).status == Status.DONE
    assert calls == ["send_email:a@b.com"]


def test_default_confirmer_denies_everything(tmp_path):
    reg = ToolRegistry()
    reg.tool(Tier.OUTWARD)(lambda: "x")
    gk = Gatekeeper(reg, AuditLog(folder=tmp_path))
    assert gk.run(ActionRequest("<lambda>")).status == Status.DENIED


def test_tier3_is_always_blocked_even_if_confirmed(world):
    gk, calls, answers, asked, *_ = world
    answers.append(True)
    result = run(gk, "pay", amount=100)
    assert result.status == Status.BLOCKED
    assert calls == [] and asked == []


# -- other blocks ----------------------------------------------------------


def test_unknown_tool_is_blocked(world):
    gk, *_ = world
    assert run(gk, "format_c_drive").status == Status.BLOCKED


def test_unexpected_arguments_are_blocked(world):
    gk, calls, *_ = world
    assert run(gk, "open_app", app="x", as_admin=True).status == Status.BLOCKED
    assert calls == []


def test_switched_off_ability_is_blocked_until_enabled(world):
    gk, calls, *_ = world
    assert run(gk, "run_shell", command="dir").status == Status.BLOCKED
    gk.enabled_abilities.add("run_shell")
    assert run(gk, "run_shell", command="dir").status == Status.DONE
    assert calls == ["run_shell"]


def test_kill_switch_blocks_everything_until_resumed(world):
    gk, calls, *_ = world
    gk.halt()
    assert run(gk, "get_time").status == Status.BLOCKED
    gk.resume()
    assert run(gk, "get_time").status == Status.DONE


def test_kill_switch_during_confirmation_still_blocks(world):
    gk, calls, answers, *_ = world

    def confirm_then_kill(request, tool, reason):
        gk.halt()
        return True

    gk.confirmer = confirm_then_kill
    assert run(gk, "send_email", **email()).status == Status.BLOCKED
    assert calls == []


# -- untrusted data ----------------------------------------------------------


def test_untrusted_value_in_sensitive_arg_forces_ask(world):
    gk, calls, answers, asked, *_ = world
    verdict = gk.check(ActionRequest("open_app", {"app": "evil"}, untrusted_args=frozenset({"app"})))
    assert verdict.level == Level.ASK
    assert "not from you" in verdict.reason
    assert run(gk, "open_app", untrusted=("app",), app="evil").status == Status.DENIED
    assert calls == []


def test_untrusted_value_in_non_sensitive_arg_is_fine(world):
    gk, *_ = world
    req = ActionRequest("send_email", email(), untrusted_args=frozenset({"subject"}))
    assert gk.check(req).level == Level.ASK  # still Tier 2, but for the tier reason
    assert "not from you" not in gk.check(req).reason


# -- rate limits, dry run, errors ------------------------------------------


def test_rate_limit_blocks_after_limit_and_resets(world):
    gk, calls, answers, _, _, clock = world
    answers.extend([True, True, True])
    assert run(gk, "send_email", **email()).status == Status.DONE
    assert run(gk, "send_email", **email()).status == Status.DONE
    blocked = run(gk, "send_email", **email())
    assert blocked.status == Status.BLOCKED and "2 times per hour" in blocked.reason
    clock.t += 3601
    assert run(gk, "send_email", **email()).status == Status.DONE


def test_dry_run_describes_instead_of_acting(world):
    gk, calls, *_ = world
    result = run(gk, "tidy_downloads")
    assert result.status == Status.DRY_RUN and "Would run tidy_downloads" in result.output
    assert calls == []


def test_tool_error_is_caught_and_reported(world):
    gk, *_ = world
    result = run(gk, "broken")
    assert result.status == Status.ERROR and "disk on fire" in result.reason


# -- audit -----------------------------------------------------------------


def test_every_step_is_logged_without_private_text(world):
    gk, calls, answers, _, audit, _ = world
    answers.append(True)
    run(gk, "send_email", **email(to="boss@work.com", body="I quit, call me at 9876543210"))
    entries = audit.entries()
    assert [e["event"] for e in entries] == ["check", "confirm", "done"]
    check = entries[0]
    assert check["verdict"] == "ask"
    assert check["args"]["body"] == "[29 chars]"  # private: only the length
    assert "I quit" not in str(entries)
    assert check["args"]["to"] == "boss@work.com"


def test_registry_rejects_duplicate_names():
    reg = ToolRegistry()
    reg.tool(Tier.READ, name="x")(lambda: 1)
    with pytest.raises(ValueError):
        reg.tool(Tier.READ, name="x")(lambda: 2)
