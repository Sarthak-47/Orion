"""Your Gmail and Google Calendar, read-only, through Google's own APIs (no extra packages: httpx).

Sign-in (python -m orion --connect-google): your browser opens Google's own sign-in page. You sign in
and approve there; ORION never sees your password. Google then hands a one-time code to a tiny server
ORION runs on this PC for a few seconds (127.0.0.1 only), and ORION swaps it for a login that can only
*read* mail and calendar (scopes gmail.readonly and calendar.readonly: no sending, deleting or changes).

The login is kept encrypted with Windows' per-user encryption (orion.secrets) in data/, which is never
committed. While your Google Cloud project is in "Testing" mode, Google ends the login after 7 days;
ORION notices and asks you to sign in again (about 10 seconds).
"""

from __future__ import annotations

import base64
import hashlib
import html
import json
import re
import secrets
import threading
import time
import webbrowser
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from email.message import EmailMessage
from email.utils import parseaddr
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

from orion.brain.persona import IST
from orion.mail.models import Email, Event, MailUnavailable
from orion.paths import DATA
from orion.secrets import load_secret, save_secret

CLIENT_FILE = DATA / "google_client.json"  # the OAuth client you download from Google Cloud (Desktop app)
TOKEN_FILE = DATA / "google_login.bin"  # encrypted
GMAIL_READ = "https://www.googleapis.com/auth/gmail.readonly"
# The narrowest scope that can save drafts. It can also send, which ORION does only after your click on a
# confirmation card (and only with sending switched on in config/orion.toml).
GMAIL_DRAFTS = "https://www.googleapis.com/auth/gmail.compose"
CALENDAR_READ = "https://www.googleapis.com/auth/calendar.readonly"
CALENDAR_OWN_EVENTS = "https://www.googleapis.com/auth/calendar.events.owned"  # events on your own calendars only
SCOPES = (GMAIL_READ, GMAIL_DRAFTS, CALENDAR_READ, CALENDAR_OWN_EVENTS)
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"  # noqa: S105 (an address, not a password)
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
CALENDAR = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
LOGIN_DAYS = 7  # Testing-mode logins end after this many days
WARN_AFTER_DAYS = 6
LIST_CACHE_SECONDS = 60  # "check my mail" then "read the one from Priya" shouldn't fetch everything twice

# The only two things ORION ever writes to Google. Everything else (sending above all) is refused in code,
# whatever the login would allow: gmail.compose could send, ORION never asks it to.
WRITES = {
    f"{GMAIL}/drafts": "saving a draft",
    CALENDAR: "adding a tentative event",
}
CONNECTED = "connected"  # status line marker: everything allowed, nothing to do
READ_ONLY_LOGIN = "connected for reading only, sign in again to allow drafts and events"
NO_SEND = "ORION sends email only from a confirmation card you click."
SEND_URL = f"{GMAIL}/messages/send"

LOGIN_NEEDED = "ORION isn't signed in to Google. Run: python -m orion --connect-google"
LOGIN_EXPIRED = (
    "The Google login has ended (Google ends test logins after 7 days). Sign in again from the tray menu "
    "(Connect Google) or run: python -m orion --connect-google"
)


class GoogleLoginNeeded(MailUnavailable):
    """No usable login: the user has to sign in (again)."""


class GoogleUnavailable(MailUnavailable):
    """Google couldn't be reached or answered with an error."""


def setup_help() -> str:
    return (
        f"First put your Google OAuth client file at {CLIENT_FILE} (see 'Connect your Gmail' in the README: "
        "a free Google Cloud project, about 10 minutes)."
    )


def load_client(path: Path = CLIENT_FILE) -> dict:
    if not path.exists():
        raise GoogleLoginNeeded(setup_help())
    raw = json.loads(path.read_text(encoding="utf-8"))
    client = raw.get("installed") or raw.get("web") or raw
    if "client_id" not in client or "client_secret" not in client:
        raise GoogleLoginNeeded(f"{path} doesn't look like a Google OAuth client file (Desktop app).")
    return {"client_id": client["client_id"], "client_secret": client["client_secret"]}


# -- the login -------------------------------------------------------------------------------


class GoogleAuth:
    """Keeps the login: hands out a fresh access token, refreshing it when needed."""

    def __init__(
        self,
        client_file: Path = CLIENT_FILE,
        token_file: Path = TOKEN_FILE,
        http: httpx.Client | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.client_file = client_file
        self.token_file = token_file
        self.http = http or httpx.Client(timeout=20)
        self._clock = clock
        self._lock = threading.Lock()
        self._login: dict | None = None

    # stored login
    def _load(self) -> dict | None:
        if self._login is None:
            try:
                raw = load_secret(self.token_file)
            except OSError:
                raw = None  # made by another Windows account or PC: useless here
            self._login = json.loads(raw) if raw else None
        return self._login

    def _save(self, login: dict) -> None:
        self._login = login
        save_secret(self.token_file, json.dumps(login).encode("utf-8"))

    @property
    def signed_in(self) -> bool:
        return bool((self._load() or {}).get("refresh_token"))

    def days_signed_in(self) -> float | None:
        login = self._load()
        if not login or "signed_in_at" not in login:
            return None
        return (self._clock() - login["signed_in_at"]) / 86400

    def status(self) -> str:
        """One line for the panel and the self-check."""
        if not self.client_file.exists():
            return "Google: not set up (no OAuth client file)"
        days = self.days_signed_in()
        if not self.signed_in or days is None:
            return "Google: not signed in"
        if (self._load() or {}).get("expired"):
            return "Google: login ended, sign in again"
        left = LOGIN_DAYS - days
        if left <= LOGIN_DAYS - WARN_AFTER_DAYS:
            return f"Google: signed in, login ends in {max(0.0, left) * 24:.0f} h (sign in again soon)"
        if not all(self.has_scope(s) for s in SCOPES):
            return f"Google: {READ_ONLY_LOGIN} (login ends in {left:.0f} days)"
        return f"Google: {CONNECTED}, login ends in {left:.0f} days"

    def access_token(self) -> str:
        with self._lock:
            login = self._load()
            if not login or not login.get("refresh_token"):
                raise GoogleLoginNeeded(LOGIN_NEEDED)
            if login.get("expired"):
                raise GoogleLoginNeeded(LOGIN_EXPIRED)
            if login.get("access_token") and login.get("expires_at", 0) > self._clock() + 60:
                return login["access_token"]
            client = load_client(self.client_file)
            try:
                r = self.http.post(
                    TOKEN_URL,
                    data={**client, "refresh_token": login["refresh_token"], "grant_type": "refresh_token"},
                )
            except httpx.HTTPError as exc:
                raise GoogleUnavailable(f"Couldn't reach Google: {exc}") from exc
            if r.status_code == 400 and "invalid_grant" in r.text:
                self._save({**login, "expired": True, "access_token": ""})
                raise GoogleLoginNeeded(LOGIN_EXPIRED)
            if r.status_code != 200:
                raise GoogleUnavailable(f"Google refused to refresh the login ({r.status_code}).")
            data = r.json()
            login = {**login, "access_token": data["access_token"], "expires_at": self._clock() + data["expires_in"]}
            self._save(login)
            return login["access_token"]

    def has_scope(self, scope: str) -> bool:
        return scope in (self._load() or {}).get("scopes", ())

    def need_scope(self, scope: str, what: str) -> None:
        if self.signed_in and not self.has_scope(scope):
            raise GoogleLoginNeeded(
                f"To {what}, ORION needs one more permission from Google. Sign in again (tray menu, Connect Google, "
                "or python -m orion --connect-google) and tick every box."
            )

    def post(self, url: str, body: dict, params: dict | None = None) -> dict:
        """Write to Google: only a draft or a tentative event, never anything else."""
        if "/send" in url or url not in WRITES:
            raise GoogleUnavailable(NO_SEND if "/send" in url or "/messages" in url else "ORION doesn't write that.")
        headers = {"Authorization": f"Bearer {self.access_token()}"}
        try:
            r = self.http.post(url, json=body, params=params, headers=headers)
        except httpx.HTTPError as exc:
            raise GoogleUnavailable(f"Couldn't reach Google: {exc}") from exc
        if r.status_code == 403:
            raise GoogleUnavailable(f"Google said no (403) to {WRITES[url]}. Sign in again and tick every box.")
        if r.status_code not in (200, 201):
            raise GoogleUnavailable(f"Google answered {r.status_code} to {WRITES[url]}.")
        return r.json()

    def send_message(self, body: dict) -> dict:
        """Send an email: only from inside a confirmation card you clicked (orion.safety.confirm)."""
        from orion.safety.confirm import inside_clicked_card

        if not inside_clicked_card():
            raise GoogleUnavailable(NO_SEND)
        headers = {"Authorization": f"Bearer {self.access_token()}"}
        try:
            r = self.http.post(SEND_URL, json=body, headers=headers)
        except httpx.HTTPError as exc:
            raise GoogleUnavailable(f"Couldn't reach Google: {exc}") from exc
        if r.status_code == 403:
            raise GoogleUnavailable("Google said no (403) to sending. Sign in again and tick every box.")
        if r.status_code not in (200, 201):
            raise GoogleUnavailable(f"Google answered {r.status_code} to sending.")
        return r.json()

    def patch_event(self, event_id: str, body: dict) -> dict:
        """Change your reply to an invitation: only from inside a confirmation card you clicked."""
        from orion.safety.confirm import inside_clicked_card

        if not inside_clicked_card():
            raise GoogleUnavailable("ORION answers invitations only from a confirmation card you click.")
        if not re.fullmatch(r"[A-Za-z0-9_]{5,1024}", event_id) or set(body) != {"attendees"}:
            raise GoogleUnavailable("ORION doesn't write that.")
        headers = {"Authorization": f"Bearer {self.access_token()}"}
        try:
            r = self.http.patch(f"{CALENDAR}/{event_id}", json=body, params={"sendUpdates": "all"}, headers=headers)
        except httpx.HTTPError as exc:
            raise GoogleUnavailable(f"Couldn't reach Google: {exc}") from exc
        if r.status_code == 403:
            raise GoogleUnavailable(
                "Google said no (403) to answering the invitation. Sign in again and tick every box."
            )
        if r.status_code != 200:
            raise GoogleUnavailable(f"Google answered {r.status_code} to answering the invitation.")
        return r.json()

    def get(self, url: str, params: dict | list | None = None) -> dict:
        try:
            r = self.http.get(url, params=params, headers={"Authorization": f"Bearer {self.access_token()}"})
        except httpx.HTTPError as exc:
            raise GoogleUnavailable(f"Couldn't reach Google: {exc}") from exc
        if r.status_code == 401:
            with self._lock:
                if self._login:
                    self._login["access_token"] = ""  # try a fresh token once
            r = self.http.get(url, params=params, headers={"Authorization": f"Bearer {self.access_token()}"})
        if r.status_code == 403:
            raise GoogleUnavailable(
                "Google said no (403). Is the API switched on in your Google Cloud project, "
                "and did you allow both Gmail and Calendar when signing in?"
            )
        if r.status_code != 200:
            raise GoogleUnavailable(f"Google answered {r.status_code}.")
        return r.json()

    # signing in
    def sign_in(self, open_browser: Callable[[str], object] = webbrowser.open, timeout: float = 300) -> str:
        """The browser sign-in. Returns a line saying what happened."""
        client = load_client(self.client_file)
        verifier = secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        state = secrets.token_urlsafe(24)
        got: dict = {}
        done = threading.Event()

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802 (http.server's name)
                query = parse_qs(urlparse(self.path).query)
                if query.get("state", [""])[0] != state:
                    self.send_response(400)
                    self.end_headers()
                    return
                got.update({k: v[0] for k, v in query.items()})
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                ok = "code" in got
                text = "ORION is connected. You can close this tab." if ok else "Not connected. You can close this tab."
                self.wfile.write(f"<html><body style='font-family:sans-serif'><h2>{text}</h2></body></html>".encode())
                done.set()

            def log_message(self, *args) -> None:  # quiet
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        redirect = f"http://127.0.0.1:{server.server_port}"
        threading.Thread(target=server.serve_forever, daemon=True, name="google-sign-in").start()
        url = (
            AUTH_URL
            + "?"
            + urlencode(
                {
                    "client_id": client["client_id"],
                    "redirect_uri": redirect,
                    "response_type": "code",
                    "scope": " ".join(SCOPES),
                    "access_type": "offline",
                    "prompt": "consent",
                    "code_challenge": challenge,
                    "code_challenge_method": "S256",
                    "state": state,
                }
            )
        )
        try:
            open_browser(url)
            if not done.wait(timeout):
                return "Sign-in timed out: nothing came back from Google within 5 minutes."
        finally:
            server.shutdown()
            server.server_close()
        if "code" not in got:
            return f"Not connected: Google said {got.get('error', 'no')}."
        try:
            r = self.http.post(
                TOKEN_URL,
                data={
                    **client,
                    "code": got["code"],
                    "code_verifier": verifier,
                    "redirect_uri": redirect,
                    "grant_type": "authorization_code",
                },
            )
        except httpx.HTTPError as exc:
            return f"Not connected: couldn't reach Google ({exc})."
        if r.status_code != 200:
            return f"Not connected: Google refused the code ({r.status_code})."
        data = r.json()
        granted = set(data.get("scope", "").split())
        if not data.get("refresh_token"):
            return "Not connected: Google gave no lasting login. Try again."
        now = self._clock()
        self._save(
            {
                "refresh_token": data["refresh_token"],
                "access_token": data["access_token"],
                "expires_at": now + data.get("expires_in", 3600),
                "scopes": sorted(granted),
                "signed_in_at": now,
            }
        )
        missing = [s.rsplit("/", 1)[-1] for s in SCOPES if s not in granted]
        if missing:
            return f"Connected, but without {', '.join(missing)}: tick every box on Google's page to use everything."
        return "Connected to Google (reads mail and calendar, saves drafts, adds tentative events; never sends)."

    def sign_out(self) -> str:
        login = self._load()
        if login and login.get("refresh_token"):
            try:
                self.http.post(REVOKE_URL, data={"token": login["refresh_token"]})
            except httpx.HTTPError:
                pass  # deleting the local login is what matters
        self._login = None
        if self.token_file.exists():
            self.token_file.unlink()
        return "Signed out of Google; the login on this PC is deleted."


# -- Gmail -----------------------------------------------------------------------------------


def _ist(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000, IST).replace(tzinfo=None)


def _decode(data: str) -> str:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", errors="replace")


def html_to_text(text: str) -> str:
    """Readable text from an HTML email: no styles, scripts or hidden comments, no tags."""
    text = re.sub(r"(?is)<(script|style|head)\b.*?</\1>|<!--.*?-->", " ", text)
    text = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>|</li>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return re.sub(r"[ \t\r\f\v]+", " ", re.sub(r"\n\s*\n+", "\n\n", text)).strip()


def body_text(payload: dict) -> str:
    """The plain-text body of a Gmail message (or its HTML, made readable)."""
    plain: list[str] = []
    rich: list[str] = []

    def walk(part: dict) -> None:
        mime = part.get("mimeType", "")
        data = part.get("body", {}).get("data")
        if data and mime == "text/plain":
            plain.append(_decode(data))
        elif data and mime == "text/html":
            rich.append(html_to_text(_decode(data)))
        for sub in part.get("parts", []) or []:
            walk(sub)

    walk(payload)
    return "\n".join(plain).strip() or "\n".join(rich).strip()


def _email(msg: dict) -> Email:
    headers = {h["name"].lower(): h["value"] for h in msg.get("payload", {}).get("headers", [])}
    name, address = parseaddr(headers.get("from", ""))
    labels = set(msg.get("labelIds", []))
    return Email(
        id=msg["id"],
        sender=name or address or "unknown sender",
        address=address,
        subject=headers.get("subject", "(no subject)"),
        when=_ist(int(msg.get("internalDate", 0))),
        body=html.unescape(msg.get("snippet", "")),  # a short preview; the full text is fetched only to read it
        unread="UNREAD" in labels,
        important="IMPORTANT" in labels,
        thread_id=msg.get("threadId", ""),
        message_id=headers.get("message-id", ""),
    )


class GmailSource:
    name = "Gmail"

    def __init__(self, auth: GoogleAuth, clock: Callable[[], float] = time.monotonic) -> None:
        self.auth = auth
        self._clock = clock
        self._cache: tuple[float, list[Email]] | None = None

    def _fetch(self, query: str, limit: int) -> list[Email]:
        found = self.auth.get(f"{GMAIL}/messages", {"q": query, "maxResults": limit}).get("messages", [])
        params = [
            ("format", "metadata"),
            ("metadataHeaders", "From"),
            ("metadataHeaders", "Subject"),
            ("metadataHeaders", "Message-ID"),
        ]

        def one(item: dict) -> Email:
            return _email(self.auth.get(f"{GMAIL}/messages/{item['id']}", params))

        with ThreadPoolExecutor(max_workers=8) as pool:
            emails = list(pool.map(one, found))
        return sorted(emails, key=lambda m: m.when, reverse=True)

    def messages(self, limit: int = 25) -> list[Email]:
        now = self._clock()
        if self._cache and now - self._cache[0] < LIST_CACHE_SECONDS and len(self._cache[1]) >= min(limit, 1):
            return self._cache[1][:limit]
        emails = self._fetch("in:inbox", limit)
        self._cache = (now, emails)
        return emails

    def search(self, query: str, limit: int = 10) -> list[Email]:
        return self._fetch(query, limit)

    def full_body(self, email: Email) -> str:
        msg = self.auth.get(f"{GMAIL}/messages/{email.id}", {"format": "full"})
        return body_text(msg.get("payload", {})) or email.body

    def save_draft(self, to: str, subject: str, body: str, reply_to: Email | None = None) -> str:
        """Save a draft in Gmail's Drafts. Never sent: you review and send it yourself."""
        self.auth.need_scope(GMAIL_DRAFTS, "save drafts")
        return self.auth.post(f"{GMAIL}/drafts", {"message": _raw_message(to, subject, body, reply_to)}).get("id", "")

    def send(self, to: str, subject: str, body: str, reply_to: Email | None = None) -> str:
        """Send an email. Only ever called from a confirmation card you clicked (orion.safety.confirm)."""
        self.auth.need_scope(GMAIL_DRAFTS, "send email")
        return self.auth.send_message(_raw_message(to, subject, body, reply_to)).get("id", "")


def _raw_message(to: str, subject: str, body: str, reply_to: Email | None) -> dict:
    """A plain-text email in Gmail's API form (in the same conversation when it's a reply)."""
    message = EmailMessage()
    message["To"] = to
    message["Subject"] = subject
    if reply_to is not None and reply_to.message_id:
        message["In-Reply-To"] = reply_to.message_id
        message["References"] = reply_to.message_id
    message.set_content(body)
    raw = base64.urlsafe_b64encode(message.as_bytes()).decode().rstrip("=")
    out: dict = {"raw": raw}
    if reply_to is not None and reply_to.thread_id:
        out["threadId"] = reply_to.thread_id
    return out


# -- Google Calendar --------------------------------------------------------------------------


def _when(value: dict) -> tuple[datetime, bool]:
    if "dateTime" in value:
        moment = datetime.fromisoformat(value["dateTime"].replace("Z", "+00:00"))
        return moment.astimezone(IST).replace(tzinfo=None), False
    return datetime.fromisoformat(value["date"]), True


class GoogleCalendarSource:
    name = "Google Calendar"

    def __init__(self, auth: GoogleAuth) -> None:
        self.auth = auth

    def events(self, start: datetime, end: datetime) -> list[Event]:
        params = {
            "timeMin": start.replace(tzinfo=IST).isoformat(),
            "timeMax": end.replace(tzinfo=IST).isoformat(),
            "singleEvents": "true",
            "orderBy": "startTime",
            "maxResults": 50,
            "timeZone": "Asia/Kolkata",
        }
        out = []
        for item in self.auth.get(CALENDAR, params).get("items", []):
            if item.get("status") == "cancelled":
                continue
            begins, all_day = _when(item.get("start", {}))
            ends, _ = _when(item.get("end", {}))
            organizer = item.get("organizer", {})
            invited_by = (
                "" if organizer.get("self", False) else organizer.get("email", "")
            )  # "self" is only sent when it is you
            out.append(
                Event(
                    id=item.get("id", ""),
                    title=item.get("summary", "(no title)"),
                    start=begins,
                    end=ends,
                    location=item.get("location", ""),
                    tentative=item.get("status") == "tentative",
                    all_day=all_day,
                    attendees=tuple(a.get("displayName") or a.get("email", "") for a in item.get("attendees", [])),
                    invited_by=invited_by,
                )
            )
        return out

    def invite(self, title: str, start: datetime, end: datetime, guests: list[str], location: str = "") -> Event:
        """An event on your own calendar with guests; Google emails them the invitation. Only ever run from a
        confirmation card you clicked."""
        from orion.safety.confirm import inside_clicked_card

        if not inside_clicked_card():
            raise PermissionError("Invitations go out only from a confirmation card the user clicked.")
        self.auth.need_scope(CALENDAR_OWN_EVENTS, "invite people")
        body = {
            "summary": title,
            "start": {"dateTime": start.replace(tzinfo=IST).isoformat(), "timeZone": "Asia/Kolkata"},
            "end": {"dateTime": end.replace(tzinfo=IST).isoformat(), "timeZone": "Asia/Kolkata"},
            "attendees": [{"email": g} for g in guests],
        }
        if location:
            body["location"] = location
        made = self.auth.post(CALENDAR, body, params={"sendUpdates": "all"})
        return Event(made.get("id", ""), title, start, end, location=location, attendees=tuple(guests))

    def respond(self, event_id: str, answer: str) -> None:
        """Your reply to an invitation (accepted / declined / tentative); Google tells the organiser. Only ever run
        from a confirmation card you clicked."""
        self.auth.need_scope(CALENDAR_OWN_EVENTS, "answer invitations")
        event = self.auth.get(f"{CALENDAR}/{event_id}")
        attendees = event.get("attendees", [])
        mine = [a for a in attendees if a.get("self")]
        if not mine:
            raise GoogleUnavailable("You aren't a guest on that event, so there's nothing to answer.")
        for attendee in mine:
            attendee["responseStatus"] = answer
        self.auth.patch_event(event_id, {"attendees": attendees})

    def add_event(self, title: str, start: datetime, end: datetime, location: str = "") -> Event:
        """A tentative event on your own (primary) calendar. No guests, so no one is ever emailed."""
        self.auth.need_scope(CALENDAR_OWN_EVENTS, "add events")
        body = {
            "summary": title,
            "start": {"dateTime": start.replace(tzinfo=IST).isoformat(), "timeZone": "Asia/Kolkata"},
            "end": {"dateTime": end.replace(tzinfo=IST).isoformat(), "timeZone": "Asia/Kolkata"},
            "status": "tentative",
            "description": "Added by ORION as tentative. Keep it, change it or delete it.",
        }
        if location:
            body["location"] = location
        made = self.auth.post(CALENDAR, body, params={"sendUpdates": "none"})
        return Event(id=made.get("id", ""), title=title, start=start, end=end, location=location, tentative=True)
