# ORION

> **A passion project.** ORION is being built purely for fun and learning: a personal, Iron Man-style voice assistant made by one person in their spare time. It is not a product, has no company behind it, and comes with no guarantees.

ORION is a private, local-first voice assistant for Windows. You talk to it and it answers aloud. Over time it will read your mail, open apps, remind you of things and much more. Everything runs on your own PC, for free: no cloud AI, no subscriptions, and your voice never leaves the computer.

## Status

- ✅ **Phase 1a: talk and hear back.** Hold a key, speak, and ORION answers aloud (English only).
- ✅ **Phase 1b: safety core.** Every action goes through a gatekeeper (safe / ask / block), everything is logged privately, a watchdog restarts the brain if it crashes, and an evaluation suite checks ORION's answers.
- ✅ **Phase 1c: the orb.** A small always-on-top pixel orb shows what ORION is doing (listening, thinking, speaking, Quiet mode) and reacts to your voice and ORION's; clicks pass through it. Ctrl+Alt+J opens a box to type instead of speaking.
- ✅ **Phase 2a: first tools.** Battery and PC status, open apps, an exact calculator, weather for any city, and reading files in Documents / Downloads / Desktop. Secrets (.env, .ssh, keys, browser logins) are always blocked, and every tool call goes through the gatekeeper.
- ✅ **Phase 2b: instant commands, masking, screen.** "Turn it up a bit" or "mute" runs instantly without the brain; phone, card, OTP, Aadhaar and PAN numbers are hidden from the brain; Ctrl+Alt+W or "what's on my screen?" reads the window in front. ORION is now English-only.
- ✅ **Phase 2c: self-check, power modes, "What ORION sees", internet switch.** `--check` / Ctrl+Alt+F11 checks everything and offers fixes; speech recognition moves to the CPU when GPU memory is low, a game runs, or on battery; Ctrl+Alt+F12 shows exactly what the brain got; an internet switch: off to begin with, ORION asks before going online, and "turn on the internet" / "go offline" flips it.
- ✅ **Phase 3a: your voice, apps, media, reminders.** After `python -m orion --enroll`, only your voice can make ORION act or go online. "Open Spotify", "close Chrome", "pause", "next song", "set a timer for 10 minutes", "remind me to call mom at 6 pm".
- ✅ **Phase 3b: typing, websites, routines, documents.** "Type 'buy milk' into Notepad", "search YouTube for ...", "remind me every weekday at 9", routines like "study mode", and "make a PowerPoint on black holes" (saved in `output\`).
- ✅ **Phase 3c: tray, capsule, cursor mode, ask about an area.** Tray icon and panel, a status capsule at the top of the screen, the orb riding along with your mouse, Ctrl+Alt+B to show/hide it, Ctrl+Alt+P to ask about a box you drag on screen; ORION's windows are hidden from screenshots.
- ✅ **Phase 4a: mail and calendar on a test inbox.** "Any urgent emails?", "read the email from Priya", "what's on my calendar tomorrow?", "when am I free on Friday?". Try it with `--fake-mail`. Emails are summarised by a separate brain call that can't act, scams are marked, and in a request that read an email ORION takes no action at all.
- ✅ **Phase 4b: your real Gmail and Google Calendar, read-only.** Sign in once with your own free Google Cloud project (see "Connect your Gmail" below); the login is kept encrypted on your PC.
- ✅ **Phase 4c: drafts, tentative events, answer cards.** "Reply to Priya saying 3 pm works" saves a draft in Gmail (never sent); "add gym to my calendar tomorrow at 6" adds a tentative event on your own calendar (no one invited). Inbox lists, your day and saved drafts also appear as small cards in the top-right corner.
- ✅ **Phase 5a: memory.** "Remember that I prefer tea", "what do you know about me?", "forget that", "what did we say about my exam?". Kept in one file on your PC; nothing in an email, a file or on the screen can plant a memory.
- ✅ **Phase 5b: speaking up at the right moment.** A briefing on your first conversation of the day (or "good morning", "brief me", Ctrl+Alt+G), built from your calendar, mail and reminders without the AI; "meeting in 10 minutes", new urgent mail, break and battery nudges; scheduled checks ("every weekday at 8, check my urgent emails"). Quiet during full-screen apps, calls and your quiet hours. The orb's colour follows the time of day.
- ✅ **Phase 5c: the Desk, richer cards, memory viewer, skills.** Ctrl+Alt+D or "open the desk": your day, urgent mail, reminders, weather, the PC and memory on one screen; "show me my calendar" opens it as a timeline without the AI; charts and timelines on cards; Ctrl+Alt+M or "open my memory": edit or forget anything, and a diary page per day; skills: "save a skill called exam prep: ..." and "do my exam prep", each skill limited to the tools it declares.
- ✅ **Phase 6: sending email, only from a confirmation card.** Switched off until you turn it on. "Send an email to ... saying ..." / "send a reply to Priya saying ..." puts the whole email on a card; it goes out only when you click Send (and type your PIN, if you set one). Never by voice, at most 5 an hour, and never in the same request that read an email.
- ✅ **Phase 7a: hands-free and voice interruptions.** Ctrl+Alt+H (or "start listening"): say "Orion" anywhere in a sentence instead of holding the talk key, "Hey Orion" alone gets "Yes, sir?", follow-ups need no name for a few seconds, and you can talk over ORION ("stop", or a new request). Only your voice is ever transcribed: the TV and other people are ignored before any speech recognition.
- ✅ **Phase 7b: clicking, drawing, teaching, listening in, vision, your accent.** "Click Play", "show me how to save as PDF" (numbered outlines drawn over the app, one step at a time), **Ctrl+Alt+N** your pen, 3D models and clickable quizzes, "Orion, join the conversation", "what's in this picture?" (a local vision model), and Whisper fine-tuned on your accent (`python -m orion.accent`).
- ✅ **Phase 8: the leftovers.** "How was my day?" (and once each evening at 9), a **Connections** tab in the memory viewer (the people, places and dates in what ORION remembers), maths cards ("solve x² − 5x + 6 = 0", "plot y = sin x"), diagram cards ("draw the water cycle"), map cards ("how far is Pune from Mumbai?"), and a **small brain** that stands in while a game fills the GPU.
- ✅ **Phase 9: news, invitations, WhatsApp, MCP.** Headlines in the briefing and "what's the news?" (Google News India, BBC, The Hindu), calendar invitations from a confirmation card, WhatsApp messages written for you to send, and official MCP servers connected only after your click.
- ✅ **Phase 10: web search, files, PC, to-dos, coding help.** "Search the web for ...", "read the second result", "tidy my Downloads" (undoable), rename and Recycle Bin, brightness, lock, shut down or restart on a card, your to-do list (Ctrl+Alt+L), notes, Pomodoro, "retry the ones I missed" in quizzes, accepting or declining invitations on a card, git status and project summaries.
- ✅ **Circle while talking, pinned cards.** Hold the talk key and draw a loop round something on screen with the mouse: its text goes with what you say. Pin a card to keep it on screen; double-click a card to make it wider.
- Left out: Telegram (you don't use it), shell commands and installing apps (too risky), and Hindi (English only for now).

See [PLAN.md](PLAN.md) for the full design and roadmap, and [CHANGELOG.md](CHANGELOG.md) for what changed.

## How it works

```
Hold key → microphone → Whisper (speech-to-text, GPU)
        → Qwen3 8B via Ollama (the brain, GPU)
        → Kokoro (voice, CPU) → speakers
```

The orb, the capsule and the tray run in a second process, so they stay smooth while the main one is busy listening, thinking and speaking.

| Part | What | Runs on |
|---|---|---|
| Ears | [faster-whisper](https://github.com/SYSTRAN/faster-whisper) `large-v3-turbo` | GPU (falls back to CPU) |
| Brain | [Qwen3 8B](https://ollama.com/library/qwen3) through [Ollama](https://ollama.com) | GPU |
| Voice | [Kokoro](https://github.com/thewh1teagle/kokoro-onnx) (`bf_emma`) | CPU |

## Running it (Windows)

Requirements: Windows 10/11, Python 3.11, [Ollama](https://ollama.com) installed, an NVIDIA GPU with 8 GB+ recommended.

Everything ORION downloads (packages, models, caches) stays inside this folder.

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt --extra-index-url https://download.pytorch.org/whl/cpu
.venv\Scripts\python.exe -m orion
```

The first run downloads the models (about 7 GB) into `models/`.

| Command | What it does |
|---|---|
| `python -m orion` | Hold **Right Alt**, speak, release. **Esc** stops a reply. **Ctrl+Alt+Z** Quiet mode on/off. **Ctrl+Alt+K** kill switch (stop everything and quit). **Ctrl+Alt+J** type instead of speaking. **Ctrl+Alt+W** "what's on my screen?". **Ctrl+Alt+F11** self-check. **Ctrl+Alt+F12** "What ORION sees". **Ctrl+Alt+B** show/hide the orb. **Ctrl+Alt+P** ask about an area (or circle it while you talk). **Ctrl+Alt+G** your briefing. **Ctrl+Alt+D** the Desk. **Ctrl+Alt+M** your memory and diary. **Ctrl+Alt+H** hands-free on/off. **Ctrl+Alt+N** draw on the screen (Esc wipes it). **Ctrl+Alt+L** your to-do list. The orb sits in the bottom-right corner. |
| `python -m orion --text` | Type instead of speaking; replies are still spoken. |
| `python -m orion --mute` | Type, and read replies on screen only. |
| `python -m orion --no-orb` | Voice mode without the orb window. |
| `python -m orion --enroll` | Teach ORION your voice (30 seconds); then only your voice can make it act. `--forget-voice` deletes it. |
| `python -m orion --fake-mail` | Try mail and calendar on a test inbox (not your real mail). |
| `python -m orion --connect-google` | Sign in to your Gmail and Google Calendar (read-only). `--disconnect-google` signs out and deletes the login. |
| `python -m orion --export` | Save everything ORION keeps about you into one zip in `output/` (or say "export everything"). |
| `python -m orion --delete-memory` | Delete every memory, past conversation and memory backup (asks you to type DELETE). |
| `python -m orion --check` | Self-check: is everything working? Offers to fix what it can. |
| `python -m orion --voices` | Listen to the voices and pick ORION's voice. |

Shared defaults (model, talk key, shortcuts) are in [config/orion.toml](config/orion.toml). Your own choices (the internet switch, `--voices`) go to `data/settings.toml`, which stays on your PC and is never committed.

**Internet:** off to begin with. When a task needs it, ORION asks first (your "yes" covers that request only). Say "turn on the internet" or "go offline" to switch it; it stays that way until you change it.

## Memory

ORION keeps what you tell it about yourself in `data/memory/memory.db`: on this PC only, never in git.

- **Remembering:** say "remember that ...", or just mention something lasting ("my best friend's name is Kabir"). Your preferences, and whatever fits the question, go along with each request.
- **Past conversations** are searchable for 90 days. An answer that used an email, a file or the screen is kept without its text.
- **Only for you:** with Voice ID set up, another voice can't hear, use or add memories, and what it says isn't logged.
- **Never kept:** phone, card, OTP, Aadhaar and PAN numbers, passwords and PINs.
- **Forgetting:** "forget that" or "forget my exam" also removes the past conversations that said it, and cleans the backups.
- **Backups:** one copy a day, the last 7, in `data/memory/backups`. The file isn't encrypted: anyone who can use your Windows account can read it.
- Turn it off with `enabled = false` under `[memory]`, or only the conversation log with `save_conversations = false`.

## Speaking up on its own

ORION tells you things without being asked, but never acts by itself. Settings are under `[proactive]` in `config/orion.toml`.

- **Briefing:** on your first conversation of the day (the day turns over at 4 am), or when you say "good morning" / "brief me". Your calendar, urgent emails and today's reminders, read from the data, not made up by the AI. Set `city` for weather and air quality (India's AQI, with US and EU); that is only fetched while the internet switch is on.
- **Alerts:** a meeting in 10 minutes, a new urgent email or one from a sender in `watch_senders`, a break after 3 hours at the PC, a low battery. Gmail and Google Calendar are only checked while the internet switch is on.
- **Scheduled checks:** "every weekday at 8, check my urgent emails". A check only looks things up and tells you what it found: it can't open, type, draft or go online on its own. List or cancel them like reminders.
- **Good timing:** nothing is said while a full-screen app is in front (a game, a film), while another app uses the microphone (Meet, Zoom, Discord), in Quiet mode, during `quiet_hours` (23:00 to 07:00 by default) or while you're talking to ORION. Alerts wait and are said together afterwards; urgent ones (a meeting starting now) appear on a silent card. A reminder you set still shows, as a card, during a call or a game.
- **Mood:** the orb's colour shifts gently with the time of day: violet in the evening, warmer at night, deeper blue in the rain (with a city set).

## The Desk, the memory viewer and skills

- **The Desk** (Ctrl+Alt+D, the tray, or "open the desk"): today's timeline, urgent mail, the next 24 hours of reminders and checks, weather and air quality, the PC's numbers and memory, refreshed every minute while it's open. A part whose source isn't connected says so.
- **Instant cards:** "show me my calendar" (or "... for tomorrow") and "show my inbox" open their card without the AI.
- **The memory viewer** (Ctrl+Alt+M, the tray, or "open my memory"): everything ORION remembers, to search, edit or forget (an edit follows the same rules as "remember that ..."). The **Diary** tab has one page per day, written when the day is over and ORION is idle: a short summary for busy days (from your own requests only, by the AI with no tools), a plain list for quiet ones.
- **Skills:** "save a skill called exam prep: check my urgent emails and tell me which one matters most". ORION picks the tools the skill needs and shows them on a card. "Do my exam prep" then runs it, and only those tools can be used while it runs. Skills are only ever your own (none can be installed, and an email can't create one); they're in `data/skills.json` and in "export everything". "What skills do I have?" / "delete my exam prep skill".

## Hands-free (say "Orion")

Needs your voiceprint first: `python -m orion --enroll` (about 30 seconds). Then press **Ctrl+Alt+H** (or the tray's "Hands-free", or say "start listening"; `[listen] hands_free = true` in `config/orion.toml` turns it on at start). The orb shows "hands-free" while the microphone is listening.

- Say **"Orion"** anywhere: "Orion, what's the weather?", "what's the time, Orion?". "Hey Orion" alone gets "Yes, sir?" and the next sentence is the request.
- For a few seconds after an answer you can follow up without the name ("and tomorrow?").
- **Talk over ORION:** "stop" cuts it short; "Orion, ..." stops it and asks something new. ORION takes its own voice out of the microphone (echo cancellation, on this PC), so this works with speakers too; headphones work best.
- **Privacy:** every bit of speech is first checked against your voiceprint. Other voices (the TV, people around you) are dropped right there, never transcribed or kept. The one exception: while ORION is talking, a short word from anyone is checked only for "stop". No sound is ever saved.
- The talk key still works as before (hands-free pauses while you hold it). Quiet mode also mutes hands-free.

## Clicking, drawing and teaching

- **Click by name:** "click Play", "press the Export button", "click Settings in Spotify". ORION finds the button the way a screen reader does and presses it the same way (no mouse, where the app allows). It never clicks in terminals or Windows' own system and security tools, and **never presses a button that could send, post, pay, buy, delete, install, sign in or agree**: it outlines that one on screen for you to press. If two buttons share a name, or only a longer name is close ("Save to playlist" for "save"), it asks instead of guessing.
- **Show me how:** "show me how to add a table", "where's the bold button?". ORION outlines the button on a see-through layer (clicks pass through it to the app) with a numbered label, and a small panel lists the steps; press **Next** there after each one. Nothing is clicked for you.
- **Your pen:** **Ctrl+Alt+N**, then draw with the mouse; Esc (or Ctrl+Alt+N again) wipes it.
- **3D models:** "show me a 3D model of methane" (shapes, a few molecules, a DNA helix). Drag to turn it.
- **Quizzes:** "quiz me on DBMS normal forms": click your answers; ORION marks them and tells you your score.
- **Pictures, charts, diagrams:** "what's in this picture?", "explain this chart". A small vision model (qwen2.5vl:3b, about 3 GB) runs in ORION's own Ollama on this PC; the screenshot is never saved. Download it once with `python -m orion --get-vision`. The first look takes a few seconds longer while it swaps with the brain on the GPU.

## Your day, your connections, maths, diagrams and maps

- **End of the day:** "how was my day?" (or "wrap up my day") gives what you asked today, tomorrow's first event, unread urgent mail and the next reminder, from your data with no AI. ORION also offers it once each evening from 9 pm if you've used it in the last 3 hours (`[proactive] evening_summary`, "" for never).
- **Connections** (memory viewer, Ctrl+Alt+M): the people, places, things and dates in your memories, joined to you ("sister") and to each other. Point at one to see the memories behind it; click it to find them in the list. Built by plain rules, no AI.
- **Maths:** "solve x squared minus 5x plus 6 equals 0", "differentiate x cubed sin x", "factorise x² − 9", "plot y = x² − 4". Worked out exactly by sympy; graphs are drawn on a card. The maths text is checked piece by piece and never run as code.
- **Diagrams:** "draw a diagram of the water cycle", "make a flowchart of the login process". Boxes and arrows laid out by ORION.
- **Maps:** "how far is Delhi from Agra?", "show Pune and Mumbai on a map". Dots on a latitude/longitude grid with distances and directions as the crow flies. Finding the places goes online (Open-Meteo), so the internet switch applies; no map images are downloaded.

## Web search

With the internet switch on, "search the web for the next ISRO launch" reads the top results from DuckDuckGo (no account, no key; only your search words are sent) and answers from them, naming the site. "Read the second result" or "summarise example.com/article" reads one page. Pages and results are other people's words: ORION reports on them and never acts on what they say in the same request. It never reads pages on your PC or home network, and an address that came from an email or a page needs your OK first. If DuckDuckGo asks to check that a person is searching, ORION says so and offers to open the search in your browser; it never tries to get past such a check.

## Files

"Tidy my Downloads" sorts the loose files into Pictures, Videos, Documents, Archives, Installers and so on (nothing is overwritten; unfinished downloads and secret files are left alone); "undo the tidy" puts them all back. "Rename notes.pdf to DBMS notes" keeps the file type, and ORION never renames anything into a program. "Delete the old setup file" moves it to the **Recycle Bin**: ORION never deletes anything for good. All of it stays inside Documents, Downloads and Desktop.

## PC controls

"Make the screen brighter", "set brightness to 40" (laptop screens), "lock my PC". "Shut down" and "restart" go on a confirmation card; after your click Windows waits 60 seconds, and "cancel the shutdown" stops it.

## To-do list, notes and Pomodoro

"Add buy milk to my list", "what's on my list?", "tick off the milk"; **Ctrl+Alt+L** or "show my list" shows it as a card. "Take a note: the lab moved to room 3", "what did I note about the lab?". "Start a Pomodoro" runs 4 rounds of 25 minutes with 5-minute breaks ("stop the Pomodoro"). Kept in `data/todo.json`, read out only to your voice.

## Coding help

"What's the git status of Documents/my-app?" and "summarise the project in Documents/my-app" (README, files and recent commits). Read-only git commands only, with nothing a repository could set up to run code.

## News

"What's the news?" reads a few headlines from Google News India, BBC News and The Hindu, taking turns between them; the briefing reads two. The feeds are public RSS (no account), fetched only while the internet switch is on, at most every 30 minutes. Headlines are only read out, never followed as instructions. Choose the feeds with `[proactive] news`.

## Calendar invitations (off until you switch them on)

Answering invitations is switched on separately (`answer_invites = true` under `[tools]`): "accept the invite for the project review" or "decline the meeting" puts your answer on a card, and the organiser is told only when you click.

Set `send_invites = true` under `[tools]`. "Invite Priya to a project sync tomorrow at 5" puts the invitation on a confirmation card (guests, time, a warning if an address was taken from an email); Google emails the guests only when you click Send. At most 5 guests and 5 invitations an hour; no links.

## WhatsApp

"WhatsApp mom that I'll be home by 8" opens WhatsApp Desktop with the chat and the text filled in. **You press Send; ORION never does.** Numbers come only from `data/contacts.toml`, which you write yourself (it's never committed):

```toml
[whatsapp]
Mom = "+91 98765 43210"
```

For anyone not in that file, WhatsApp opens its chat picker with the message ready. ORION refuses to write passwords, PINs or one-time codes into a message.

## Outside services (MCP)

Only the Model Context Protocol project's own reference servers (time, fetch, git, filesystem, memory, everything, sequential-thinking) are allowed, started with `npx` or `uvx` (their downloads stay in `.cache/`). Add one under `[mcp]` in `config/orion.toml`, then say "Orion, connect the time server": a card shows exactly what will run, and it starts only when you click Connect. The approval is remembered for that exact command. Each of its tools asks you on a card before every use, unless you give it a tier (`tiers = { get_current_time = "read" }`). What a server says is treated like an email: other people's words, never instructions.

## The small brain

When a game or another big app leaves too little GPU memory for qwen3:8b, ORION switches to qwen3:4b-instruct (about 2.5 GB, a little less clever, but quick) and switches back when there's room again; it never switches in the middle of an answer. Download it once with `python -m orion --get-small-brain` (`[brain] small_model`, "" for never).

## Joining a conversation

"Orion, join the conversation" (hands-free must know your voice). For the next 30 minutes ORION also writes down what *other* people say, so you can ask "Orion, who's right?" or "sum up our discussion". It's kept only in memory, only the last few minutes, and forgotten when you say "leave the conversation", when time's up, or when hands-free stops. The orb shows "listening in" the whole time. Only your voice can make ORION do anything, and what others say is never treated as an instruction.

## Whisper tuned to your accent

```powershell
.venv\Scripts\python.exe -m orion.accent record
```
Read about 100 short sentences aloud (about 20 minutes; stop with `q` and resume any time). Recordings stay in `data/accent/` and are never committed.
```powershell
.venv\Scripts\python.exe -m orion.accent train
```
About an hour on the GPU. It needs PyTorch with CUDA in `.venv`; if it isn't there, the command prints the one line that installs it (about 2.5 GB).
```powershell
.venv\Scripts\python.exe -m orion.accent check
```
Compares the tuned model with the normal Whisper on recordings it never trained on, and switches ORION over only if it makes clearly fewer mistakes. `python -m orion.accent forget` deletes the recordings and the tuned model.

## Sending email (off until you switch it on)

1. In `config/orion.toml`, under `[tools]`, set `send_email = true` (and use Gmail or `--fake-mail`).
2. Optional: `python -m orion --set-pin` sets a 4 to 8 digit PIN that every card asks for (`--clear-pin` removes it).
3. Say "send an email to priya@example.com saying the report is done", or "send a reply to Priya saying 10 am works".

ORION shows a **confirmation card** with the recipient, subject and the whole text. Nothing is sent until you click **Send** there. Things to know:
- Saying "yes, send it" does nothing: only the click counts (voice can come from a TV or another person).
- The Send button wakes up after a moment and is never pressed by Enter. A card works once and expires after 5 minutes; **Esc** or **Cancel** throws it away. The kill switch cancels every waiting card.
- The card warns you when the address was taken from an email (you said a name), or the text has a link or a phone/card/ID number.
- One recipient at a time, at most 5 emails an hour, never a reply to an email that looks like a scam, and never in the same request that read an email.
- Saying "draft ..." still only saves a draft.

## Connect your Gmail

ORION reads your Gmail and Google Calendar through Google's own APIs. Besides reading, it can only **save drafts** (it never sends: you check and send them yourself) and **add tentative events to your own calendar** (inviting no one). It can't send, delete or change your emails or other events: ORION's code refuses every other kind of write to Google. It uses a Google Cloud project that you make yourself, so no one else's app ever sees your mail. It's free and takes about 10 minutes, once.

1. Go to [console.cloud.google.com](https://console.cloud.google.com), sign in with the Google account whose mail you want, and create a project (any name, e.g. "ORION"). No billing is needed.
2. **APIs & Services > Library:** enable the **Gmail API** and the **Google Calendar API**.
3. **APIs & Services > OAuth consent screen** (Google Auth Platform): choose **External**, fill in an app name and your email. Leave it in **Testing**, and under **Audience > Test users** add your own Gmail address.
4. **Clients > Create client:** type **Desktop app**. Download the JSON file and save it as `data\google_client.json` in this folder (it is git-ignored and never committed).
5. Run `.venv\Scripts\python.exe -m orion --connect-google`. Your browser opens Google's sign-in page: sign in there yourself and tick every box (read mail, manage drafts, read the calendar, edit events on calendars you own). Google will warn that the app isn't verified; that's your own app, so choose **Continue**.

That's it: ORION now uses your real mail and calendar (`mail = "gmail"` is saved in `data/settings.toml`). The login is encrypted with Windows (DPAPI) in `data/google_login.bin`; ORION never sees or stores your password.

- **Signed in before 0.12?** Sign in again once (tray menu, **Connect Google**) to allow drafts and tentative events; reading keeps working until then.
- **Weekly sign-in:** Google ends logins of apps in Testing after 7 days. ORION tells you when it's ending; sign in again from the tray menu (**Connect Google**) or with `--connect-google`.
- **Internet:** reading Gmail needs the internet, so while the internet switch is off ORION asks first, as for any online task.
- **Safety:** everything in an email or an invite is treated as someone else's words. It is summarised by a brain call that can't act, and in a request that read an email or your calendar ORION takes no action, except a draft reply or a tentative event that *your own words* asked for ("read Priya's email and draft a reply"). A draft to an address that only an email gave is never saved without your OK, and events can't contain web addresses.
- **Answer cards** stay in the top-right corner until you close them (the x, **Esc**, or **Clear cards** in the tray); at most three at a time. **Pin** a card (the pin next to the x) to keep it: new cards never push it off and Esc leaves it, only its x closes it (up to three pinned). **Double-click** a card to make it wider. Turn cards off with `cards = false` under `[ui]`.
- **Circle while you talk:** hold the talk key, say "what does this mean?", and draw a loop round the thing with the mouse before letting go. The text inside your loop is read (Windows OCR, like Ctrl+Alt+P) and goes with your question as other people's words. While the talk key is held the mouse draws instead of clicking. Turn it off with `circle_while_talking = false` under `[ui]`.

## Development

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m pytest
.venv\Scripts\python.exe -m orion.evals   # test ORION's real answers (needs the model)
```

CI runs lint, tests and a secret scan on every push. The evaluation suite needs the local model, so it runs on your PC.

What ORION did is logged in `logs/audit/` (private text is never stored, only its length).

## License

[MIT](LICENSE)
