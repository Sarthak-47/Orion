"""ORION's tools, registered with their risk tier: Tier 0 (read-only) and Tier 1 (local, reversible)."""

from __future__ import annotations

from pathlib import Path

from orion.config import ToolsConfig
from orion.paths import CONFIG, DATA, LOGS, MODELS, ROOT
from orion.safety import Tier, ToolRegistry
from orion.tools.apps import AppControl
from orion.tools.calc import calculate
from orion.tools.documents import Documents
from orion.tools.files import FileReader, default_folders
from orion.tools.git import GitTools
from orion.tools.media import next_track, play_pause, previous_track
from orion.tools.pc import pc_status, running_apps
from orion.tools.power import Power
from orion.tools.reminders import Reminders
from orion.tools.routines import Routines
from orion.tools.screen import read_screen
from orion.tools.skills import Skills
from orion.tools.tidy import Tidier
from orion.tools.todo import TodoList
from orion.tools.typist import Typist
from orion.tools.volume import mute, set_volume, unmute, volume_down, volume_status, volume_up
from orion.tools.weather import WeatherService
from orion.tools.web import Web
from orion.tools.websearch import WebSearch

MAIL_SOURCES = ("none", "fake", "gmail")
# The user's own words that let a draft reply / a tentative event follow reading mail in one request.
REPLY_WORDS = r"\b(reply|respond|answer|write back|draft)\b"
CALENDAR_ADD_WORDS = (
    r"\b(add|put|block|schedule|book|pencil)\b.*\b(calendar|diary|event|slot|meeting|then|there|free|today|tonight"
    r"|tomorrow|monday|tuesday|wednesday|thursday|friday|saturday|sunday|morning|evening|\d{1,2}(:\d\d)?\s*(am|pm)?)\b"
)


def build_registry(
    cfg: ToolsConfig,
    registry: ToolRegistry | None = None,
    protected: list[Path] | None = None,
    reminders: Reminders | None = None,
    apps: AppControl | None = None,
    routines: Routines | None = None,
    skills: Skills | None = None,
    todo: TodoList | None = None,
    tidier: Tidier | None = None,
    power: Power | None = None,
    websearch: WebSearch | None = None,
) -> ToolRegistry:
    """All tools. `protected`: folders never read (default: ORION's own project, data, logs, models, config).
    `reminders` / `apps`: pass your own (tests); by default they are created here."""
    registry = registry or ToolRegistry()
    registry.tool(Tier.READ, activity="checking your PC")(pc_status)
    registry.tool(Tier.READ, activity="looking at open apps")(running_apps)
    registry.tool(Tier.READ, activity="reading your screen", untrusted_output=True)(read_screen)
    # Volume: local and reversible (Tier 1), so it runs right away and is logged.
    registry.tool(Tier.READ, activity="checking the volume")(volume_status)
    for fn in (volume_up, volume_down, mute, unmute):
        registry.tool(Tier.LOCAL, activity="adjusting the volume")(fn)
    registry.tool(
        Tier.LOCAL,
        activity="adjusting the volume",
        param_docs={"percent": "Volume from 0 to 100."},
    )(set_volume)
    registry.tool(
        Tier.READ,
        activity="calculating",
        param_docs={"expression": "A maths expression using numbers, + - * / ^ % and sqrt(), e.g. '0.18*2450'."},
    )(calculate)

    # Weather goes online: while the internet switch is off, the gatekeeper refuses it and ORION asks you.
    registry.tool(
        Tier.READ,
        name="weather",
        description=(
            "Current weather and today's and tomorrow's forecast for a city. Use it for every weather question; "
            "never guess the weather. If the user named no city, don't call it: just ask which city."
        ),
        activity="checking the weather",
        needs_internet=True,
        param_docs={"city": "City name, e.g. 'Pune' or 'Delhi'."},
    )(WeatherService().weather)

    folders = [Path(f).expanduser() for f in cfg.read_folders] or default_folders()
    reader = FileReader(folders, protected=[ROOT, DATA, LOGS, MODELS, CONFIG] if protected is None else protected)
    path_doc = {"path": "Like 'Documents/notes.txt' or 'Downloads'. Only Documents, Downloads and Desktop."}
    registry.tool(
        Tier.READ,
        name="read_file",
        description=reader.read_file.__doc__ or "",
        guard=reader.guard,
        activity="reading a file",
        untrusted_output=True,
        param_docs=path_doc,
    )(reader.read_file)
    registry.tool(
        Tier.READ,
        name="list_folder",
        description=reader.list_folder.__doc__ or "",
        guard=reader.guard,
        activity="looking in a folder",
        untrusted_output=True,
        param_docs=path_doc,
    )(reader.list_folder)
    register_files_and_code(registry, reader, tidier)
    # Apps (Tier 1): only Start-menu apps by name, admin tools refused, closing = clicking X.
    apps = apps or AppControl()
    app_doc = {"name": "The app's name as in the Start menu, e.g. 'Spotify', 'Notepad', 'VS Code'."}
    registry.tool(Tier.LOCAL, name="open_app", activity="opening an app", param_docs=app_doc)(apps.open_app)
    registry.tool(Tier.LOCAL, name="close_app", activity="closing an app", param_docs=app_doc)(apps.close_app)
    registry.tool(Tier.LOCAL, name="switch_to_app", activity="switching apps", param_docs=app_doc)(apps.switch_to_app)
    registry.services["apps"] = apps

    # Media keys (Tier 1).
    for fn in (play_pause, next_track, previous_track):
        registry.tool(Tier.LOCAL, activity="controlling the music")(fn)

    # Reminders and timers (Tier 1: local, and they can be cancelled).
    reminders = reminders or Reminders()
    registry.tool(
        Tier.LOCAL,
        name="set_timer",
        activity="setting a timer",
        param_docs={"minutes": "How long, in minutes (e.g. 10, or 0.5 for 30 seconds).", "label": "What it's for."},
    )(reminders.set_timer)
    registry.tool(
        Tier.LOCAL,
        name="set_reminder",
        activity="setting a reminder",
        param_docs={
            "what": "What to remind the user of, in their words.",
            "at_time": "A clock time like '18:30' or '6 pm' (today, or tomorrow if passed). Empty if using minutes.",
            "minutes_from_now": "Or: how many minutes from now. 0 if using at_time.",
            "repeat": "Optional: 'every day', 'weekdays', 'weekends', 'weekly' or 'every 2 hours'. Empty for once.",
        },
    )(reminders.set_reminder)
    registry.tool(
        Tier.LOCAL,
        name="schedule_job",
        activity="scheduling a check",
        # Words from an email or a file can't become a job without asking.
        sensitive_args=frozenset({"request"}),
        param_docs={
            "request": "What to check, in the user's words, e.g. 'check my urgent emails'.",
            "at_time": "A clock time like '8:00' or '8 am'.",
            "repeat": "Optional: 'every day', 'weekdays', 'weekends', 'weekly' or 'every 2 hours'. Empty for once.",
            "minutes_from_now": "Or: how many minutes from now. 0 if using at_time.",
        },
    )(reminders.schedule_job)
    registry.tool(Tier.READ, name="list_reminders", activity="checking reminders")(reminders.list_reminders)
    registry.tool(
        Tier.LOCAL,
        name="cancel_reminder",
        activity="cancelling a reminder",
        param_docs={"which": "Its number, words from it, or 'all'."},
    )(reminders.cancel_reminder)
    registry.services["reminders"] = reminders
    register_todo(registry, todo or TodoList(reminders=reminders))
    register_power(registry, power or Power())

    # Typing into the app in front (Tier 1). Never into terminals, password boxes or ORION itself;
    # never presses Enter. "text" is sensitive: if it came from a file or the screen, you confirm first.
    typist = Typist(apps=apps)
    registry.tool(
        Tier.LOCAL,
        name="type_text",
        activity="typing",
        sensitive_args=frozenset({"text"}),
        param_docs={
            "text": "Exactly what to type.",
            "app": "Optional: the app to type into (brought to the front first), e.g. 'Notepad'.",
        },
    )(typist.type_text)

    # Websites and searches in the browser (Tier 1, needs the internet switch).
    web = Web()
    registry.tool(
        Tier.LOCAL,
        name="open_website",
        activity="opening a website",
        needs_internet=True,
        sensitive_args=frozenset({"url"}),
        param_docs={"url": "A site name ('YouTube', 'Gmail') or address ('example.com')."},
    )(web.open_website)
    registry.tool(
        Tier.LOCAL,
        name="search",
        activity="searching",
        needs_internet=True,
        param_docs={
            "query": "What to search for.",
            "where": "youtube, google, wikipedia, maps, amazon or spotify (default google).",
        },
    )(web.search)

    register_web_search(registry, websearch or WebSearch())

    # Routines (Tier 1): saved lists of instant commands, run with one phrase ("study mode").
    routines = routines or Routines()
    registry.tool(
        Tier.LOCAL,
        name="save_routine",
        activity="saving a routine",
        param_docs={
            "name": "The routine's name, e.g. 'study mode'.",
            "steps": "Its steps as short commands separated by ';', e.g. 'open vs code; set the volume to 30'.",
        },
    )(routines.save_routine)
    registry.tool(
        Tier.LOCAL, name="run_routine", activity="running a routine", param_docs={"name": "The routine's name."}
    )(routines.run_routine)
    registry.tool(Tier.READ, name="list_routines", activity="checking routines")(routines.list_routines)
    registry.tool(
        Tier.LOCAL, name="delete_routine", activity="deleting a routine", param_docs={"name": "The routine's name."}
    )(routines.delete_routine)
    registry.services["routines"] = routines

    # Documents (Tier 1): new PowerPoint/Word/PDF files in ORION's output folder, never overwriting.
    documents = Documents()
    registry.tool(
        Tier.LOCAL,
        name="create_document",
        activity="writing a document",
        param_docs={
            "kind": "pptx (PowerPoint), docx (Word) or pdf.",
            "title": "The document's title.",
            "content": "The full content: '# Heading' starts a slide/section, '- point' is a bullet, other lines are "
            "paragraphs. Write real content (4-8 slides or sections), not placeholders.",
        },
    )(documents.create_document)
    register_mail(registry, cfg.mail)
    register_skills(registry, skills)
    return registry


def register_files_and_code(registry: ToolRegistry, reader: FileReader, tidier: Tidier | None = None) -> None:
    """Phase 10: tidying files (Tier 1, undoable; the Recycle Bin, never a real delete) and git (read-only)."""
    tidier = tidier or Tidier(reader.folders, reader.protected, resolve=reader.resolve)
    registry.services["tidier"] = tidier
    # A file name from an email, a page or the screen needs your OK before ORION acts on it.
    registry.tool(
        Tier.LOCAL,
        name="organise_folder",
        description=tidier.organise_folder.__doc__ or "",
        guard=tidier.guard,
        activity="tidying the folder",
        sensitive_args=frozenset({"folder"}),
        rate_limit=(5, 3600),
        param_docs={"folder": "'Downloads', 'Desktop' or 'Documents/some folder'."},
    )(tidier.organise_folder)
    registry.tool(Tier.LOCAL, name="undo_tidy", activity="putting files back")(tidier.undo_tidy)
    registry.tool(
        Tier.LOCAL,
        name="rename_file",
        description=tidier.rename_file.__doc__ or "",
        guard=tidier.guard,
        activity="renaming",
        sensitive_args=frozenset({"path", "new_name"}),
        rate_limit=(30, 3600),
        param_docs={"path": "Like 'Downloads/report.pdf'.", "new_name": "The new name, e.g. 'DBMS notes.pdf'."},
    )(tidier.rename_file)
    registry.tool(
        Tier.LOCAL,
        name="move_to_recycle_bin",
        description=tidier.move_to_recycle_bin.__doc__ or "",
        guard=tidier.guard,
        activity="moving it to the Recycle Bin",
        sensitive_args=frozenset({"path"}),
        rate_limit=(20, 3600),
        param_docs={"path": "Like 'Downloads/old setup.exe'."},
    )(tidier.move_to_recycle_bin)

    git = GitTools(resolve=reader.resolve, guard=reader.guard)
    registry.services["git"] = git

    def folder_guard(args: dict):
        return reader.guard({"path": args.get("folder", "")}) if args.get("folder") else reader.guard({"path": "?"})

    folder_doc = {"folder": "The project folder, like 'Documents/my-app'."}
    registry.tool(
        Tier.READ,
        name="git_status",
        description=git.git_status.__doc__ or "",
        guard=folder_guard,
        activity="checking the project",
        untrusted_output=True,
        param_docs=folder_doc,
    )(git.git_status)
    registry.tool(
        Tier.READ,
        name="summarise_project",
        description=git.summarise_project.__doc__ or "",
        guard=folder_guard,
        activity="looking at the project",
        untrusted_output=True,
        param_docs=folder_doc,
    )(git.summarise_project)


def register_todo(registry: ToolRegistry, todo: TodoList) -> None:
    """Phase 10: the to-do list and notes (private: only your voice), and Pomodoro sessions."""
    registry.services["todo"] = todo
    registry.tool(
        Tier.LOCAL,
        name="add_todo",
        activity="adding to your list",
        sensitive_args=frozenset({"item"}),
        param_docs={"item": "The thing to do, in the user's words."},
    )(todo.add_todo)
    registry.tool(Tier.READ, name="list_todos", activity="checking your list", owner_only=True)(todo.list_todos)
    which = {"which": "Its number as read out, or words from it."}
    registry.tool(Tier.LOCAL, name="complete_todo", activity="ticking it off", param_docs=which)(todo.complete_todo)
    registry.tool(Tier.LOCAL, name="remove_todo", activity="updating your list", param_docs=which)(todo.remove_todo)
    registry.tool(
        Tier.LOCAL,
        name="add_note",
        activity="taking a note",
        sensitive_args=frozenset({"text"}),
        param_docs={"text": "The note, in the user's words."},
    )(todo.add_note)
    registry.tool(
        Tier.READ,
        name="find_notes",
        activity="reading your notes",
        owner_only=True,
        param_docs={"query": "Words to look for; empty for the latest notes."},
    )(todo.find_notes)
    registry.tool(
        Tier.LOCAL, name="delete_note", activity="deleting a note", param_docs={"which": "Words from the note."}
    )(todo.delete_note)
    registry.tool(
        Tier.LOCAL,
        name="start_pomodoro",
        activity="starting a Pomodoro",
        param_docs={
            "rounds": "How many work rounds (default 4).",
            "work_minutes": "Minutes of work per round (default 25).",
            "break_minutes": "Minutes of rest between rounds (default 5).",
        },
    )(todo.start_pomodoro)
    registry.tool(Tier.LOCAL, name="stop_pomodoro", activity="stopping the Pomodoro")(todo.stop_pomodoro)


def register_power(registry: ToolRegistry, power: Power) -> None:
    """Phase 10: brightness and locking (Tier 1); shutting down or restarting on a card (Tier 2)."""
    registry.services["power"] = power
    registry.tool(
        Tier.LOCAL,
        name="brightness",
        activity="changing the brightness",
        param_docs={
            "percent": "Set it to this (0-100); -1 to leave as is.",
            "change": "Or change it by this much, e.g. 20 or -20.",
        },
    )(power.brightness)
    registry.tool(Tier.LOCAL, name="lock_pc", activity="locking the PC")(power.lock_pc)
    for fn in (power.shut_down_pc, power.restart_pc):
        registry.tool(Tier.OUTWARD, activity="preparing it", prepares=True, rate_limit=(5, 3600))(fn)
    registry.tool(Tier.LOCAL, name="cancel_shutdown", activity="cancelling the shutdown")(power.cancel_shutdown)


def register_web_search(registry: ToolRegistry, websearch: WebSearch) -> None:
    """Phase 10: searching the web and reading pages (online; their words are strangers' words)."""
    registry.services["websearch"] = websearch
    registry.tool(
        Tier.READ,
        name="web_search",
        description=websearch.web_search.__doc__ or "",
        activity="searching the web",
        needs_internet=True,
        stranger_content=True,
        param_docs={"query": "What to search for, in a few words."},
    )(websearch.web_search)
    registry.tool(
        Tier.READ,
        name="read_web_page",
        description=websearch.read_web_page.__doc__ or "",
        activity="reading the page",
        needs_internet=True,
        stranger_content=True,
        # An address from an email or another page could carry your data away in it: you OK it first.
        sensitive_args=frozenset({"url"}),
        rate_limit=(30, 3600),
        param_docs={
            "url": "The address the user said; empty when using result.",
            "result": "Or: the number of a result from the last web_search (1 = first); 0 when using url.",
        },
    )(websearch.read_web_page)


def register_news(registry: ToolRegistry, feeds: list[str], get=None) -> None:
    """Headlines from public RSS feeds (Google News India, BBC, The Hindu): online, other people's words."""
    from orion.proactive.news import NewsService

    service = NewsService(feeds, get=get)
    registry.services["news"] = service
    if service.feeds:
        registry.tool(
            Tier.READ,
            name="news",
            description=service.news.__doc__ or "",
            activity="reading the headlines",
            needs_internet=True,
            stranger_content=True,
            untrusted_output=True,
        )(service.news)


def register_whatsapp(registry: ToolRegistry, whatsapp=None) -> None:
    """Phase 9: writing a WhatsApp message for you to send. ORION never presses Send."""
    from orion.tools.whatsapp import WhatsApp

    whatsapp = whatsapp or WhatsApp()
    registry.services["whatsapp"] = whatsapp
    # Tier 1: it only fills in a chat on your screen. Text or a name from an email or the screen needs your OK.
    registry.tool(
        Tier.LOCAL,
        name="write_whatsapp",
        description=whatsapp.write_whatsapp.__doc__ or "",
        activity="writing a WhatsApp message",
        sensitive_args=frozenset({"to", "text"}),
        rate_limit=(10, 3600),
        param_docs={
            "to": "The name the user said, or a phone number; empty to pick the chat in WhatsApp.",
            "text": "The message, in the user's own voice (first person); never 'sir'.",
        },
    )(whatsapp.write_whatsapp)


def register_card_tools(registry: ToolRegistry, find_place=None) -> None:
    """Phase 8: maths, diagrams and maps on cards. Cards are data, drawn by ORION's own code."""
    from orion.diagram import Diagrams
    from orion.maths import Maths
    from orion.places import Places

    maths, diagrams, places = Maths(), Diagrams(), Places(find=find_place)
    registry.tool(
        Tier.READ,
        name="do_maths",
        description=maths.do_maths.__doc__ or "",
        activity="working it out",
        param_docs={
            "task": "solve, simplify, factor, expand, differentiate, integrate, plot or evaluate.",
            "problem": "The maths, e.g. 'x^2 - 5x + 6 = 0', 'sin(x)*x^2' or 'y = 2x + 1'.",
            "x_from": "For plot: where x starts (default -10).",
            "x_to": "For plot: where x ends (default 10).",
        },
    )(maths.do_maths)
    registry.tool(
        Tier.READ,
        name="show_diagram",
        description=diagrams.show_diagram.__doc__ or "",
        activity="drawing a diagram",
        param_docs={
            "flow": "Steps joined by '->', chains separated by ';', '[label]' labels an arrow.",
            "title": "A short title, e.g. 'The water cycle'.",
        },
    )(diagrams.show_diagram)
    # Finding places goes online: while the internet switch is off, the gatekeeper refuses it and ORION asks you.
    registry.tool(
        Tier.READ,
        name="show_map",
        description=places.show_map.__doc__ or "",
        activity="finding the places",
        needs_internet=True,
        param_docs={
            "places": "Place names separated by commas, e.g. 'Pune, Mumbai'.",
            "title": "A short title (optional).",
        },
    )(places.show_map)
    registry.services["maths"], registry.services["diagrams"], registry.services["places"] = maths, diagrams, places


def register_screen_tools(
    registry: ToolRegistry, base_url: str, vision_model: str = "", clicker=None, vision=None
) -> None:
    """Phase 7b: clicking in apps, drawing on screen, 3D models and quizzes, the conversation, and vision."""
    from orion.drawing import Pointer
    from orion.overheard import Overheard
    from orion.teach import Teacher
    from orion.tools.ui_control import Clicker

    pointer = Pointer(find=lambda targets: clicker.find(targets))
    clicker = clicker or Clicker(apps=registry.services.get("apps"))
    clicker.point = lambda marks, title: pointer.draw({"title": title, "marks": marks, "steps": []})
    # Clicking (Tier 1): by name, through UI Automation. Risky buttons (send, pay, delete, agree...) are never
    # pressed: they are pointed at for you. "target" from an email or the screen needs your OK first.
    registry.tool(
        Tier.LOCAL,
        name="click_on",
        description=clicker.click.__doc__ or "",
        activity="clicking",
        sensitive_args=frozenset({"target"}),
        rate_limit=(30, 60),
        param_docs={
            "target": "The button, menu, tab or link's name as shown on screen, e.g. 'File', 'Play', 'Save as'.",
            "app": "Optional: the app to click in (brought to the front first), e.g. 'Spotify'.",
        },
    )(clicker.click)
    # Drawing (Tier 0): outlines on a see-through layer. Nothing is clicked.
    registry.tool(
        Tier.READ,
        name="point_at",
        activity="pointing it out",
        param_docs={"what": "The button, menu or tab's name as shown on screen."},
    )(pointer.point_at)
    registry.tool(
        Tier.READ,
        name="show_me",
        activity="drawing the steps",
        param_docs={
            "steps": "The steps, separated by ';', each as 'Button name: what to do', e.g. "
            "'File: open the File menu; Save As: choose Save As; Save as type: pick PDF'. Use the exact names "
            "shown in the app.",
            "title": "A short title, e.g. 'Save as PDF'.",
        },
    )(pointer.show_me)
    registry.tool(Tier.READ, name="next_step", activity="drawing the next step")(pointer.next_step)
    registry.tool(Tier.READ, name="clear_drawing", activity="clearing the screen")(pointer.clear_drawing)
    registry.services["pointer"] = pointer
    registry.services["clicker"] = clicker

    teacher = Teacher()
    registry.tool(
        Tier.READ,
        name="show_3d_model",
        description=teacher.show_3d_model.__doc__ or "",
        activity="building the model",
        param_docs={"name": "Which model, e.g. 'methane', 'DNA helix', 'cone'."},
    )(teacher.show_3d_model)
    registry.tool(
        Tier.READ,
        name="start_quiz",
        description=teacher.start_quiz.__doc__ or "",
        activity="writing a quiz",
        param_docs={
            "topic": "What the quiz is on, e.g. 'DBMS normal forms'.",
            "questions": "One question per line: 'question | right answer | wrong answer | wrong answer'.",
        },
    )(teacher.start_quiz)
    registry.services["teacher"] = teacher

    # Listening in on a conversation: other people's words, so it is stranger content (no acting on them).
    overheard = Overheard()
    registry.tool(
        Tier.READ,
        name="recent_conversation",
        description=overheard.recent_conversation.__doc__ or "",
        activity="thinking about the conversation",
        owner_only=True,
        stranger_content=True,
        untrusted_output=True,
    )(overheard.recent_conversation)
    registry.services["overheard"] = overheard

    if vision_model or vision is not None:
        from orion.tools.vision import Vision

        vision = vision or Vision(base_url, vision_model)
        registry.tool(
            Tier.READ,
            name="look_at_screen",
            description=vision.look_at_screen.__doc__ or "",
            activity="looking at your screen",
            owner_only=True,
            untrusted_output=True,
            param_docs={"question": "What the user wants to know about what's on screen, in their words."},
        )(vision.look_at_screen)
        registry.services["vision"] = vision


def register_skills(registry: ToolRegistry, skills: Skills | None = None) -> Skills:
    """Skills (Phase 5c): your own how-tos, each declaring the tools it may use."""
    skills = skills or Skills()
    skills.available = lambda: {t.name for t in registry}
    registry.tool(
        Tier.LOCAL,
        name="save_skill",
        activity="saving a skill",
        # Words from an email, a file or the screen can't become a skill without asking.
        sensitive_args=frozenset({"steps"}),
        param_docs={
            "name": "A short name, e.g. 'exam prep'.",
            "steps": "The how-to in the user's own words.",
            "tools": "Comma-separated tool names the skill may use, e.g. 'urgent_emails, set_reminder'.",
        },
    )(skills.save_skill)
    registry.tool(
        Tier.READ,
        name="use_skill",
        activity="following your skill",
        owner_only=True,
        param_docs={"name": "The skill's name."},
    )(skills.use_skill)
    registry.tool(Tier.READ, name="list_skills", activity="checking skills")(skills.list_skills)
    registry.tool(
        Tier.LOCAL, name="delete_skill", activity="deleting a skill", param_docs={"name": "The skill's name."}
    )(skills.delete_skill)
    registry.services["skills"] = skills
    return skills


def register_mail(registry: ToolRegistry, source: str, mail_source=None, calendar_source=None) -> None:
    """Mail and calendar tools. Emails and calendar invites are written by other people (stranger_content):
    in a request where one was read, the gatekeeper refuses every action, except a draft reply or a tentative
    event that the user's own words ask for. Drafts are never sent; events invite no one."""
    if source not in MAIL_SOURCES:
        raise ValueError(f"Unknown mail source {source!r}: use one of {', '.join(MAIL_SOURCES)}")
    if source == "none" and mail_source is None:
        return
    from orion.mail.fake import FakeCalendar, FakeInbox
    from orion.mail.fake import _now as now
    from orion.mail.service import CalendarService, MailService, no_links

    online = False
    if mail_source is None and source == "gmail":
        from orion.mail.google import GmailSource, GoogleAuth, GoogleCalendarSource

        auth = GoogleAuth()
        mail_source, calendar_source = GmailSource(auth), GoogleCalendarSource(auth)
        registry.services["google"] = auth
        online = True  # real Gmail goes online: the internet switch applies (ORION asks while it's off)
    mail = MailService(mail_source or FakeInbox(), clock=now)
    calendar = CalendarService(calendar_source or FakeCalendar(), clock=now)
    calendar.address_for = mail._address_for
    calendar.known_address = lambda a: next(
        (f"an email from {m.sender}" for m in mail.source.messages() if m.address == a), ""
    )
    registry.tool(
        Tier.READ, name="check_inbox", activity="checking your email", stranger_content=True, needs_internet=online
    )(mail.check_inbox)
    registry.tool(
        Tier.READ, name="urgent_emails", activity="checking your email", stranger_content=True, needs_internet=online
    )(mail.urgent_emails)
    registry.tool(
        Tier.READ,
        name="search_mail",
        activity="searching your email",
        needs_internet=online,
        stranger_content=True,
        param_docs={"query": "A sender, subject or words, e.g. 'Priya' or 'electricity bill'."},
    )(mail.search_mail)
    registry.tool(
        Tier.READ,
        name="read_email",
        activity="reading an email",
        needs_internet=online,
        stranger_content=True,
        param_docs={"which": "Words from the sender or subject the user named (e.g. 'Accounts'), or a number."},
    )(mail.read_email)
    registry.tool(
        Tier.READ,
        name="calendar_events",
        activity="checking your calendar",
        needs_internet=online,
        stranger_content=True,
        param_docs={"day": "'today', 'tomorrow', a weekday, a date like '7 December', 'this week' or 'next week'."},
    )(calendar.calendar_events)
    registry.tool(
        Tier.READ,
        name="free_time",
        activity="checking your calendar",
        needs_internet=online,
        stranger_content=True,
        param_docs={"day": "'today', 'tomorrow', a weekday or a date.", "minutes": "Shortest useful slot, e.g. 30."},
    )(calendar.free_time)
    # Tier 1, undoable: a draft waits in Drafts for you; a tentative event sits on your own calendar.
    registry.tool(
        Tier.LOCAL,
        name="draft_reply",
        activity="writing a draft",
        needs_internet=online,
        stranger_content=True,  # its answer names the email's sender and subject
        after_stranger_if=REPLY_WORDS,
        rate_limit=(10, 3600),
        param_docs={
            "which": "Words from the sender or subject of the email to answer (e.g. 'Priya'), or its number.",
            "text": "The reply's words, as the user wants them (polite, short).",
        },
    )(mail.draft_reply)
    registry.tool(
        Tier.LOCAL,
        name="draft_email",
        activity="writing a draft",
        needs_internet=online,
        sensitive_args=frozenset({"to"}),
        rate_limit=(10, 3600),
        param_docs={
            "to": "Exactly the address or name the user said.",
            "subject": "A short subject.",
            "text": "The email's words, written as the user (first person) to the recipient; never 'sir'.",
        },
    )(mail.draft_email)
    # Tier 2 (Phase 6), off unless [tools] send_email = true: these only prepare the email and put it on a
    # confirmation card; it is sent when you click Send there (and type your PIN, if set). At most 5 an hour.
    registry.tool(
        Tier.OUTWARD,
        name="send_email",
        activity="preparing an email",
        needs_internet=online,
        needs_enabling=True,
        sensitive_args=frozenset({"to"}),
        rate_limit=(5, 3600),
        prepares=True,
        param_docs={
            "to": "Exactly the one address or name the user said.",
            "subject": "A short subject.",
            "text": "The email's words, written as the user (first person) to the recipient; never 'sir'.",
        },
    )(mail.send_email)
    registry.tool(
        Tier.OUTWARD,
        name="send_reply",
        activity="preparing a reply",
        needs_internet=online,
        needs_enabling=True,
        stranger_content=True,  # its card names the email's sender and subject
        rate_limit=(5, 3600),
        prepares=True,
        param_docs={
            "which": "Words from the sender or subject of the email to answer (e.g. 'Priya'), or its number.",
            "text": "The reply's words, written as the user (first person) to the sender; never 'sir'.",
        },
    )(mail.send_reply)
    registry.tool(
        Tier.LOCAL,
        name="add_tentative_event",
        activity="adding to your calendar",
        needs_internet=online,
        after_stranger_if=CALENDAR_ADD_WORDS,
        rate_limit=(10, 3600),
        guard=no_links,
        param_docs={
            "title": "What the event is, e.g. 'Gym' or 'Study DBMS'.",
            "day": "'today', 'tomorrow', a weekday or a date like '9 December'.",
            "start": "Start time, e.g. '18:30' or '6 pm'.",
            "minutes": "How long, in minutes (default 60).",
            "location": "Where, if the user said (optional).",
        },
    )(calendar.add_tentative_event)
    # Tier 2 (Phase 9), off unless [tools] send_invites = true: prepared on a confirmation card, sent on your click.
    registry.tool(
        Tier.OUTWARD,
        name="invite_to_event",
        activity="preparing an invitation",
        needs_internet=online,
        needs_enabling=True,
        sensitive_args=frozenset({"guests"}),
        rate_limit=(5, 3600),
        prepares=True,
        param_docs={
            "guests": "Exactly the names or addresses the user said, separated by commas.",
            "title": "What the event is.",
            "day": "'today', 'tomorrow', a weekday or a date.",
            "start": "Start time, e.g. '18:30' or '6 pm'.",
            "minutes": "How long, in minutes (default 60).",
            "location": "Where, if the user said (optional).",
        },
    )(calendar.invite_to_event)
    # Answering an invitation tells its organiser (Tier 2): off by default, only from a card you click. It finds
    # the invitation itself, and its output (event titles) is other people's words.
    registry.tool(
        Tier.OUTWARD,
        name="answer_invite",
        description=calendar.answer_invite.__doc__ or "",
        activity="preparing your answer",
        needs_enabling=True,
        prepares=True,
        stranger_content=True,
        rate_limit=(10, 3600),
        param_docs={
            "event": "Words from the invitation's title, e.g. 'project review'.",
            "answer": "'yes', 'no' or 'maybe'.",
        },
    )(calendar.answer_invite)
    registry.services["mail"] = mail
    registry.services["calendar"] = calendar
