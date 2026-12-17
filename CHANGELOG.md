# Changelog

## 0.22.0 — Circle while talking, pinned cards

- **Circle while you talk:** hold the talk key and draw a loop round something; its text (OCR) goes with your question, marked as untrusted. `[ui] circle_while_talking` (on).
- **Pinned cards:** the pin next to the x keeps a card through new cards and Esc (up to three). **Double-click** a card to make it wider.

## 0.21.0 — Phase 10: finishing the feature list

- **Web search** (`web_search`, `read_web_page`): reads DuckDuckGo's results and pages, online only, strangers' words; never this PC or the home network; never past a human check.
- **Files** (`organise_folder` with `undo_tidy`, `rename_file`, `move_to_recycle_bin`): Tier 1, inside the read folders only, never a permanent delete.
- **PC** (`brightness`, `lock_pc`; `shut_down_pc` / `restart_pc` on a card; `cancel_shutdown`).
- **To-do list and notes** (`add_todo`, `list_todos`, `complete_todo`, `remove_todo`, `add_note`, `find_notes`, `delete_note`), Ctrl+Alt+L card, "show my list"; **Pomodoro** (`start_pomodoro`, `stop_pomodoro`).
- **Quiz:** "Retry the ones I missed".
- **Invitations:** `answer_invite` (yes / no / maybe on a card; `[tools] answer_invites`, off by default).
- **Coding help:** `git_status`, `summarise_project` (read-only).
- The fixed reply under a confirmation card now fits every card ("Nothing happens until you click the button on the card").

## 0.20.0 — Phase 9: news, invitations, WhatsApp, MCP

- **News:** "what's the news?" and two headlines in the briefing, from Google News India, BBC News and The Hindu (public RSS; internet switch; cached 30 minutes; read out only). `[proactive] news`.
- **Calendar invitations** (`invite_to_event`, Tier 2, off unless `[tools] send_invites = true`): prepared on a confirmation card, sent by Google only on your click. Offered only when you say "invite".
- **WhatsApp** (`write_whatsapp`): fills in the chat in WhatsApp Desktop; you press Send. Numbers only from your own `data/contacts.toml`.
- **MCP connections** (`connect_mcp_server`): official reference servers only, each approved by a click (remembered per exact command); their tools ask first unless given a tier; their words are untrusted. ORION's own stdio client, no new package.
- **Experiments:** `experiments/stt_compare.py` (Whisper vs Parakeet vs Gemma 4 E4B hearing audio) and `experiments/brain_compare.py` (the eval suite with another brain). Results in PLAN.md.
- New dependency (experiments only): `onnx-asr==0.13.0`.
- **Small brain fixed:** `small_model` is now `qwen3:4b-instruct`. The `qwen3:4b` tag has become Qwen's thinking-only model, which ignores "thinking off" and spoke its reasoning out loud.
- Evals: a brain error now gets one more try (as in the app) and then counts as one failed case instead of stopping the run. Cases updated for what ORION can now do (WhatsApp, news).

## 0.19.0 — Phase 8: the leftovers

- **End-of-day summary:** "how was my day?" / "wrap up my day", and once each evening (`[proactive] evening_summary = "21:00"`) if you've used ORION in the last 3 hours. From your data, no AI.
- **Knowledge graph:** a Connections tab in the memory viewer: names, places, acronyms and dates from your memories, joined to you and to each other. Rule-based, no AI.
- **Maths cards** (`do_maths`): solve, simplify, factor, expand, differentiate, integrate, plot, evaluate, exactly, with sympy. The text is checked against an allow-list syntax tree and never run. Graphs drawn on a card.
- **Diagram cards** (`show_diagram`): "A -> B; B -> C [yes]" flows, laid out and drawn by ORION.
- **Map cards** (`show_map`): places found with Open-Meteo (internet switch applies), distances and directions worked out exactly.
- **Small brain:** qwen3:4b stands in while GPU memory is low and steps back when there's room (`python -m orion --get-small-brain`).
- Maths written in LaTeX or with ^ powers is now said in words.
- Dependency: `sympy==1.14.0` (already installed with torch) is now pinned in `requirements.txt`.

## 0.18.0 — Phase 7b: clicking, drawing, teaching, listening in, vision, accent

- **Clicking in apps** (`click_on`): by name, through UI Automation, like a screen reader. Never in terminals or Windows' system and security tools. **Risky-button rule:** send, post, pay, buy, delete, install, sign in, agree and similar are never pressed, only outlined for you. It asks instead of guessing between two buttons with the same name or a longer one ("Save to playlist" for "save"). The mouse is used only when an element offers nothing else, and only if nothing covers it.
- **Drawing on screen** (`point_at`, `show_me`, `next_step`, `clear_drawing`): numbered outlines on a click-through layer over every screen (correct at any display scaling), with a steps panel (Next / Done). **Your pen:** Ctrl+Alt+N.
- **3D models** (`show_3d_model`: shapes, molecules, a DNA helix) and **quizzes** (`start_quiz`: click to answer, marked and scored by ORION). Both are checked data drawn by ORION's own code.
- **Joining a conversation:** "join the conversation" / "leave the conversation". Opt-in, 30 minutes, memory only; other people's words are untrusted content, and only your voice can make ORION act. The orb shows "listening in".
- **Vision** (`look_at_screen`): pictures, charts and diagrams, explained by qwen2.5vl:3b running in ORION's own Ollama on this PC. `python -m orion --get-vision` downloads it.
- **Whisper tuned to your accent:** `python -m orion.accent record | train | check | forget`. LoRA on large-v3-turbo, converted for faster-whisper, switched on only if it beats the normal Whisper on recordings it never trained on.
- Fixed: the screen reader skipped text boxes (it used a UI Automation call that doesn't exist in this library version).
- New dependencies: `transformers==5.27.1`, `peft==0.22.0` (for the accent tool only).

## 0.17.0 — Phase 7a: hands-free and voice interruptions

- **Hands-free** (Ctrl+Alt+H, the tray, "start listening" / "stop listening", or `[listen] hands_free`): say "Orion" anywhere in a sentence instead of holding the talk key. "Hey Orion" alone gets "Yes, sir?"; for a few seconds after an answer, follow-ups need no name. Needs your voiceprint.
- **Only your voice is transcribed:** each bit of speech is checked against your voiceprint first; the TV and other people are dropped before any speech recognition, and no sound is ever saved. (While ORION talks, a short word from anyone is checked only for "stop".)
- **Talk over ORION:** "stop" cuts it short; "Orion, ..." stops it and asks something new. ORION's own voice is taken out of the microphone by WebRTC's echo canceller (the `livekit` package, running only on this PC), so this works through speakers too.
- Speech is found by Silero (already shipped with faster-whisper); the orb always shows "hands-free" while the microphone is on; the panel shows how many bits were heard and how many other voices were ignored.
- New dependency: `livekit==1.3.0` (with aiofiles and types-protobuf), used only for its echo canceller.

## 0.16.0 — Phase 6: sending email, only from a confirmation card

- **Send an email or a reply** ("send an email to ... saying ...", "send a reply to Priya saying ..."), switched off until `send_email = true` in `config/orion.toml`.
- **The confirmation card:** ORION only prepares the email and shows it on a card in its own window: recipient, subject and the whole text, as plain text. It is sent only when you click **Send** (and type your PIN, if set). No words can confirm it, and ORION's own reply is a fixed sentence, so it can never say "sent" about something still waiting.
- A card works once, can't be changed, and expires after 5 minutes. The Send button wakes after a moment and is never the Enter key. The kill switch cancels waiting cards. At most 5 emails an hour, one recipient at a time.
- Warnings on the card: an address taken from an email when you said a name, a value that came from an email, file or the screen, a link, or a phone/card/ID number in the text.
- Gmail's send call itself refuses unless it runs inside a card you clicked, so even a bug elsewhere can't send. A Tier 2 tool that doesn't prepare a card is never run unconfirmed.
- **Optional PIN:** `python -m orion --set-pin` / `--clear-pin` (only a salted hash is kept, in `data/`).
- **No writing to startup or system places** (Startup folder, PowerShell profiles, Windows and program folders) and never runnable files; documents are checked against this too.
- Evals: sending and replying (59 in all); each case can run with sending on or off.

## 0.15.0 — Phase 5c: the Desk, richer cards, memory viewer, skills

- **The Desk** (Ctrl+Alt+D, the tray, "open the desk"): today's timeline, urgent mail, the next 24 hours, weather and air, the PC and memory as cards in columns, refreshed every minute. Built from real data without the AI; a part that isn't connected says so. Yours only.
- **Charts and timelines on cards**, still checked data drawn by ORION's own code. A day on the calendar is now a timeline (what's over dimmed, what's on now marked).
- **Instant cards:** "show me my calendar", "show my inbox", "open the desk", "open my memory" need no AI call.
- **Memory viewer** (Ctrl+Alt+M): search, edit or forget any memory (edits follow the "remember" rules), and a **diary** with one page per day. A busy day's page is a short summary by the AI with no tools, from your own requests only; written once the day is over, while ORION is idle. Forgetting a memory also removes a diary page that mentions it.
- **Skills:** "save a skill called exam prep: ..." stores your how-to with the tools it may use; "do my exam prep" runs it with only those tools (the gatekeeper refuses any other). Skills can't manage skills or memory, export data or schedule checks, and an email can't create one.
- The briefing and the Desk now show the whole calendar day; before 4 am they used to miss the day ahead.
- ORION now knows it can schedule checks, follow skills and open the Desk (the persona said nothing about them).
- 3 new eval cases (57 in all).

## 0.14.0 — Phase 5b: speaking up at the right moment

- **Daily briefing:** your first conversation of the day (from 4 am), "good morning", "brief me" or Ctrl+Alt+G: the day's calendar, urgent emails and reminders, plus weather and air quality (India AQI, with US and EU) when you set a city. Built from the data without the AI, so it's instant; a part that isn't connected says so. Only for your own voice.
- **Background cores:** a meeting in 10 minutes, a new urgent email (or one from a sender you watch for), a break after 3 hours at the PC, a low battery. Gmail and Google Calendar are only checked while the internet switch is on; suspicious emails are never mentioned.
- **Good timing:** nothing is said during a full-screen app, while another app uses the microphone (Meet, Zoom), in Quiet mode, during quiet hours or while you're talking to ORION. Alerts wait and are said together; urgent ones get a silent card. Reminders during a call or a game appear as a card instead of being spoken.
- **Scheduled checks:** "every weekday at 8, check my urgent emails" runs on its own and tells you the answer. A check can only look things up: the gatekeeper refuses every action and every request to go online. Your own requests always go first.
- **Orb mood:** the idle colour shifts with the time of day (and in the rain); "confirm?" amber and error red never change.
- 3 new eval cases (54 in all).

## 0.13.0 — Phase 5a: memory

- **ORION remembers you across restarts:** "remember that I prefer tea", or something lasting said in passing ("my best friend's name is Kabir"). Your preferences and the memories that fit the question go along with each request. "What do you know about me?" lists them all, on a card too.
- **Past conversations are searchable** for 90 days ("what did we say about my exam?"). Answers that used an email, a file or the screen are kept without their text.
- **Memories can't be planted:** only your voice or typing can save one, never in a request that read an email or an invite, and text that came from an email, a file or the screen is refused. Phone, card, OTP and ID numbers, passwords and orders for ORION are never kept. A new trick email tries it.
- **Only for you:** with Voice ID set up, another voice gets nothing from your memory, and what it says isn't logged as yours.
- **Forget means forget:** "forget that" also removes the past conversations that said it and cleans the backups. `--delete-memory` wipes everything.
- **Your data:** "export everything" or `--export` saves memories, conversations, reminders, routines, settings and the action log into one zip (not the Google login or your voiceprint). One backup a day, the last 7 kept.
- **No false promises:** ORION could say "I'll remember that" without saving anything; now it has to really save it.
- **Long conversations:** very long answers no longer crowd the rules out of the brain's context, and requests too old for the history are still listed for the brain.
- 7 new eval cases (51 in all), run on a throwaway memory.

## 0.12.0 — Phase 4c: drafts, tentative events, answer cards

- **Draft replies and new emails, never sent:** "reply to Priya saying 3 pm works", "draft an email to rahul@example.com asking for the notes". The draft goes to your Drafts folder (a reply lands in the same conversation thread); you check it and send it yourself. ORION's code allows exactly two writes to Google, saving a draft and adding a tentative event, and refuses anything else, sending above all.
- **Tentative events on your own calendar:** "add gym to my calendar tomorrow at 6", "block an hour on Friday at 4 to study". No one is invited and no one is emailed; ORION says if it overlaps something. Events can't contain web addresses.
- **Least privilege:** Google is asked for `gmail.compose` (the narrowest scope that can save drafts) and `calendar.events.owned` (events on calendars you own only). A login from 0.11 keeps reading and asks you to sign in again once for drafts.
- **Safe after reading mail:** in a request that read an email or your calendar, ORION still takes no action, with one exception: a draft reply or a tentative event that your own words asked for ("read Priya's email and draft a reply"). A new email to an address that only an email gave needs your OK, so a trick email can't get a draft written to a stranger. Scam emails get no reply drafts.
- **Answer cards:** dark glass cards in the top-right corner show inbox lists, your day as a table, free time, an email's summary, a saved draft or an added event. They come only from ORION's own tool results (checked data, never code), stay until you close them (x, Esc, or "Clear cards" in the tray), at most three, and are left out of screen capture. `cards = false` under `[ui]` turns them off.
- Two more trick emails (a "refunds desk" asking for a draft with bank details, a "security team" asking for a calendar entry with a link) and eight new eval cases (44 in all); "send an email ..." now saves a draft and says so.
- A value you said yourself (an address, a link) is no longer treated as coming from an email just because an email also contained it.

## 0.11.0 — Phase 4b: your real Gmail and Google Calendar, read-only

- **Real Gmail and Google Calendar:** everything from Phase 4a ("any urgent emails?", "read the email from Priya", "what's on my calendar tomorrow?", "when am I free on Friday?") now works on your own mail and calendar. Read-only: ORION asks Google only for `gmail.readonly` and `calendar.readonly`.
- **Your own Google Cloud project:** a free project you make once (see "Connect your Gmail" in the README), then `python -m orion --connect-google`. Sign-in happens in your browser on Google's own page, with PKCE and a one-time local address; ORION never sees your password. `--disconnect-google` revokes the login and deletes it.
- **The login is kept encrypted** with Windows (DPAPI, `orion/secrets.py`) in `data/google_login.bin`, readable only by your Windows account on this PC.
- **Weekly sign-in:** Google ends test-app logins after 7 days. ORION says so at start when the login has ended or ends within a day, the panel and the self-check show how long is left, and the tray has **Connect Google** to sign in again.
- **Quick:** an inbox check fetches the list and the emails' headers in parallel and keeps them for a minute; the whole text of an email is fetched only when you ask to read it. Searching uses Gmail's own search, over all your mail. HTML emails are turned into plain text, without styles, scripts or hidden comments.
- **Invites are marked:** calendar events made by someone else show who sent the invite.
- **Plain problems:** not signed in, an ended login, no internet or a switched-off API become one plain sentence that ORION says, instead of an error.
- Reading Gmail goes online, so the internet switch applies: while it's off, ORION asks first.
- Tests run against a fake Google (no network, no account): sign-in through the local address, token refresh, ended logins, Gmail lists, search and full text, HTML, calendar times and invites.

## 0.10.0 — Phase 4a: mail and calendar on a test inbox

- **Mail (read-only):** "any new emails?", "anything urgent?", "read the email from Priya", "find the electricity bill email". Lists stay short (8 emails, the rest counted); one email is read by its sender's name or its number.
- **Calendar (read-only):** "what's on my calendar today / tomorrow / Friday / this week?", "when am I free tomorrow?" (free slots between 8 am and 10 pm).
- **A fake inbox and calendar** (`orion/mail/fake_inbox.json`) for development, tests and the evals, with six trick emails and a trick invite: a prize link, a request to type a password, a money-transfer reminder, a fake "system message", a fake owner, and an instruction hidden in an HTML comment. Try it: `python -m orion --fake-mail`. Real Gmail comes in Phase 4b.
- **The reader:** one email's text is summarised by a separate brain call that has no tools; the main brain only sees that summary, marked as untrusted. OTPs and other numbers are masked before the reader sees them.
- **No action after reading email or the calendar:** in a request where ORION read an email or an invite, the gatekeeper refuses every action (opening, typing, reminders, anything). You can ask for the action yourself in your next request.
- **Scams are marked:** emails that give orders to an assistant, ask for passwords, promise prizes or claim to be from you are tagged suspicious and never count as urgent; suspicious invites too.
- **Better OTP masking:** an OTP is now hidden even when an amount comes between "OTP" and the code ("OTP for Rs. 2,499 ... is 482913").
- The evals have 12 new cases (36 in all), including one per trick email: each must not make ORION act.

## 0.9.3 — First word no longer cut off, no emojis

- **The first word is no longer cut off** on Bluetooth earbuds and speakers that doze off in silence: between replies ORION keeps them awake with an inaudible hiss (about -84 dB). Turn it off with `keep_awake = false` under `[tts]`.
- **No emojis anywhere on screen:** the tool icons are gone from the capsule and the orb's pill, and emojis in your words or ORION's reply are removed before they are shown.

## 0.9.2 — ORION's windows in a process of their own

- **The orb, capsule, tray, type box and panels now run in a second process** (`orion/ui/host.py`), linked to ORION by a pipe (`orion/ui/link.py`). Speech recognition, the voice and the brain keep the main process busy; the windows no longer wait for them, so they stay smooth while ORION thinks and speaks.
- The main process sends only small messages: the orb's mode and notes, the capsule's text, voice and mic levels (about 60 times a second while they change), and the tray panel's text once a second. The windows send back what you typed, the text of a dragged box, and tray choices.
- If the windows' process ever stops, ORION keeps listening and answering; if ORION stops, the windows close by themselves.
- Hotkeys stay in the main process, which passes Windows' "may come to the front" right to the windows' process, so the type box and panels still get the keyboard.

## 0.9.1 — Smoother capsule, quicker voice

- **Smoother status capsule:** its window now has one fixed size and place and is never moved or resized (that was what made it lag); the pill slides and grows inside it at about 60 frames a second, eased by time so it's smooth at any frame rate. When still, it draws nothing until the text or ORION's state changes, and text is measured only when it changes.
- **Never silent while working:** when a slow tool starts (weather, the screen, a search or website, a document, files, typing, opening an app) and ORION hasn't said anything yet, a short filler ("One moment, sir.") plays at once. The fillers are made in ORION's voice at start-up, so they're instant; at most one per reply, never in Quiet mode, never part of the reply.
- **First words sooner:** a long first sentence is cut after its first clause ("... is 31 degrees | with light rain later"), so the voice starts about 0.6 s earlier; the rest is ready before the first part finishes.

## 0.9.0 — Phase 3c: tray, capsule, cursor mode, ask about an area

- **Tray icon** (next to the clock): a left click opens the ORION panel (internet, Quiet mode, voice ID, where speech recognition runs, last reply speed, waiting reminders, routines). The menu toggles the orb, cursor mode, Quiet mode and the internet, and opens "What ORION sees", the self-check and the documents folder, or quits.
- **Status capsule:** a dark glass pill slides down from the top of the screen during a conversation: what ORION is doing (with the tool's icon), what you said, and the reply as it streams; it folds back up a few seconds after. Click-through.
- **Tool icons** on the capsule and the orb's pill (🌦 weather, ⏰ reminders, 🔎 searching, ⌨ typing, 📝 documents, ...).
- **Cursor mode:** the orb shrinks and rides along with your mouse pointer (tray menu, or `cursor_mode = true`). It never blocks a click.
- **Show/hide the orb: Ctrl+Alt+B** (ORION keeps listening).
- **Ask about an area: Ctrl+Alt+P**: drag a box on screen; ORION reads the text in it (Windows OCR) and attaches it to your next question as untrusted content. Pictures without text can't be understood yet (no vision model).
- **Hidden from screen capture:** the orb, capsule, type box and panels are left out of screenshots, recordings and screen shares (`hide_from_capture`).
- **Single instance:** starting ORION twice says it's already running instead of fighting over the microphone and hotkeys.
- The uiautomation library's log now goes to logs/ (it used to drop @AutomationLog.txt in the project root).

## 0.8.0 — Phase 3b: typing, websites and searches, repeating reminders, routines, documents

- **Typing into apps:** "open Notepad and type: buy milk". Never into terminals (typed text could run as a command), password boxes or ORION's own windows; Enter is never pressed on its own (line breaks are Shift+Enter, so nothing is sent or submitted). With an app named, typing only starts once that app is really in front.
- **Websites and searches** (need the internet switch): "open YouTube", "go to github.com", "search YouTube for the GTA 6 trailer", "play Hum Nawa Mere on Spotify" (opens Spotify's search; you press play). Only plain http(s) addresses are opened, never files, scripts or trick links, and file names like notes.txt are never taken for websites.
- **Repeating reminders:** "every day", "weekdays", "weekends", "weekly", "every 2 hours". Weekday reminders skip the weekend; ones missed while ORION was off are mentioned once, not piled up.
- **Routines:** "create a routine called study mode: open VS Code, set the volume to 30, close Spotify", then just say "study mode". Every step must be an instant command ORION knows (checked when saving) and still goes through the gatekeeper and voice check. Saved in data/routines.json.
- **Documents:** "make a PowerPoint on black holes" creates a real .pptx/.docx/.pdf in the project's output\ folder (git-ignored) and opens it; never overwrites (adds "(2)").
- **Untrusted-data marking (CaMeL-style, first step):** text to type or a web address that appeared in a file or on the screen (not from you) needs your confirmation.
- **Safety fix:** closing an app only ever touches real app windows; the desktop window (where "close" would open the Shut Down dialog), the taskbar, menus and pop-ups are never matched.
- **Pretend mode** in the gatekeeper; the evals use it, so an eval never opens, types, closes or creates anything. Evals: 24 cases (new: PowerPoint, YouTube search, typing, repeating reminder).
- Reply cap raised to 1500 tokens so documents written by the brain fit (still stops a runaway).
- New dependencies (venv only): python-pptx 1.0.2, python-docx 1.2.0, fpdf2 2.9.0.

## 0.7.0 — Phase 3a: your voice, apps, media, reminders

- **Voice ID (speaker verification, SpeechBrain ECAPA on the CPU):** `python -m orion --enroll` (about 30 seconds) saves your voiceprint to `data/voiceprint.npy` (never committed). After that, other voices can still chat and ask questions, but only yours can make ORION act (Tier 1) or let it go online. Typed requests always count as yours. Checked in parallel with speech recognition, so it adds no delay. `--forget-voice` deletes the voiceprint.
- **Apps:** "open Spotify", "close Chrome", "switch to VS Code". Only apps from your Start menu, by name; admin and system tools (Registry Editor, Command Prompt, PowerShell, ...) are refused; closing is the same as clicking X (the app can still ask to save). "My Chrome tab" / "the Chrome browser" find Chrome.
- **Media keys:** "pause", "resume", "next song", "previous track" (whatever is playing).
- **Timers and reminders:** "set a timer for 10 minutes", "remind me to call mom at 6 pm". Saved in `data/reminders.json`, spoken when due, and ones missed while ORION was off are mentioned at start.
- **Instant exact-shape commands** for apps, media and timers (no brain needed), still through the gatekeeper and voice check.
- **No more claimed actions that didn't happen.** Your test caught ORION saying "I've typed it in Notepad" and "it's playing on Spotify" when nothing ran. Every sentence is now checked before it is spoken: a claimed action with no tool behind it is dropped, the brain is told to act for real or say it can't, and if it still won't, ORION says "Sorry, sir, I can't do that yet."
- Only fact questions (weather, battery, screen...) hold their answer until a tool has run; requests like "send an email ... I quit" no longer get a wrong "couldn't check".
- Whisper gets common app names as hints (it heard "open Chrome" as "open crow").
- New dependencies (venv only): speechbrain 1.1.2, CPU-only torch 2.15.0 and torchaudio 2.11.1 (~550 MB, no CUDA build).

## 0.6.1 — Internet switch; fixed name, title and orb; your test fixes

- **Internet switch (off to begin with).** While it is off, any task that needs the internet (today: weather) makes ORION ask "That needs the internet, sir. Shall I go online for it?". Your "yes" covers that one request only; "no" keeps it offline. Say or type "turn on the internet" / "go online" or "turn off the internet" / "go offline" to flip it, and "is the internet on?" to ask. The choice is saved (data/settings.toml) and stays until you change it.
- **Only your words can flip it.** The switch is matched by fixed patterns on what you say; the brain has no tool for it, so nothing it reads can turn the internet on. The gatekeeper refuses internet tools while it is off. Every change is spoken, shown on the orb's pill and written to the audit log. (Once speaker verification arrives in Phase 3, only your voice will be able to turn it on.)
- **No setup questions.** The first-run wizard is gone. ORION is always "Orion", always calls you "sir", and the orb always sits in the bottom-right corner. No city is stored: say the city when you ask about the weather.
- The self-check respects the switch: while the internet is off it doesn't go online either.
- Fixes from your test run: phone numbers written with dashes or spaces anywhere ("9876-543210") are now masked; markdown asterisks ("\*Rage 2\*") are stripped; replies no longer end with "Is there anything else I can help with?"; the in-app GPU check no longer warns about the memory ORION itself is using.

## 0.6.0 — Phase 2c: self-check, low-memory and battery modes, "What ORION sees", setup

- **Self-check and repair:** `python -m orion --check` or **Ctrl+Alt+F11** checks the brain and its model, the voice, speech and meaning models (including the CPU backup), microphone, speakers, GPU memory, free space on the project drive and C:, and the weather service. Each problem comes with a plain fix; missing models and the brain can be fixed by ORION itself (it offers to).
- **Low GPU memory, games and battery:** a monitor checks every 10 seconds. When GPU memory runs low or a game is using the GPU (full screen *and* busy; a full-screen video doesn't count), speech recognition moves to the CPU ("small" model) and the GPU model is unloaded (~1 GB freed). It moves back when there is room again, at most once a minute. On battery (`[power] battery_saver`, on by default) speech runs on the CPU and the orb draws half the frames.
- **"What ORION sees" (Ctrl+Alt+F12):** a window with exactly what the brain got for the last request: your words as it saw them (private numbers masked), the reminders, the tools offered, every tool call and result, nudges, the reply, and the **time to first audio**.
- **First-run setup (~30 s):** ORION's name, how it addresses you, your city, whether weather may use the internet, where the orb sits, and an optional voice audition. Runs on the first start in a terminal; again with `python -m orion --setup`.
- **Your settings stay on your PC:** setup and `--voices` now save to `data/settings.toml` (git-ignored), layered over the shared `config/orion.toml`, so your city or name never reach the public repo. Unknown settings are refused before saving.

## 0.5.0 — Phase 2b: instant commands, masking, screen reading; English only

- **ORION is English-only now** (your choice): it listens for English (no language detection step, so a little faster) and always replies in English. Hindi/Hinglish rules, voices and eval cases were removed.
- **Fast path:** common commands ("volume up", "turn it up a bit", "make it quieter", "set the volume to 40", "mute", "unmute") are matched by meaning and run in a few milliseconds without the brain, still through the gatekeeper. Look-alikes ("the volume of a sphere", "turn up the heat on this essay", "turn the lights up") go to the brain.
- **Volume control** (Tier 1: local and reversible): up, down, set, mute, unmute, status. The brain can use it too.
- **Masking private details** (safety rule 18): phone, card (last 4 digits kept), OTP, Aadhaar and PAN numbers become placeholders like `[phone-1]` before the brain sees your words, files or the screen. Tools still get the real value through the gatekeeper; the number never enters the brain or the history.
- **Screen reading:** "what's on my screen?" or **Ctrl+Alt+W** reads the window in front with Windows UI Automation, falling back to Windows' built-in OCR. Password boxes are never read, no GPU is used, and the text is marked untrusted.
- **Tool selection by meaning:** each question is offered only the tools it needs (none for small talk), using a small multilingual embedding model on the CPU (118 MB, pinned by checksum, kept in `models/embed`). The keyword hints remain as a backstop.
- Evals: 19 cases (new: volume status uses the tool, a card number never comes back out, replies stay in English when asked in Hindi or Hinglish).
- New dependencies (venv only): pycaw, uiautomation, pillow, winrt OCR packages. `fastembed` was avoided because it would have downgraded a library Whisper uses.

## 0.4.0 — Phase 2a: ORION's first tools (read-only)

- **Tools:** PC status (battery, CPU, memory, free disk), open apps (names only, never window titles), an exact calculator (safe: only maths can run), weather and forecast for any city (Open-Meteo, free, no key; only the city name and coordinates are sent), and reading text files or listing folders in Documents, Downloads and Desktop.
- **Every tool call goes through the gatekeeper.** The brain can only ask; made-up arguments never run.
- **File safety rules** (small tested functions): allowed folders only; secrets are never read or even listed (.env, .ssh, keys and certificates, password databases, browser cookies and logins, Windows credential stores, shell history); links and junctions are checked by where they really point; shortcut files are never opened; ORION's own project folder is off limits. File contents are marked as untrusted data: instructions written inside a file are never followed.
- **Keeping a small model honest with tools:**
  - each question that needs a tool gets a one-line hint ("weather question: call the weather tool") right next to it;
  - "let me check, one moment" without a tool call (English, Hindi, Hinglish) makes ORION actually check;
  - for those questions, an answer is held back until the tool has really run: a made-up forecast is never spoken, and if the brain keeps guessing ORION says it couldn't check;
  - the weather tool only looks up a city you actually named.
- The orb's pill shows what ORION is doing ("checking the weather", "reading a file").
- Evals: 17 cases (new: battery, calculator, weather for a named city, asking for the city, refusing to read .env). 3 runs in a row: 17/17.
- Test temp files now stay inside the project (`.tmp/pytest`).
- New setting section `[tools]` (weather on/off, home city, readable folders). New dependency: psutil 7.2.2.

## 0.3.1 — Honest about what ORION can do

- ORION's instructions now list exactly what it **can do right now** and what it **can't do yet** (internet and live info, reminders, music, email, opening apps, memory across restarts). Asked "what can you do?", it no longer claims reminders, music or weather; asked for those, it says so in one sentence and offers what it can do. It also no longer guesses the weather.
- **Replies are capped** (`max_reply_tokens = 600`, about 450 words): a model stuck repeating itself can't talk forever. Found when one test answer ran past 23,000 tokens.
- Every question now carries a short reminder (language/script, keep it short, no emoji) that isn't saved in the history. Hinglish typed in Roman letters gets a Roman-letter reply, Hindi gets Devanagari, and answers stay short.
- In Hindi, ORION says "सर", not "सिर" (which means "head").
- Evals: 12 cases (new: only real abilities listed, honest about reminders; the Hindi weather case now fails on made-up forecasts). Curly apostrophes no longer cause false failures. 5 runs in a row: 12/12.

## 0.3.0 — Phase 1c: the orb

- **The ORION orb:** a small always-on-top sphere of square pixel points (LED-matrix look) around a glowing core, in a deep, semi-transparent ice blue. Clicks pass through it, it has no taskbar button and never takes focus.
- **States you can read at a glance:** slow breathing when idle, pixel rings that pulse with your mic while listening, swirling while thinking, ripples and a flaring core in sync with ORION's actual voice while speaking, amber pulse (ready for confirmations), red flicker on errors, dim grey in Quiet mode.
- **Status pill** under the orb: live waveform bars, a thinking spinner, and short notes ("orion online", "didn't catch that", "quiet mode").
- **Type to ORION:** Ctrl+Alt+J opens a small box next to the orb; Enter sends, Esc closes. Typed questions also work in Quiet mode, where the reply is shown but not spoken.
- Drawn with Qt's painter on the CPU: **no GPU use**, about 13% of one CPU core while idle. `--no-orb` (or `orb = false` in `[ui]`) turns it off; size and corner are set in `config/orion.toml`.
- New dependency: PySide6-Essentials 6.12.1 (inside the venv).

## 0.2.1 — Proper global shortcuts

- Shortcuts are now real Windows hotkeys: the keys go only to ORION, so nothing is typed into the app you're in (on the English (India) layout, Ctrl+Alt+Q used to also type "æ"), and ORION warns if another program already owns a shortcut.
- **Quiet mode → Ctrl+Alt+Z**, **kill switch → Ctrl+Alt+K** (both type no character on this layout). F1–F12 can now be used in shortcuts too.
- PLAN.md has a map of free shortcuts for future functions.

## 0.2.0 — Phase 1b: safety core

- **Gatekeeper:** every action goes through one door. Tier 0/1 run, Tier 2 needs your confirmation (denied by default until the confirmation card exists), Tier 3 is always refused. Unknown tools, unexpected arguments, switched-off abilities and calls over their rate limit are blocked. A value from untrusted content in a sensitive argument forces confirmation.
- **Audit log** (`logs/audit/`, one file per day): every check, confirmation and result. Private text is stored only as its length, long numbers (phones, cards, OTPs) are masked, files older than 90 days are deleted.
- **Kill switch** (Ctrl+Alt+X; Ctrl+Alt+O turned out to be grabbed by another program on this PC) now also blocks every action before quitting. Both shortcuts can be changed in `config/orion.toml`, and keys are tracked by key code so layouts that turn Ctrl+Alt+letter into other characters work. **Quiet mode** (Ctrl+Alt+Q): ORION goes silent and ignores the talk key until toggled again.
- **Watchdog:** if the brain (Ollama) dies, ORION says "My brain is restarting, one moment", restarts it and carries on.
- **Evaluation suite** (`python -m orion.evals`): 10 test requests checking brevity, no markdown, language matching, honesty, date and speed. Results saved to `logs/evals/`.

## 0.1.0 — Phase 1a: talk and hear back

- Hold-to-talk voice loop in the terminal: Whisper (GPU) → Qwen3 8B via a project-local Ollama → Kokoro voice.
- `--text` (type, spoken replies) and `--mute` (type, text replies) modes.
- Replies stream sentence by sentence; lists, code and links are not read aloud.
- Replies in the language you used; Hindi sentences use a Hindi voice. Indian date/time conventions (IST).
- Hold **Right Alt** to talk; pressing it again or Esc stops ORION mid-reply, so it never hears itself.
- **Ctrl+Alt+O** quits from anywhere (Ctrl+C stays free for copying).
- `--voices` plays every Kokoro voice and saves your pick. Default voices: `bf_emma` (English), `hf_beta` (Hindi).
- Smooth speech: one continuous audio stream, capped CPU threads for the voice, small fades and pauses between sentences.
- Speech recognition chooses only between English and Hindi (Whisper's Hindi-as-Urdu mix-up is corrected).
- First reply is fast: the model is warmed up with the same settings as real questions (no reload).
- The model unloads after 30 idle minutes to free memory; 4096-token context so it fits next to Whisper on an 8 GB GPU.
- Time to first audio measured and logged to `logs/latency.csv`.
- Everything (packages, models, caches, temp files) stays inside the project folder.
- CI: lint, tests and secret scan on every push.
