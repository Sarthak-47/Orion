"""Per-request tool selection by meaning: offer the brain only the tools a question needs.

Fewer tool descriptions leave more of the small model's memory for the conversation, and offering
no tools for small talk stops it calling tools nobody asked for. A tool counts as relevant if the
question (or the one before it, for follow-ups like "and tomorrow?") is close in meaning to one of
the tool's example questions, or the keyword router already flagged it.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

# Groups of tools that belong together: offering one offers the group.
GROUPS: dict[str, list[str]] = {
    "pc": ["pc_status"],
    "apps": ["running_apps", "open_app", "close_app", "switch_to_app"],
    "media": ["play_pause", "next_track", "previous_track"],
    "reminders": ["set_reminder", "set_timer", "list_reminders", "cancel_reminder", "schedule_job"],
    "typing": ["type_text", "open_app", "switch_to_app"],
    "web": ["open_website", "search"],
    "routines": ["save_routine", "run_routine", "list_routines", "delete_routine"],
    "skills": ["save_skill", "use_skill", "list_skills", "delete_skill"],
    "documents": ["create_document"],
    "maths": ["calculate", "do_maths"],
    "weather": ["weather"],
    "files": ["read_file", "list_folder"],
    "screen": ["read_screen", "look_at_screen"],
    "clicking": ["click_on", "point_at", "switch_to_app"],
    "drawing": ["show_me", "point_at", "next_step", "clear_drawing"],
    "teaching": ["show_3d_model", "start_quiz", "show_diagram"],
    "places": ["show_map", "weather"],
    "news": ["news"],
    "websearch": ["web_search", "read_web_page"],
    "tidy": ["organise_folder", "undo_tidy", "rename_file", "move_to_recycle_bin", "list_folder"],
    "power": ["brightness", "lock_pc", "shut_down_pc", "restart_pc", "cancel_shutdown"],
    "todo": ["add_todo", "list_todos", "complete_todo", "remove_todo"],
    "notes": ["add_note", "find_notes", "delete_note"],
    "pomodoro": ["start_pomodoro", "stop_pomodoro"],
    "code": ["git_status", "summarise_project", "read_file", "list_folder"],
    "messages": ["write_whatsapp"],
    "conversation": ["recent_conversation"],
    "mail": [
        "check_inbox",
        "urgent_emails",
        "search_mail",
        "read_email",
        "draft_reply",
        "draft_email",
        "send_email",
        "send_reply",
    ],
    "calendar": ["calendar_events", "free_time", "add_tentative_event", "invite_to_event", "answer_invite"],
    "memory": ["remember", "forget", "memories", "recall", "export_everything"],
    "volume": ["volume_status", "volume_up", "volume_down", "set_volume", "mute", "unmute"],
}

EXAMPLES: dict[str, list[str]] = {
    "pc": [
        "how is my battery",
        "how much charge is left",
        "is my laptop plugged in",
        "how much RAM is being used",
        "how much disk space do I have",
        "is my CPU busy",
        "why is my PC slow",
    ],
    "apps": [
        "which apps are open",
        "what programs are running",
        "what do I have open",
        "open spotify for me",
        "close chrome",
        "switch to my code editor",
        "launch the calculator",
    ],
    "media": [
        "pause the music",
        "play the next song",
        "skip this track",
        "go back to the previous song",
        "resume the video",
    ],
    "typing": [
        "type hello in notepad",
        "write this down in my notes",
        "type my address into the form",
        "open notepad and type a shopping list",
    ],
    "web": [
        "search youtube for the gta 6 trailer",
        "open youtube",
        "google the best laptops under 80000",
        "open gmail in the browser",
        "look up black holes on wikipedia",
        "play hum nawa mere on spotify",
    ],
    "documents": [
        "make a powerpoint on black holes",
        "create a presentation about climate change",
        "write a word document about my project",
        "make a pdf with my study plan",
        "prepare slides for my seminar",
    ],
    "skills": [
        "save a skill called exam prep that checks my urgent emails and sets a reminder",
        "remember how to do this as a skill",
        "what skills do I have",
        "delete my exam prep skill",
        "teach you a new skill",
    ],
    "routines": [
        "create a routine called study mode that opens vs code and sets the volume to 30",
        "what routines do I have",
        "delete my study mode routine",
        "make a routine for gaming",
    ],
    "reminders": [
        "remind me to call mom at 6 pm",
        "set a timer for 10 minutes",
        "what reminders do I have",
        "cancel my reminder",
        "wake me up in 20 minutes",
        "remind me in an hour to drink water",
        "every weekday at 8 check my urgent emails",
        "every morning at 7 tell me the weather in Pune",
    ],
    "maths": [
        "what is 18 percent of 2450",
        "calculate 345 times 12",
        "what is the square root of 784",
        "split 2400 between 3 people",
        "how much is 15% tip on 860",
        "convert 5 kilometres to miles",
        "solve x squared minus 5x plus 6 equals 0",
        "differentiate x cubed sin x",
        "plot y equals x squared",
        "factorise x squared minus 9",
        "integrate 2x plus cos x",
    ],
    "weather": [
        "what's the weather today",
        "will it rain tomorrow",
        "how hot is it in Delhi",
        "do I need an umbrella",
        "weather forecast for Chennai",
    ],
    "files": [
        "read my notes file",
        "what's in my downloads folder",
        "open the report in documents and summarise it",
        "list the files on my desktop",
        "what does my todo list say",
    ],
    "clicking": [
        "click the play button",
        "press save",
        "click on the file menu",
        "hit next in spotify",
        "click settings",
    ],
    "drawing": [
        "show me how to save this as a pdf",
        "where is the bold button",
        "walk me through changing the font",
        "point out the mute button",
        "next step",
        "clear the drawing",
    ],
    "teaching": [
        "show me a 3d model of methane",
        "what does a dna helix look like",
        "quiz me on the solar system",
        "test me on dbms normal forms",
        "make a quiz about python lists",
        "draw a diagram of the water cycle",
        "make a flowchart of the login process",
        "show me how photosynthesis works as a diagram",
    ],
    "websearch": [
        "search the web for the latest iPhone price",
        "who won the match last night",
        "look up when the next ISRO launch is",
        "read that article",
        "open the second result and summarise it",
        "what does this page say",
        "find out the population of Japan",
    ],
    "tidy": [
        "tidy up my downloads folder",
        "organise my desktop",
        "rename the report to final report",
        "delete the old setup file",
        "move this file to the recycle bin",
        "undo the tidy",
    ],
    "power": [
        "make the screen brighter",
        "turn the brightness down",
        "set brightness to 40",
        "lock my pc",
        "shut down the computer",
        "restart my laptop",
        "cancel the shutdown",
    ],
    "todo": [
        "add buy milk to my list",
        "what's on my to-do list",
        "tick off the assignment",
        "I finished the laundry, cross it off",
        "remove call the bank from my list",
        "show my list",
    ],
    "notes": [
        "take a note: the wifi password is on the router",
        "make a note that the lab moved to room 3",
        "what did I note about the wifi",
        "read my notes",
    ],
    "pomodoro": [
        "start a pomodoro",
        "help me focus for an hour",
        "start a focus session",
        "stop the pomodoro",
    ],
    "code": [
        "what's the git status of my project",
        "do I have uncommitted changes in my app",
        "summarise the project in Documents",
        "what is this repo about",
    ],
    "messages": [
        "whatsapp mom that I'll be late",
        "send a whatsapp to Rahul saying happy birthday",
        "message Priya on whatsapp",
    ],
    "news": [
        "what's the news today",
        "any headlines",
        "what's happening in the world",
        "tell me the top stories",
    ],
    "places": [
        "show Pune and Mumbai on a map",
        "how far is Delhi from Agra",
        "where is Shimla",
        "what's the distance between Bangalore and Chennai",
    ],
    "conversation": [
        "who's right",
        "what do you think",
        "settle this for us",
        "what did she just say",
        "sum up our discussion",
    ],
    "screen": [
        "what's in this picture",
        "explain this chart",
        "what's on my screen",
        "explain this error",
        "what am I looking at",
        "read this page for me",
        "summarise this window",
    ],
    "mail": [
        "any new emails",
        "check my mail",
        "do I have any urgent emails",
        "what did priya email me about",
        "read me the latest email",
        "anything important in my inbox",
        "did the placement cell send anything",
        "reply to priya saying I'll be there",
        "draft an email to my professor asking for an extension",
        "write back to the college office",
        "send an email to priya saying the report is done",
        "send a reply to the placement cell",
    ],
    "calendar": [
        "what's on my calendar today",
        "do I have any meetings tomorrow",
        "when am I free on friday",
        "what's my schedule this week",
        "when is my next meeting",
        "am I busy this evening",
        "add gym to my calendar tomorrow at 6",
        "block an hour on friday to study DBMS",
        "invite Priya to a project sync tomorrow at 5",
        "accept the invite for the project review",
        "decline the meeting invitation",
        "put the dentist on my calendar for monday at 11",
    ],
    "memory": [
        "remember that I prefer tea",
        "my sister's name is Ananya",
        "I'm vegetarian",
        "what do you know about me",
        "forget that",
        "what did I tell you about my exam",
        "what did we talk about yesterday",
        "export everything you know about me",
    ],
    "volume": [
        "what's the volume",
        "turn the volume up",
        "set the volume to 30",
        "mute the sound",
        "it's too loud",
        "turn the music down a little",
        "make the music louder",
        "the video is too quiet",
    ],
}

THRESHOLD = 0.55
NEAR_TOP = 0.05  # also keep groups this close to the best one (but no further)


class ToolSelector:
    def __init__(self, embed: Callable[[list[str]], np.ndarray]) -> None:
        self._embed = embed
        texts, owners = [], []
        for group, examples in EXAMPLES.items():
            texts += examples
            owners += [group] * len(examples)
        self._vectors = embed(texts)
        self._owners = owners

    def scores(self, text: str) -> dict[str, float]:
        sims = self._vectors @ self._embed([text])[0]
        best: dict[str, float] = {}
        for group, s in zip(self._owners, sims, strict=True):
            best[group] = max(best.get(group, -1.0), float(s))
        return best

    def groups(self, *texts: str) -> set[str]:
        """Tool groups relevant to any of these texts (the question, and the one before it)."""
        chosen: set[str] = set()
        for text in texts:
            if text and text.strip():
                scores = self.scores(text)
                top = max(scores.values())
                chosen |= {g for g, s in scores.items() if s >= THRESHOLD and s >= top - NEAR_TOP}
        return chosen

    def tools(self, *texts: str) -> set[str]:
        return {name for g in self.groups(*texts) for name in GROUPS[g]}
