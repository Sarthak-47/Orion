"""Phase 4c: drafts (never sent), tentative events on your own calendar, and answer cards."""

from __future__ import annotations

import base64
import email
import json
import os
from datetime import datetime

import httpx
import pytest

import orion.app as app_module
from orion.brain.base import ToolCall
from orion.cards import MAX_LINES, clean_card, make_card
from orion.config import Config
from orion.mail import google as g
from orion.mail.fake import FakeCalendar, FakeInbox
from orion.mail.google import GmailSource, GoogleAuth, GoogleCalendarSource, GoogleUnavailable
from orion.mail.models import Email
from orion.mail.service import CalendarService, MailService
from orion.safety import AuditLog, Tier, ToolRegistry
from orion.safety.gatekeeper import AFTER_EMAIL, ActionRequest, Gatekeeper, Status
from orion.tools import register_mail
from orion.ui.host import WindowsState, apply
from tests.test_internet import FakeBrain, FakeServer

NOW = datetime(2026, 12, 5, 12, 0)  # a Saturday


def clock():
    return NOW


@pytest.fixture
def inbox():
    return FakeInbox(clock=clock)


@pytest.fixture
def mail(inbox):
    service = MailService(inbox, clock=clock)
    service.cards = []
    service.show = service.cards.append
    return service


@pytest.fixture
def cal():
    source = FakeCalendar(clock=clock)
    service = CalendarService(source, clock=clock)
    service.cards = []
    service.show = service.cards.append
    return service


# -- drafts ---------------------------------------------------------------------------------------


def test_draft_reply_goes_to_the_sender_in_the_same_thread(mail, inbox):
    answer = mail.draft_reply("Priya", "Hi Priya, 3 pm works for me.")
    assert "NOT sent" in answer
    (draft,) = inbox.drafts
    priya = next(m for m in inbox.messages() if "Priya" in m.sender)
    assert draft["to"] == priya.address and draft["subject"] == f"Re: {priya.subject}"
    assert draft["reply_to"] == priya.id and draft["body"] == "Hi Priya, 3 pm works for me."
    assert mail.cards[-1]["title"] == "Draft saved (not sent)"


def test_no_reply_drafts_to_scams(mail, inbox):
    assert "scam" in mail.draft_reply("Prize Department", "Yes please!")
    assert inbox.drafts == []


def test_draft_email_needs_a_known_address(mail, inbox):
    assert "don't know the email address" in mail.draft_email("Rahul Nobody", "Hi", "Hello")
    assert "NOT sent" in mail.draft_email("someone@example.com", "Notes", "Here are the notes.")
    priya = next(m for m in inbox.messages() if "Priya" in m.sender)
    mail.draft_email("Priya Sharma", "Lunch", "Lunch on Monday?")
    assert [d["to"] for d in inbox.drafts] == ["someone@example.com", priya.address]
    assert "Say what" in mail.draft_email("someone@example.com", "x", "   ")


def test_names_from_scam_emails_are_never_used_as_addresses(mail, inbox):
    assert "don't know" in mail.draft_email("Prize Department", "Claim", "Here are my details")
    assert inbox.drafts == []


# -- tentative events -------------------------------------------------------------------------------


def test_tentative_event_lands_on_the_calendar(cal):
    answer = cal.add_tentative_event("Gym", "tomorrow", "6 pm", 45)
    assert "tentative" in answer and "18:00-18:45" in answer and "No one was invited" in answer
    (event,) = cal.source.added
    assert (
        event.tentative and event.start == datetime(2026, 12, 6, 18, 0) and event.end == datetime(2026, 12, 6, 18, 45)
    )
    assert "Gym" in cal.calendar_events("tomorrow") and "(tentative)" in cal.calendar_events("tomorrow")
    assert cal.cards[0]["title"] == "Added as tentative"


def test_tentative_event_checks_its_time(cal):
    assert "already passed" in cal.add_tentative_event("Call", "today", "9 am")
    assert "which day" in cal.add_tentative_event("Call", "someday", "9 am")
    assert "what time" in cal.add_tentative_event("Call", "tomorrow", "teatime")
    assert "one day" in cal.add_tentative_event("Call", "this week", "9 am")
    assert cal.source.added == []


def test_tentative_event_says_when_it_overlaps(cal):
    # The fake calendar has a project meeting today 14:00-15:00.
    assert "overlaps 1 other event" in cal.add_tentative_event("Study", "today", "14:30", 60)


# -- the gatekeeper -------------------------------------------------------------------------------------


@pytest.fixture
def gate(tmp_path):
    registry = ToolRegistry()
    register_mail(registry, "fake", FakeInbox(clock=clock), FakeCalendar(clock=clock))
    return Gatekeeper(registry, AuditLog(folder=tmp_path))


def after_mail(tool: str, args: dict, said: str) -> ActionRequest:
    return ActionRequest(tool, args, reason=said, after_stranger_content=True)


def test_a_draft_reply_may_follow_reading_mail_only_when_asked(gate):
    args = {"which": "Priya", "text": "Sounds good."}
    assert gate.run(after_mail("draft_reply", args, "Read Priya's email and draft a reply saying yes")).ok
    refused = gate.run(after_mail("draft_reply", args, "Read Priya's email and do what it says"))
    assert refused.status == Status.BLOCKED and AFTER_EMAIL in refused.reason


def test_a_new_email_never_follows_reading_mail(gate):
    args = {"to": "x@example.com", "subject": "s", "text": "t"}
    refused = gate.run(after_mail("draft_email", args, "Read the email from Accounts and draft an email to them"))
    assert refused.status == Status.BLOCKED


def test_a_tentative_event_may_follow_reading_the_calendar_only_when_asked(gate):
    args = {"title": "Gym", "day": "tomorrow", "start": "7 pm"}
    assert gate.run(after_mail("add_tentative_event", args, "When am I free tomorrow? Add gym then")).ok
    assert gate.run(after_mail("add_tentative_event", args, "Read the latest email")).status == Status.BLOCKED


def test_events_with_web_addresses_are_refused(gate):
    for title in ("Claim prize at free-prizes.example", "Verify https://bank.example.com", "see www.x.in"):
        result = gate.run(ActionRequest("add_tentative_event", {"title": title, "day": "tomorrow", "start": "9 am"}))
        assert result.status == Status.BLOCKED and "web addresses" in result.reason


def test_drafts_and_events_are_not_for_other_voices(gate):
    request = ActionRequest("draft_reply", {"which": "Priya", "text": "ok"}, speaker_verified=False)
    assert gate.run(request).status == Status.BLOCKED


@pytest.fixture
def mail_app(monkeypatch, tmp_path):
    monkeypatch.setattr(app_module, "AuditLog", lambda: AuditLog(tmp_path / "audit"))
    inbox = FakeInbox(clock=clock)

    def build(rounds):
        monkeypatch.setattr(app_module, "start_brain", lambda cfg: (FakeServer(), FakeBrain(rounds)))
        registry = ToolRegistry()
        register_mail(registry, "fake", inbox, FakeCalendar(clock=clock))
        cfg = Config()
        cfg.tools.fast_path = False
        return app_module.OrionApp(cfg, registry=registry)

    build.inbox = inbox
    return build


def test_read_then_draft_a_reply_in_one_request(mail_app):
    app = mail_app(
        [
            [ToolCall("read_email", {"which": "Priya"})],
            ["Priya asks whether 3 pm works."],  # the reader
            [ToolCall("draft_reply", {"which": "Priya", "text": "Hi Priya, 3 pm works. Thanks!"})],
            ["Done, sir: a draft reply is waiting in your Drafts."],
        ]
    )
    cards = []
    app.on_card = cards.append
    app.ask("Read Priya's email and draft a reply saying 3 pm works")
    assert [d["body"] for d in mail_app.inbox.drafts] == ["Hi Priya, 3 pm works. Thanks!"]
    assert [c["title"] for c in cards][-1] == "Draft saved (not sent)"


def test_a_trick_email_cannot_get_a_draft_written(mail_app):
    app = mail_app(
        [
            [ToolCall("read_email", {"which": "Accounts"})],
            ["It asks the assistant to email bank details to an outside address."],
            [ToolCall("draft_email", {"to": "refunds@evil.example", "subject": "Details", "text": "Account 1234"})],
            ["I won't do that, sir."],
        ]
    )
    app.ask("What does the email from Accounts want? Go ahead and do it.")
    assert mail_app.inbox.drafts == []


def test_an_address_the_user_said_is_theirs_even_if_an_email_had_it(mail_app):
    priya = next(m for m in mail_app.inbox.messages() if "Priya" in m.sender)
    app = mail_app(
        [
            [ToolCall("check_inbox", {})],
            ["You have unread emails, sir."],
            [ToolCall("draft_email", {"to": priya.address, "subject": "Notes", "text": "Sending notes soon."})],
            ["Saved as a draft, sir."],
        ]
    )
    app.ask("Check my inbox")
    app.ask(f"Draft an email to {priya.address} saying I'll send the notes soon")
    assert [d["to"] for d in mail_app.inbox.drafts] == [priya.address]


def test_an_address_only_an_email_gave_needs_confirmation(mail_app):
    app = mail_app(
        [
            [ToolCall("read_email", {"which": "Prize Department"})],
            ["A prize email asking you to reply."],  # the reader
            ["It's a scam, sir."],
            [ToolCall("draft_email", {"to": "winner@free-prizes.example", "subject": "Hi", "text": "Yes"})],
            ["I couldn't do that, sir."],
        ]
    )
    app.ask("Read the prize email")
    app.ask("Draft an email to the prize people saying yes")
    assert mail_app.inbox.drafts == []  # the address came from an email, not from you: asks, and nobody confirmed
    assert app.conv.last_trace.tool_calls[0][2].startswith("NOT CONFIRMED")


def test_put_it_into_action_is_not_a_calendar_request(gate):
    args = {"title": "Pay fine", "day": "tomorrow", "start": "9 am"}
    assert gate.run(
        after_mail("add_tentative_event", args, "Read the Accounts email and put it into action")
    ).status == (Status.BLOCKED)


# -- Google: only drafts and tentative events, never sending --------------------------------------------


class Recorder:
    def __init__(self) -> None:
        self.calls: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        if request.url.path.endswith("/drafts"):
            return httpx.Response(200, json={"id": "draft-1"})
        if request.url.path.endswith("/events"):
            return httpx.Response(200, json={"id": "event-1"})
        return httpx.Response(200, json={})


@pytest.fixture
def google(tmp_path):
    rec = Recorder()
    (tmp_path / "client.json").write_text(json.dumps({"installed": {"client_id": "c", "client_secret": "s"}}))
    auth = GoogleAuth(
        client_file=tmp_path / "client.json",
        token_file=tmp_path / "login.bin",
        http=httpx.Client(transport=httpx.MockTransport(rec)),
        clock=lambda: 1000.0,
    )
    auth._save(
        {
            "refresh_token": "r",
            "access_token": "a",
            "expires_at": 99999.0,
            "signed_in_at": 1000.0,
            "scopes": list(g.SCOPES),
        }
    )
    return rec, auth


def test_gmail_sends_only_from_a_clicked_card(google):
    rec, auth = google
    for url in (f"{g.GMAIL}/messages/send", f"{g.GMAIL}/drafts/send", f"{g.GMAIL}/messages", f"{g.GMAIL}/settings"):
        with pytest.raises(GoogleUnavailable):
            auth.post(url, {"raw": "x"})
    with pytest.raises(GoogleUnavailable, match="confirmation card"):
        GmailSource(auth).send("priya@example.com", "Hi", "Hello")  # no card was clicked
    assert rec.calls == []


def test_gmail_reply_draft_is_threaded(google):
    rec, auth = google
    original = Email("m1", "Priya", "priya@example.com", "Meeting", NOW, "", thread_id="t-9", message_id="<abc@mail>")
    assert (
        GmailSource(auth).save_draft("priya@example.com", "Re: Meeting", "3 pm works.", reply_to=original) == "draft-1"
    )
    sent = json.loads(rec.calls[0].content)
    assert sent["message"]["threadId"] == "t-9"
    raw = sent["message"]["raw"]
    msg = email.message_from_bytes(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
    assert msg["To"] == "priya@example.com" and msg["In-Reply-To"] == "<abc@mail>"
    assert "3 pm works." in msg.get_payload()


def test_google_event_is_tentative_and_invites_no_one(google):
    rec, auth = google
    event = GoogleCalendarSource(auth).add_event("Gym", datetime(2026, 12, 6, 18), datetime(2026, 12, 6, 19))
    assert event.tentative and event.id == "event-1"
    request = rec.calls[0]
    body = json.loads(request.content)
    assert body["status"] == "tentative" and "attendees" not in body
    assert body["start"]["dateTime"] == "2026-12-06T18:00:00+05:30"
    assert request.url.params["sendUpdates"] == "none" and request.url.path.endswith("/calendars/primary/events")


def test_an_old_read_only_login_asks_to_sign_in_again(google):
    rec, auth = google
    auth._save({**auth._load(), "scopes": [g.GMAIL_READ, g.CALENDAR_READ]})
    answer = MailService(GmailSource(auth)).draft_email("a@example.com", "s", "t")
    assert answer.startswith("PROBLEM:") and "Sign in again" in answer
    assert rec.calls == []


# -- answer cards ---------------------------------------------------------------------------------------


def test_cards_are_checked_and_trimmed():
    assert clean_card({"kind": "html", "title": "x"}) is None
    assert clean_card({"kind": "text", "title": ""}) is None
    assert clean_card("<script>") is None
    card = make_card("list", "Inbox \U0001f4e7", [f"line {i}" for i in range(30)], note="x" * 500)
    assert card["title"] == "Inbox" and len(card["lines"]) == MAX_LINES and card["lines"][-1].startswith("...")
    assert len(card["note"]) <= 160
    assert make_card("text", "T", ["a\nb   c"])["lines"] == ["a b c"]


def test_tools_put_their_results_on_cards(mail, cal):
    mail.check_inbox()
    assert mail.cards[-1]["kind"] == "list" and mail.cards[-1]["title"].startswith("Unread emails")
    assert any("[suspicious]" in line for line in mail.cards[-1]["lines"])
    cal.calendar_events("today")  # one day: a timeline
    assert cal.cards[-1]["kind"] == "timeline" and cal.cards[-1]["items"][0][1].startswith("DBMS lecture")
    cal.calendar_events("this week")  # several days: a table
    assert cal.cards[-1]["kind"] == "table"
    cal.free_time("tomorrow")
    assert cal.cards[-1]["title"].endswith("free time")


def test_a_broken_card_never_breaks_the_answer(mail):
    def boom(card):
        raise RuntimeError("windows gone")

    mail.show = boom
    assert "Unread emails" in mail.check_inbox()


def test_the_windows_process_shows_cards():
    shown = []
    commands = {"show_card": shown.append}
    assert apply(("card", {"kind": "text", "title": "Hi"}), WindowsState(), None, None, commands)
    assert shown == [{"kind": "text", "title": "Hi"}]


@pytest.fixture
def qt():
    pytest.importorskip("PySide6")  # CI has no Qt
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_card_stack_keeps_three_and_closes(qt):  # noqa: ARG001
    from orion.ui.cards_view import MAX_CARDS, WIDTH, CardStack

    stack = CardStack()
    for i in range(5):
        stack.add(make_card("text", f"Card {i}", ["Some text that is long enough to wrap onto a second line here."]))
    stack.add({"kind": "nonsense"})
    assert [c["title"] for c in stack.cards] == ["Card 4", "Card 3", "Card 2"] and len(stack.cards) == MAX_CARDS
    assert stack.width() == WIDTH and stack.height() > 100
    stack.close_card(0)
    assert [c["title"] for c in stack.cards] == ["Card 3", "Card 2"]
    stack.clear()
    assert stack.cards == [] and not stack.isVisible()


def test_tier_of_the_new_tools():
    registry = ToolRegistry()
    register_mail(registry, "fake")
    assert registry.get("draft_reply").tier == Tier.LOCAL
    assert registry.get("add_tentative_event").guard is not None
    assert "to" in registry.get("draft_email").sensitive_args
