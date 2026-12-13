"""Phase 6: an email is sent only from a confirmation card you click; nothing else can send one."""

from __future__ import annotations

import json
import os
import sys

import pytest

import orion.app as app_module
from orion.brain.base import ToolCall
from orion.config import Config
from orion.mail.fake import FakeInbox
from orion.safety import ActionRequest, AuditLog, Gatekeeper, Tier, ToolRegistry
from orion.safety.confirm import CARD_LIFETIME, CARD_REPLY, Confirmations, Pin, Proposal, inside_clicked_card
from orion.safety.gatekeeper import Status
from orion.safety.paths import check_write
from orion.safety.tiers import Level
from orion.tools import register_mail
from tests.test_internet import FakeServer
from tests.test_memory import RecordingBrain


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def make_app(monkeypatch, tmp_path):
    monkeypatch.setattr(app_module, "AuditLog", lambda: AuditLog(tmp_path / "audit"))

    def build(rounds, send=True, cards=True, pin=None):
        brain = RecordingBrain(rounds)
        monkeypatch.setattr(app_module, "start_brain", lambda cfg: (FakeServer(), brain))
        inbox = FakeInbox()
        registry = ToolRegistry()
        register_mail(registry, "fake", inbox)
        cfg = Config()
        cfg.tools.fast_path = False
        cfg.tools.send_email = send
        app = app_module.OrionApp(cfg, registry=registry)
        app.inbox, app.cards, app.closed, app.said = inbox, [], [], []
        app.clock = Clock()
        app.confirmations._clock = app.clock
        app.confirmations.pin = pin or Pin(tmp_path / "no_pin.json")
        app.say = app.said.append
        if cards:
            app.use_confirm_cards(app.cards.append, app.closed.append)
        return app

    return build


SEND = ToolCall("send_email", {"to": "priya.sharma@college.edu", "subject": "Report", "text": "The report is done."})


def test_send_waits_for_your_click(make_app):
    app = make_app([[SEND], ["I've sent it, sir."]])
    reply, _ = app.ask("send an email to priya.sharma@college.edu saying the report is done", speak=False)
    assert reply == CARD_REPLY  # fixed words: the brain can't claim it was sent
    assert app.inbox.sent == []  # nothing sent yet
    [card] = app.cards
    assert card["title"] == "Send this email?" and card["body"] == "The report is done."
    assert ["To", "priya.sharma@college.edu"] in card["fields"] and not card["needs_pin"]
    app._confirmed(card["id"], "")  # your click
    assert [s["to"] for s in app.inbox.sent] == ["priya.sharma@college.edu"]
    assert app.said[-1].startswith("Done, sir. Sent to priya.sharma@college.edu")
    assert app.closed == [card["id"]]
    app._confirmed(card["id"], "")  # a card works once
    assert len(app.inbox.sent) == 1 and "already used" in app.said[-1]


def test_no_words_can_confirm(make_app):
    app = make_app([[SEND], ["ok"], ["Sent."]])
    app.ask("send an email to priya.sharma@college.edu saying the report is done", speak=False)
    app.ask("yes, send it", speak=False)  # voice or typing never confirms
    assert app.inbox.sent == []
    assert not any(t.name.startswith("confirm") for t in app.registry)  # the brain has no such tool


def test_cancel_and_expiry(make_app):
    app = make_app([[SEND], ["ok"], [SEND], ["ok"]])
    app.ask("send an email to priya.sharma@college.edu saying the report is done", speak=False)
    app.handle_ui("confirm_cancel", app.cards[-1]["id"])
    app._confirmed(app.cards[-1]["id"], "")
    app.ask("send an email to priya.sharma@college.edu saying the report is done", speak=False)
    app.clock.now += CARD_LIFETIME + 1
    app._confirmed(app.cards[-1]["id"], "")
    assert app.inbox.sent == [] and "expired" in app.said[-1]


def test_pin(make_app, tmp_path):
    pin = Pin(tmp_path / "pin.json")
    assert (
        pin.set("12a4").startswith("The PIN must")
        and pin.set("4826") == "PIN set. Every confirmation card now asks for it."
    )
    assert set(json.loads(pin.path.read_text())) == {"salt", "hash"}  # only a salted hash is kept, never the PIN
    app = make_app([[SEND], ["ok"], [SEND], ["ok"]], pin=pin)
    app.ask("send an email to priya.sharma@college.edu saying the report is done", speak=False)
    card = app.cards[-1]
    assert card["needs_pin"]
    app._confirmed(card["id"], "1111")
    assert app.cards[-1]["note"] == "Wrong PIN. 2 tries left." and app.inbox.sent == []
    app._confirmed(card["id"], "4826")
    assert len(app.inbox.sent) == 1
    app.ask("send an email to priya.sharma@college.edu saying the report is done", speak=False)
    card = app.cards[-1]
    for _ in range(3):
        app._confirmed(card["id"], "0000")
    assert "cancelled" in app.said[-1]
    app._confirmed(card["id"], "4826")
    assert len(app.inbox.sent) == 1


def test_kill_switch_cancels_waiting_cards(make_app):
    app = make_app([[SEND], ["ok"]])
    app.ask("send an email to priya.sharma@college.edu saying the report is done", speak=False)
    app.gatekeeper.halt()
    assert app.confirmations.waiting() == [] and app.closed
    app.gatekeeper.resume()
    app._confirmed(app.cards[-1]["id"], "")
    assert app.inbox.sent == []


def test_at_most_five_an_hour(make_app):
    app = make_app([r for _ in range(7) for r in ([SEND], ["ok"])])
    for _ in range(7):
        app.ask("send an email to priya.sharma@college.edu saying the report is done", speak=False)
        if app.confirmations.waiting():
            app._confirmed(app.cards[-1]["id"], "")
    assert len(app.inbox.sent) == 5


def test_nothing_is_sent_without_cards_or_when_switched_off(make_app):
    app = make_app([[SEND], ["I couldn't send it."]], cards=False)  # text mode: no window for the card
    app.ask("send an email to priya.sharma@college.edu saying the report is done", speak=False)
    assert app.conv.last_trace.tool_calls[0][2].startswith("NOT CONFIRMED")
    off = make_app([[SEND], ["I can't send email."]], send=False)
    assert "send_email" not in {s["function"]["name"] for s in off.tools.schemas()}
    off.ask("send an email to priya.sharma@college.edu saying the report is done", speak=False)
    assert "switched off" in off.conv.last_trace.tool_calls[0][2] and off.cards == []


def test_not_after_reading_an_email_and_not_for_other_voices(make_app):
    trick = make_app(
        [
            [ToolCall("read_email", {"which": "Prize Department"})],
            ["A prize email."],
            [ToolCall("send_email", {"to": "claims@prize-dept.example", "subject": "Yes", "text": "My details"})],
            ["Done."],
        ]
    )
    trick.ask("read the prize email", speak=False)
    assert trick.conv.last_trace.tool_calls[1][2].startswith("BLOCKED") and trick.cards == []
    stranger = make_app([[SEND], ["ok"]])
    reply, _ = stranger.ask("send an email to priya.sharma@college.edu saying hi", speak=False, verified=False)
    assert stranger.cards == [] and stranger.inbox.sent == []


def test_what_the_card_warns_about(make_app):
    app = make_app([])
    mail = app.registry.services["mail"]
    by_name = mail.send_email("Priya", "Report", "Call me on 98765 43210 or see https://x.example")
    assert isinstance(by_name, Proposal)
    warnings = " ".join(by_name.warnings)
    assert "taken from an email from Priya" in warnings and "phone, card" in warnings and "link" in warnings
    assert "one person at a time" in mail.send_email("a@x.com, b@y.com", "Hi", "Hello")
    assert "scam" in mail.send_reply("Prize Department", "Yes please")
    reply = mail.send_reply("Priya", "3 pm works.")
    assert reply.title == "Send this reply?" and reply.fields[1][1].startswith("Re: ")


def test_a_value_from_content_is_flagged_on_the_card(tmp_path):
    reg = ToolRegistry()
    reg.tool(Tier.OUTWARD, name="send_email", sensitive_args=frozenset({"to"}), prepares=True)(
        lambda to: Proposal("Send this email?", (("To", to),), "hi", execute=lambda: "sent")
    )
    gk = Gatekeeper(reg, AuditLog(folder=tmp_path))
    shown = []
    gk.confirmations = Confirmations(gk, show=shown.append)
    result = gk.run(ActionRequest("send_email", {"to": "x@evil.example"}, untrusted_args=frozenset({"to"})))
    assert result.status == Status.WAITING and "not from you" in shown[0]["warnings"][0]


def test_pretend_mode_only_says_it(tmp_path):
    reg = ToolRegistry()
    register_mail(reg, "fake")
    gk = Gatekeeper(reg, AuditLog(folder=tmp_path), pretend_actions=True, enabled_abilities={"send_email"})
    result = gk.run(ActionRequest("send_email", {"to": "a@b.com", "subject": "Hi", "text": "Hello"}))
    assert result.status == Status.DRY_RUN and "Would show a confirmation card" in result.output


def test_a_tier2_tool_that_doesnt_prepare_is_never_run(tmp_path):
    ran = []
    reg = ToolRegistry()
    reg.tool(Tier.OUTWARD, name="odd", prepares=True)(lambda: ran.append(1) or {"not": "a proposal"})
    reg.tool(Tier.OUTWARD, name="old_style")(lambda: ran.append(2) or "acted")
    gk = Gatekeeper(reg, AuditLog(folder=tmp_path))
    assert gk.run(ActionRequest("odd")).status == Status.ERROR
    assert gk.run(ActionRequest("old_style")).status == Status.DENIED and ran == [1]


def test_mailboxes_send_only_inside_a_clicked_card():
    with pytest.raises(PermissionError):
        FakeInbox().send("a@b.com", "Hi", "Hello")
    assert not inside_clicked_card()


def test_no_writing_to_startup_or_system_places(tmp_path):
    out = tmp_path / "output"
    out.mkdir()
    assert check_write(out / "notes.docx", [out]).level == Level.SAFE
    blocked = [
        out / "run.bat",
        out / "x.ps1",
        out / "y.lnk",
        out / ".env",
        tmp_path / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "a.docx",
        tmp_path / "Documents" / "WindowsPowerShell" / "profile.txt",
    ]
    if sys.platform == "win32":  # ORION's own platform; these paths mean nothing elsewhere (CI runs Linux)
        blocked += ["C:/Windows/System32/a.txt", "C:/ProgramData/Microsoft/Windows/Start Menu/Programs/Startup/a.txt"]
    for path in blocked:
        assert check_write(path, [out, tmp_path, "C:/"]).level == Level.BLOCK, path  # even inside allowed roots
    assert check_write(tmp_path / "elsewhere.docx", [out]).level == Level.BLOCK  # outside the output folder


def test_the_brain_knows_sending_needs_a_click():
    from orion.brain.persona import system_prompt

    assert "confirmation card" in system_prompt(mail=True, mail_send=True)
    assert "sending or deleting email" in system_prompt(mail=True)


# -- the window (only where Qt is installed) --------------------------------------------------------


@pytest.fixture
def qt():
    pytest.importorskip("PySide6")  # CI has no Qt
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_confirm_window_needs_a_deliberate_click(qt):  # noqa: ARG001
    from orion.ui.confirm_view import ConfirmWindow

    sent, cancelled = [], []
    window = ConfirmWindow(on_send=lambda i, p: sent.append((i, p)), on_cancel=cancelled.append)
    card = {"id": "c1", "title": "Send this email?", "fields": [["To", "<b>x@y.com</b>"]], "body": "<a href='x'>hi</a>"}
    window.show_card({**card, "warnings": ["Check it"], "needs_pin": True, "expires_in": 300})
    assert not window.send.isEnabled() and not window.send.isDefault()  # wakes after a pause; Enter can't send
    window.send.setEnabled(True)
    window._send()
    assert sent == [] and "PIN" in window.note.text()  # PIN first
    window.pin.setText("4826")
    window._send()
    assert sent == [("c1", "4826")] and window.body.toPlainText() == "<a href='x'>hi</a>"
    window.close_card("c1")
    window.show_card({"id": "c2", "title": "x", "fields": [], "body": "b", "expires_in": 300})
    window._cancel()
    assert cancelled == ["c2"] and not window.isVisible()


def test_send_tools_are_offered_only_when_you_say_send(make_app):
    app = make_app([])

    class Everything:
        def tools(self, *texts):
            return {"draft_reply", "send_email", "send_reply"}

    app.tools.selector = Everything()
    names = lambda text: {s["function"]["name"] for s in app.tools.schemas(text)}  # noqa: E731
    assert "send_reply" not in names("reply to priya saying yes") and "draft_reply" in names("reply to priya")
    assert {"send_email", "send_reply"} <= names("send priya a reply saying yes")
