"""The Desk: your day on one screen, and the memory viewer's contents. Built from real data, without the AI.

Everything here is plain data (cards, lists of text) for the windows' process to draw. A part whose
source isn't connected says so: no made-up numbers. Names and titles written by other people are
masked (phone, card, OTP numbers) like everywhere else.
"""

from __future__ import annotations

from datetime import datetime

from orion.cards import chart_card, make_card, timeline_card

GB = 1024**3


def pc_numbers() -> list[tuple[str, float]]:
    """CPU, memory, the system drive and the battery, in percent."""
    import os

    import psutil

    bars = [("CPU", psutil.cpu_percent(interval=0.2)), ("Memory", psutil.virtual_memory().percent)]
    try:
        bars.append(("Disk C: used", psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\").percent))
    except OSError:
        pass
    battery = psutil.sensors_battery()
    if battery is not None:
        bars.append(("Battery", battery.percent))
    return bars


def _when(moment: datetime) -> str:
    return f"{moment:%H:%M}"


def build_desk(app, pc=pc_numbers, now: datetime | None = None) -> dict:
    """{"title", "updated", "cards": [card, ...]} for the Desk window."""
    from orion.proactive import gather_day

    mask = app.masker.mask
    pro = getattr(app, "proactive", None)
    day = pro.gather() if pro is not None else gather_day(app, now or datetime.now())
    now = now or day.now
    cards: list[dict | None] = []

    # Today
    if day.events_note:
        cards.append(make_card("text", "Today", [f"Calendar: {day.events_note}."]))
    elif not day.events:
        cards.append(make_card("text", "Today", ["Nothing on the calendar today."]))
    else:
        items = [
            [
                "all day" if e.all_day else _when(e.start),
                mask(e.title)[:80] + (f", {mask(e.location)[:40]}" if e.location else ""),
                "done" if e.end <= now else "now" if e.start <= now else "",
            ]
            for e in sorted(day.events, key=lambda e: e.start)
        ]
        cards.append(timeline_card("Today", items))

    # Mail
    if day.mail_note:
        cards.append(make_card("text", "Mail", [f"Mail: {day.mail_note}."]))
    elif day.urgent:
        cards.append(
            make_card(
                "list",
                f"Urgent mail ({len(day.urgent)})",
                [f"{mask(m.sender)[:40]}: {mask(m.subject)[:80]}" for m in day.urgent],
                note="Suspicious emails are never counted as urgent.",
            )
        )
    else:
        cards.append(make_card("text", "Mail", ["Nothing urgent."]))

    # Reminders and scheduled checks, the next 24 hours
    reminders = getattr(app, "reminders", None)
    if reminders is not None:
        coming = reminders.upcoming(now.timestamp() + 86400)
        lines = [
            f"{datetime.fromtimestamp(r.due):%a %H:%M}  {r.text}"
            + {"timer": " (timer)", "job": " (check)"}.get(r.kind, "")
            for r in coming
        ]
        cards.append(make_card("list", "Next 24 hours", lines or ["No reminders, timers or checks."]))

    # Weather and air
    if day.outdoor is not None:
        cards.append(make_card("list", "Weather and air", day.outdoor.lines()))
    else:
        cards.append(make_card("text", "Weather and air", [f"Weather: {day.outdoor_note or 'not available'}."]))

    # The PC
    try:
        cards.append(chart_card("This PC", pc(), unit="%", top=100))
    except Exception:
        cards.append(make_card("text", "This PC", ["Couldn't read the PC's numbers."]))

    # Memory
    memory = getattr(app, "memory", None)
    if memory is None:
        cards.append(make_card("text", "Memory", ["Memory is off."]))
    else:
        facts, turns = memory.store.counts()
        newest = [f.text for f in memory.store.facts()[:3]]
        cards.append(
            make_card(
                "list",
                "Memory",
                [f"{facts} things remembered, {turns} past requests"] + newest,
                note="Ctrl+Alt+M or the tray: see and edit everything.",
            )
        )

    # Waiting to be said
    if pro is not None:
        waiting = pro.autonomy.waiting
        if waiting:
            ts = now.timestamp()
            cards.append(make_card("list", "Waiting to tell you", [n.say(ts) for n in waiting[:6]]))
    return {"title": "ORION Desk", "updated": f"{now:%A %d %B, %H:%M}", "cards": [c for c in cards if c]}


def memory_view(app) -> dict:
    """{"facts": [{"id", "text", "kind"}], "diary": [{"day", "text", "requests"}], "note"} for the viewer."""
    memory = getattr(app, "memory", None)
    if memory is None:
        return {"facts": [], "diary": [], "note": "Memory is off (see [memory] in config/orion.toml)."}
    from orion.memory.diary import Diary

    facts = [{"id": f.id, "text": f.text, "kind": f.kind} for f in memory.store.facts()]
    pages = [{"day": d, "text": s, "requests": n} for d, s, n in Diary(memory.store).pages()]
    return {"facts": facts, "diary": pages, "note": ""}
