"""ORION speaking up on its own (Phase 5b): the daily briefing, background cores, the autonomy core with
good-timing rules, scheduled jobs and the orb's mood. It informs; it never acts on its own.
"""

from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from orion.paths import DATA
from orion.proactive.autonomy import Autonomy
from orion.proactive.briefing import DayData, asks_for_briefing, build, is_greeting
from orion.proactive.cores import BatteryCore, BreakCore, CalendarCore, Core, InboxCore, Notice
from orion.proactive.evening import EveningData, asks_for_summary, at_time, build_summary
from orion.proactive.outdoor import Outdoor, OutdoorService
from orion.proactive.timing import GoodTiming, day_of, idle_seconds

STATE_FILE = DATA / "proactive.json"
TICK = 5.0  # seconds between looks at the cores and the waiting notices
OUTDOOR_FRESH = 1800.0  # weather and air quality are fetched at most every 30 minutes
TALK_GAP = 20.0  # after you last spoke to ORION, it waits this long before speaking up itself
JOB_REPLY_CHARS = 400

__all__ = ["Notice", "Proactive", "asks_for_briefing", "asks_for_summary", "is_greeting", "mood_for"]
EVENING_RECENT = 3 * 3600.0  # the evening summary only if you used ORION in the last 3 hours


def gather_evening(app, now: datetime) -> EveningData:
    """Today's requests, today's and tomorrow's calendar, unread urgent mail, the next reminders."""
    from orion.memory.diary import _span

    day = gather_day(app, now)
    out = EveningData(now=now, urgent=day.urgent, mail_note=day.mail_note, calendar_note=day.events_note)
    memory = getattr(app, "memory", None)
    if memory is not None:
        start, end = _span(day_of(now))
        out.requests = [t.user for t in memory.store.turns_between(start, end) if not t.from_content]
    out.done_events = [e for e in day.events if e.start <= now]
    calendar = app.registry.services.get("calendar")
    if calendar is not None and not out.calendar_note:
        tomorrow = datetime.combine(now.date() + timedelta(days=1), datetime.min.time())
        try:
            out.tomorrow = sorted(calendar.source.events(tomorrow, tomorrow + timedelta(days=1)), key=lambda e: e.start)
        except Exception as exc:
            out.calendar_note = f"couldn't be read ({str(exc)[:80]})"
    elif calendar is None:
        out.calendar_note = out.calendar_note or "not connected"
    reminders = getattr(app, "reminders", None)
    if reminders is not None:
        until = datetime.combine(now.date() + timedelta(days=1), datetime.min.time()).replace(hour=12)
        out.reminders = [
            (datetime.fromtimestamp(r.due), r.text) for r in reminders.upcoming(until.timestamp(), kind="reminder")
        ]
    return out


def report(reply: str) -> str:
    """A job's answer as a report: nobody is there to answer "Would you like me to read them?"."""
    sentences = re.split(r"(?<=[.!?])\s+", " ".join(reply.split()))
    while len(sentences) > 1 and sentences[-1].endswith("?"):
        sentences.pop()
    return " ".join(sentences)[:JOB_REPLY_CHARS] or "I had nothing to report."


def mood_for(now: datetime, raining: bool = False) -> str:
    """The orb's ambient mood: cooler blues in the rain, a warmer glow in the evening and at night."""
    if raining:
        return "rain"
    if 6 <= now.hour < 17:
        return "day"
    if 17 <= now.hour < 21:
        return "evening"
    return "night"


def gather_day(app, now: datetime, city: str = "", outdoor=lambda: None, news: bool = False) -> DayData:
    """Today's real data for the briefing and the Desk; a note says why a part is missing."""
    day = DayData(now=now)
    if not city:
        day.outdoor_note = "set a city under [proactive] in config/orion.toml"
    elif not app.internet:
        day.outdoor_note = "the internet is off"
    else:
        day.outdoor = outdoor()
        if day.outdoor is None:
            day.outdoor_note = "couldn't reach the weather service"
    services = app.registry.services
    calendar, mail = services.get("calendar"), services.get("mail")
    may_read = "google" not in services or app.internet  # Google is only read while the internet is on
    # The calendar day (to midnight): at 2 am, what matters is the day ahead, not the hours left before 4.
    until = datetime.combine(now.date() + timedelta(days=1), datetime.min.time())
    if calendar is None:
        day.events_note = "not connected"
    elif not may_read:
        day.events_note = "the internet is off"
    else:
        try:
            day.events = calendar.source.events(now.replace(hour=0, minute=0, second=0, microsecond=0), until)
        except Exception as exc:
            day.events_note = f"couldn't be read ({str(exc)[:80]})"
    if mail is None:
        day.mail_note = "not connected"
    elif not may_read:
        day.mail_note = "the internet is off"
    else:
        from orion.mail.service import is_suspicious, is_urgent

        try:
            day.urgent = [m for m in mail.source.messages() if m.unread and is_urgent(m) and not is_suspicious(m)]
        except Exception as exc:
            day.mail_note = f"couldn't be read ({str(exc)[:80]})"
    reminders = getattr(app, "reminders", None)
    if reminders is not None:
        day.reminders = [
            (datetime.fromtimestamp(r.due), r.text) for r in reminders.upcoming(until.timestamp(), kind="reminder")
        ]
    service = app.registry.services.get("news")
    if news and service is not None and service.feeds:
        if not app.internet:
            day.news_note = "the internet is off"
        else:
            day.news = service.headlines(6)
            if not day.news:
                day.news_note = "couldn't reach the news feeds"
    return day


def _battery():
    try:
        import psutil

        return psutil.sensors_battery()
    except Exception:
        return None


class Proactive:
    def __init__(
        self,
        app,
        cfg,
        state_path: Path = STATE_FILE,
        timing: GoodTiming | None = None,
        outdoor: OutdoorService | None = None,
        clock=datetime.now,
    ) -> None:
        self.app = app
        self.cfg = cfg
        self.state_path = state_path
        self.clock = clock
        self.timing = timing or GoodTiming(
            quiet_hours=cfg.quiet_hours, quiet_mode=lambda: app.quiet, talking=self._talking
        )
        self.outdoor_service = outdoor or OutdoorService()
        self._outdoor: tuple[float, Outdoor | None] = (-1e18, None)
        self.autonomy = Autonomy(
            self.timing,
            speak=self._speak,
            show_card=lambda card: app.on_card(card),
            note=lambda text: app.on_note(text),
            record=app.audit.record,
        )
        self.cores: list[Core] = self._make_cores()
        self._last_run: dict[str, float] = {}
        self._stop = threading.Event()
        self._mood = ""
        self._mood_at = -1e18
        self._diary_at = -1e18
        self._evening_day = ""
        self._lock = threading.Lock()

    # -- state ------------------------------------------------------------------------

    def _state(self) -> dict:
        try:
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            return {}

    def _mark_briefed(self) -> None:
        state = self._state()
        state["briefed"] = day_of(self.clock()).isoformat()
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps(state), encoding="utf-8")

    def briefed_today(self) -> bool:
        return self._state().get("briefed") == day_of(self.clock()).isoformat()

    # -- the briefing --------------------------------------------------------------------

    def briefing_for(self, text: str) -> tuple[str, dict] | None:
        """The briefing as the answer: when asked for ("brief me"), or a hello on the first chat of the day."""
        if not self.cfg.briefing:
            return None
        if asks_for_briefing(text) or (is_greeting(text) and not self.briefed_today()):
            return self.briefing()
        return None

    def after_request(self) -> None:
        """The first request of the day was something else: the briefing follows when the moment is right."""
        if not self.cfg.briefing or self.briefed_today():
            return
        spoken, card = self.briefing()
        self.autonomy.post(Notice(f"briefing:{day_of(self.clock())}", "And your briefing: " + spoken, card=card))

    def briefing(self) -> tuple[str, dict]:
        with self._lock:
            spoken, card = build(self.gather(), mask=self.app.masker.mask)
            self._mark_briefed()
        self.app.audit.record("briefing")
        return spoken, card

    def _may_read_google(self) -> bool:
        return "google" not in self.app.registry.services or self.app.internet

    def gather(self) -> DayData:
        return gather_day(self.app, self.clock(), self.cfg.city, self.outdoor, news=True)

    def outdoor(self) -> Outdoor | None:
        """Weather and air quality for your city (cached for 30 minutes); None if not set, offline or unreachable."""
        if not self.cfg.city or not self.app.internet:
            return None
        fetched_at, value = self._outdoor
        if time.time() - fetched_at < OUTDOOR_FRESH:
            return value
        value = self.outdoor_service.fetch(self.cfg.city)
        self._outdoor = (time.time(), value)
        return value

    # -- the end-of-day summary --------------------------------------------------------------

    def summary_for(self, text: str) -> tuple[str, dict] | None:
        """The end-of-day summary as the answer, when asked for ("how was my day")."""
        return self.evening_summary() if asks_for_summary(text) else None

    def evening_summary(self) -> tuple[str, dict]:
        with self._lock:
            spoken, card = build_summary(gather_evening(self.app, self.clock()), mask=self.app.masker.mask)
            state = self._state()
            state["evening"] = day_of(self.clock()).isoformat()
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            self.state_path.write_text(json.dumps(state), encoding="utf-8")
        self.app.audit.record("evening_summary")
        return spoken, card

    def evening_due(self) -> bool:
        """Once a day, after the set time, only if you used ORION recently (nobody to tell otherwise)."""
        when = at_time(self.cfg.evening_summary)
        now = self.clock()
        if when is None or (now.hour, now.minute) < when or now.hour < 4:
            return False
        today = day_of(now).isoformat()
        if self._evening_day == today or self._state().get("evening") == today:
            return False
        return time.monotonic() - self.app.last_active < EVENING_RECENT

    def _post_evening(self) -> None:
        try:
            spoken, card = self.evening_summary()
        except Exception as exc:
            print(f"\n  [evening summary: {exc}]")
            return
        end = datetime.combine(self.clock().date(), datetime.min.time()) + timedelta(days=1, hours=4)
        self.autonomy.post(Notice(f"evening:{day_of(self.clock())}", spoken, expires=end.timestamp(), card=card))

    # -- cores and the autonomy core ------------------------------------------------------

    def _make_cores(self) -> list[Core]:
        services = self.app.registry.services
        mask = self.app.masker.mask
        cores: list[Core] = []
        if services.get("calendar") is not None and self.cfg.meeting_alert_minutes > 0:
            cores.append(
                CalendarCore(services["calendar"], self._may_read_google, self.cfg.meeting_alert_minutes, mask)
            )
        if services.get("mail") is not None:
            cores.append(InboxCore(services["mail"], self._may_read_google, self.cfg.watch_senders, mask))
        cores.append(BreakCore(self.cfg.break_after_hours, idle_seconds))
        cores.append(BatteryCore(_battery))
        return cores

    def _talking(self) -> bool:
        app = self.app
        speaker = getattr(app, "speaker", None)
        return (
            app.in_turn
            or time.monotonic() - app.last_active < TALK_GAP
            or bool(speaker is not None and getattr(speaker, "speaking", False))
        )

    def _speak(self, text: str) -> None:
        self.app.on_note("orion")
        self.app.say(text)

    def tick(self) -> None:
        now = time.time()
        for core in self.cores:
            if now - self._last_run.get(core.name, -1e18) < core.interval:
                continue
            self._last_run[core.name] = now
            try:
                for notice in core.check(now):
                    self.autonomy.post(notice)
            except Exception as exc:  # one broken core must not stop the others
                print(f"\n  [{core.name} core: {exc}]")
        if self.evening_due():
            self._evening_day = day_of(self.clock()).isoformat()  # once, even before the thread has written it
            threading.Thread(target=self._post_evening, daemon=True, name="evening").start()
        if not self._talking():  # your conversation first, always
            self.autonomy.tick()
        idle = time.monotonic() - self.app.last_active
        if getattr(self.app, "memory", None) is not None and now - self._diary_at >= 600 and idle >= 600:
            self._diary_at = now  # yesterday's diary page, while nobody needs the brain
            threading.Thread(target=self.write_diary, daemon=True, name="diary").start()
        if self.cfg.mood and now - self._mood_at >= 600:
            self._mood_at = now
            outdoor = self.outdoor() if self.cfg.city else None
            mood = mood_for(self.clock(), raining=bool(outdoor and outdoor.raining))
            if mood != self._mood:
                self._mood = mood
                self.app.on_mood(mood)

    def start(self) -> None:
        def loop() -> None:
            while not self._stop.wait(TICK):
                try:
                    self.tick()
                except Exception as exc:
                    print(f"\n  [proactive: {exc}]")

        threading.Thread(target=loop, daemon=True, name="proactive").start()

    def stop(self) -> None:
        self._stop.set()

    # -- the diary ------------------------------------------------------------------------------

    def write_diary(self) -> str | None:
        """Write the newest missing diary page (the brain, with no tools, only for busy days)."""
        from orion.memory.diary import DIARY_PROMPT, Diary
        from orion.speech_text import strip_thinking

        app = self.app

        def summarize(requests: list[str]) -> str:
            messages = [
                {"role": "system", "content": DIARY_PROMPT},
                {"role": "user", "content": "\n".join(f"- {r}" for r in requests)},
            ]
            with app.turn_lock:  # your requests first
                parts = [p for p in app.brain.stream_reply(messages, tools=None) if isinstance(p, str)]
            return strip_thinking("".join(parts)).strip()

        try:
            day = Diary(app.memory.store, summarize).write_next()
        except Exception as exc:
            print(f"\n  [diary: {exc}]")
            return None
        if day:
            app.audit.record("diary_page", day=day)
        return day

    # -- scheduled jobs ---------------------------------------------------------------------

    def run_job(self, request: str, missed: bool = False, wait: bool = False) -> None:
        """Run a scheduled request on its own (look-ups only, never actions) and tell the user the answer."""

        def work() -> None:
            reply = self.job_answer(request)
            late = " (late: I was off at the time)" if missed else ""
            self.autonomy.post(
                Notice(
                    f"job:{request}:{int(time.time())}",
                    f"Your scheduled check, {request}{late}: {reply}",
                    expires=time.time() + 3 * 3600,
                    card=self._job_card(request, reply),
                )
            )

        if wait:
            work()
        else:
            threading.Thread(target=work, daemon=True, name="scheduled-job").start()

    @staticmethod
    def _job_card(request: str, reply: str) -> dict:
        from orion.cards import make_card

        return make_card("text", "Scheduled: " + request[:60], lines=[reply])

    def job_answer(self, request: str) -> str:
        from orion.app import GatedTools
        from orion.brain.ollama import BrainError
        from orion.conversation import Conversation

        app = self.app
        with app.turn_lock:  # your own requests go first: the job waits for the one in progress
            tools = GatedTools(app.gatekeeper, masker=app.masker)
            tools.background = True  # look-ups only: the gatekeeper refuses every action
            tools.selector = app.tools.selector
            conv = Conversation(
                brain=app.brain,
                tools=tools,
                mask=app.masker.mask,
                mail_connected=app.conv.mail_connected,
                memory_for=app.conv.memory_for,
            )
            try:
                # Nobody is there to answer a question: the job just reports.
                asked = f"{request}\n(A scheduled check running on its own: say what you found in one or two "
                asked += "sentences, and ask no questions.)"
                reply, _timing = conv.ask(asked, speak=False)
            except BrainError:
                return "I couldn't run it: my brain wasn't responding."
            except Exception as exc:
                return f"I couldn't run it ({type(exc).__name__})."
        app.audit.record(
            "scheduled_job", tools=[name for name, _a, _r in (conv.last_trace.tool_calls if conv.last_trace else [])]
        )
        return report(reply)
