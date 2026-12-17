# ORION — Personal Voice Assistant: Plan

> Wake word: **"Hey Orion"**

> Core principle: **safety lives in the code, not in the AI's instructions.**
> The LLM can be tricked or make mistakes; the code that runs each tool enforces the rules.

## Architecture

```
Mic → Wake word → VAD + Smart Turn → Speech-to-text → Fast path? ──yes──→ run simple command instantly
                                                          │ no
                                                          ▼
                                                    LLM "brain" ⇄ Gatekeeper → Tools
                                                          │            ↕
                                                          │      Memory (layered)
                                                          ▼
                                                    Text-to-speech → Speaker
Background "cores" (calendar, inbox, system health) → Autonomy core → speaks only when worth it
```

Budget: **₹0**. Everything runs locally and free.

| Layer | Choice |
|---|---|
| Input | **Hold-to-talk** (hold a hotkey, speak, release) + **tap-to-type** box; "Hey Orion" wake word later (openWakeWord, custom-trained) |
| Audio libraries | **RealtimeSTT** (mic + VAD + wake word + faster-whisper) and **RealtimeTTS** (streaming Kokoro), both Apache-2.0, instead of wiring each piece by hand |
| Voice detection | Silero VAD (CPU) with a short stop time + **Smart Turn v3** (8 MB ONNX, CPU, ~65 ms) to decide when you've really finished talking |
| Speech-to-text | faster-whisper `large-v3-turbo` int8 on GPU, English only; later **fine-tuned on your own voice** (Indian English) for fewer mistakes; test Parakeet (CPU, English-only) as an alternative |
| Fast path | **Meaning-based** matcher (small sentence-transformers embedding model) for common commands, so "volume up", "turn it up a bit" and "make it louder" all hit the same command; skips the LLM and runs in <100 ms |
| Brain | Local LLM via Ollama: Qwen3 8B (backups: Gemma 4 E4B, Ministral 3 8B). Optional free cloud (Groq/Gemini) for non-private questions only, off by default |
| Text-to-speech | Kokoro on CPU, voice `bf_emma` (English), chosen with `python -m orion --voices` |
| Screen reading | Windows UI Automation + built-in Windows OCR (no GPU); vision model only as an optional extra |
| Tools | Python functions with a declared tier; MCP servers where useful |
| Memory | Layered (see **Brain design**): SQLite + local embeddings, stored locally; consider mem0 (Apache-2.0, runs with Ollama) in Phase 5 |
| App control | Apps' own APIs first → UI Automation (consider Windows-Use, MIT) → screenshots/vision only as a last resort |
| UI | Tray icon + transparent always-on-top overlay (PySide6, drawn with QPainter on the CPU, so no GPU and no bundled browser; a web view can be added later for rich cards); see **Visuals** |

Language: **Python 3.11** in a project-local virtual environment (`.venv/`, created from the existing Python 3.11; see [CLAUDE.md](CLAUDE.md) for the project rules). Hardware: i7-14700HX, 32 GB RAM, RTX 4070 Laptop 8 GB.

### GPU memory budget (8 GB)
| Part | Where | VRAM |
|---|---|---|
| Qwen3 8B (brain) | GPU | ~5.5 GB |
| faster-whisper turbo (ears) | GPU | ~1.5 GB |
| Smart Turn, Silero VAD, fast-path embedder, speaker verification | CPU | 0 |
| Kokoro (voice) | CPU | 0 |
| Overlay (orb, cards) | GPU, capped frame rate | ~0.1 GB |
| Windows, browser, other apps | GPU | varies |

**Fallback rule:** a monitor watches free VRAM. When it runs low or a game / full-screen app is running, Whisper moves to the CPU (smaller model) and the brain can drop to a smaller model. **Laptop mode:** on battery, smaller models and slower animation.

### Language and locale
- **English only for now** (decided 2026-12-04): ORION listens for English and always replies in English (`bf_emma`) until the whole assistant is built. Hindi/Hinglish may come back after that (it worked in Phase 1a–2b; see git history for the code and the lessons: Devanagari city names, script reminders next to the question).
- Indian formats: IST, ₹, dates as 24-12-2026, lakh/crore.

### Brain interface
- The brain sits behind **one swappable interface** (local Ollama today; any better model later by changing one setting).
Target latency: ~1.3–2 s from end of speech to start of reply (stream every stage).

---

## 1. Features by risk tier

### 🟢 Tier 0 — Read-only (runs right away)
| Area | Features |
|---|---|
| Info | Time, weather, news, web search, conversions, calculations |
| Email | Read, summarize, search inbox, "anything urgent?", daily digest |
| Calendar | Today's schedule, free slots, upcoming deadlines |
| PC | Battery, CPU/RAM, disk space, running apps, read files in allowed folders |
| Screen | "What's on my screen?", explain an error, read a document aloud |
| Dev | Explain code, git status, summarize a repo or PR |
| Memory | Recall notes, people, preferences |

### 🟡 Tier 1 — Local and reversible (runs right away, logged, undoable)
| Area | Features |
|---|---|
| PC control | Open/close apps, switch windows, volume, brightness, lock screen |
| Media | Spotify / YouTube play, pause, skip |
| Productivity | Timers, alarms, reminders, to-dos, notes, Pomodoro |
| Email | **Draft** replies (saved to Drafts, never sent) |
| Calendar | Create **tentative** events on your own calendar only |
| Files | Organize Downloads, rename, move to Recycle Bin (never permanent delete) |
| Routines | e.g. "Study mode": close distractions, open VS Code, lo-fi, Do Not Disturb |
| Documents | Create `.pptx`, `.docx`, `.pdf` locally ("make a PPT on black holes"), saved as new files, never overwriting |
| Dictation | Hold a hotkey, speak, and the text is typed into whatever app you're in (transcribed locally) |

### 🟠 Tier 2 — Outward or irreversible (needs explicit confirmation)
| Area | Features |
|---|---|
| Communication | Send email / WhatsApp / Telegram / Discord, accept or decline invites |
| Files | Permanent delete, overwrite |
| System | Allow-listed shell commands, install apps, shutdown/restart |
| Web | Fill forms, post anything online |
| Smart home | Locks and anything with real-world effect (lights may be Tier 1) |

### 🔴 Tier 3 — Never (Orion refuses; you do it yourself)
- Payments, UPI, banking, purchases, trading, crypto
- Typing passwords, OTPs, 2FA codes
- Changing security settings (antivirus, firewall, account recovery)
- Forwarding rules, auto-reply rules, anything that keeps acting silently after setup

---

## 2. Safety mechanisms

1. **Each tool declares its tier.** Tools are registered with a tier label in code. A single gatekeeper checks it before every call. The LLM can only *request* an action, never skip the check.
2. **Confirmation flow for Tier 2.**
   - Orion reads back exactly what it will do (recipient, subject, content summary).
   - **Always** confirmed with a popup click or short PIN, **never voice alone**. Voice can come from a TV, a video, or another person.
   - Any change to the action requires confirming again.
3. **Prompt-injection defense.**
   - All outside content (emails, web pages, files) is tagged **untrusted**.
   - Untrusted content is processed by a separate "reader" LLM call **with no tools** that only summarizes. The main brain sees the summary, never raw instructions from strangers.
   - If untrusted content is in the current context, Tier 2 actions get an extra warning; recipients that came from content (not from you) are flagged.
   - Orion acts only on your instructions, never on instructions found inside content.
4. **Least privilege.**
   - Gmail scopes: read-only → compose (drafts) → send (only later, if ever).
   - File access limited to allow-listed folders (e.g. Documents, Downloads). Never system folders.
   - Shell commands from an allow-list only. No arbitrary commands.
5. **Limits and kill switch.**
   - Rate limits (e.g. max 5 emails sent per hour).
   - Global hotkey and "Orion, stop" cancel everything and mute the mic.
   - Visible indicator whenever the mic is listening.
6. **Audit log and undo.** Every action is logged locally: what, when, why, and which request caused it. Prefer undoable actions (Recycle Bin, drafts, tentative events).
7. **Privacy.**
   - Wake word and speech-to-text run locally; audio never leaves the PC. Only text goes to the LLM.
   - Memory stored locally; "What do you know about me?" and "Forget that" supported.
   - API keys in Windows Credential Manager or a `.env` that is never committed.
8. **Dry-run mode.** New tools start in "pretend" mode (Orion says what it *would* do) until trusted.
9. **Safety rules as small, tested functions.** Every check returns `SAFE`, `ASK` or `BLOCK` with a reason, and each rule has unit tests.
10. **Secret blocklist (never read, never sent).** `.ssh`, `.env` files, `.pem`/`.key`/`.pfx` keys, browser cookies and saved logins, Windows Credentials / DPAPI folders, shell and PowerShell history, Orion's own token store.
11. **Never write to auto-start or system places.** Startup folder, PowerShell profiles, `C:\Windows`, `Program Files`, `ProgramData`, Orion's own config.
12. **Follow shortcuts and links before checking.** Resolve symlinks/junctions to their real target and check both, so a link in Downloads can't point into a protected folder.
13. **Risky-button rule (for clicking in apps).** Any button labelled delete, remove, pay, buy, purchase, unsubscribe, cancel subscription, sign out, etc. needs your yes, even if you only asked Orion to *show* it.
14. **Private content stays out of the log.** The audit log records that text was typed or written and its length, not the text itself.
15. **Powerful abilities start off.** File writing, shell commands and clicking in apps are disabled until you switch each one on in settings.
16. **Keys encrypted by Windows.** Tokens and API keys stored with Windows Credential Manager / DPAPI, never in plain files.
17. **Mark data from untrusted sources (inspired by Google DeepMind's CaMeL).** ORION has the "lethal trifecta" (private data + content from strangers + the ability to send things out), so the reader alone isn't enough. Every value that came from untrusted content (e.g. an email address found inside an email, a link from a web page) carries an *untrusted* mark through the whole request. If a marked value lands in a sensitive field (recipient, file path, command, URL to open), confirmation is forced and ORION warns: *"this address came from an email, not from you."*
18. **Mask sensitive details before the AI sees them.** Phone numbers, card numbers, OTPs, Aadhaar/PAN-style IDs and addresses are masked before they reach the brain or saved memory.
19. **No skill marketplace (lesson from OpenClaw).** ORION only runs skills you created or reviewed together. Third-party skills are treated as untrusted code: scanners miss most malicious skills written as plain instructions.
20. **Skills declare their tools.** Each skill lists the tools it may use, and the gatekeeper enforces that list; a skill can never reach a tool it didn't declare.
21. **Protect memory from poisoning (lesson from OpenClaw).** Anything learned from untrusted content is stored with an *untrusted* mark, is never treated as an instruction, and is visible in the memory viewer so you can delete it. A malicious message must not stay active in memory.
22. **Only your voice can command actions (speaker verification).** A small free CPU model (SpeechBrain ECAPA) learns your voice from ~30 seconds of audio. Tier 1 actions run only when the voice is verified as yours; other voices can chat and ask questions but not act. Tier 2 always needs a click or PIN anyway.
23. **ORION never hears itself.** The mic is muted while ORION speaks (Phase 1); echo cancellation replaces this later so you can interrupt. Headphones avoid the problem entirely.
24. **Your data, your control.** Audit log rotated after 90 days; memory backed up locally; "export everything" and "delete everything" commands.
25. **Repo and supply-chain safety.** `.gitignore` for `data/` and tokens, **gitleaks** blocks secrets from being committed, pinned dependency versions (a committed lock file), models downloaded only from official sources with checksums verified.

---

## 3. Interaction and UX

- **Hold-to-talk:** hold the hotkey, speak, release to send. **Tap-to-type:** a small text box for quiet places.
- **Esc stops the current reply**; the global kill switch (`Ctrl+Alt+K` / "Orion, stop"); Quiet mode on `Ctrl+Alt+Z` (see **Keyboard shortcuts** below) stops everything.
- **Speak prose, show the rest.** Replies stream sentence by sentence to the voice; lists, code, links, tables and file paths are shown on screen, not read aloud.
- **Shows its work.** The orb shows what Orion is doing (📧 checking mail, 🌐 searching, 🎵 media).
- **Hidden from screen capture.** Orion's windows are excluded from screenshots and screen shares (Windows display affinity).
- **Screen reading without GPU.** Read other apps through UI Automation and Windows OCR; "what's on my screen?" works without a vision model.
- **Join a conversation (inspired by isair/jarvis).** ORION keeps a short, temporary rolling transcript of nearby speech so you can say *"Orion, what do you think?"* mid-discussion and it understands the context. It responds when its name appears **anywhere in a sentence**. Privacy: the transcript lives only in memory, deletes itself after a few minutes, is never saved, and turns off with a "pause listening" switch for meetings.
- **No setup questions** (decided 2026-12-04): ORION is always "Orion", always addresses you as "sir", the orb is always bottom-right, and no city is stored.
- **Internet switch:** off to begin with; ORION asks before any task that needs the internet (a "yes" covers that request only). Only your own words ("turn on the internet" / "go offline") flip it, never the brain; the choice is saved until you change it. After speaker verification (Phase 3), only your verified voice can turn it on.
- **Self-check and repair:** a health check for Ollama, downloaded models, microphone, GPU memory and expired Gmail login, each problem with a one-click fix.
- **Quiet mode:** pauses replies and all background work until you wake ORION again.
- **Starts with Windows:** launches at login through its own installer (with your approval), only one copy runs at a time, tray icon always available.
- **Gmail re-login:** while the Google app is in Testing mode the Gmail login expires every 7 days; ORION notices and shows "click to re-login" (about 10 seconds, once a week).
- **Text-only mode:** run ORION in a terminal without speaking, for testing and quiet places.
- **"What ORION sees" debug panel:** shows the exact input the brain got for each request (prompt, memories pulled in, tools offered) and a **time-to-first-audio meter**, the delay you actually feel.

### Keyboard shortcuts

Registered as real Windows hotkeys: the keys go only to ORION (nothing is typed into your app) and Windows refuses a shortcut another program owns, so ORION warns instead of clashing. All configurable in `config/orion.toml`.

Checked on this PC (English (India) layout, where Ctrl+Alt+letter acts like AltGr and types characters such as æ, ṣ, ₹):
- **Free and type nothing:** Ctrl+Alt + **B, C, F, J, K, P, V, W, Z**, digits **0–9 except 4**, **F1–F12** (same keys with Ctrl+Alt+Shift).
- **Avoid:** Ctrl+Alt+M (owned by another program), Ctrl+Alt+O (grabbed before any program sees it), letters that type characters, Ctrl+Shift+letter (heavily used by browsers and apps), Alt+Shift (switches keyboard layout).

| Shortcut | Function | Phase |
|---|---|---|
| Hold **Right Alt** | Talk | ✅ 1a |
| **Esc** | Stop the current reply | ✅ 1a |
| **Ctrl+Alt+Z** | Quiet mode on/off ("zzz") | ✅ 1b |
| **Ctrl+Alt+K** | Kill switch: stop everything and quit | ✅ 1b |
| Ctrl+Alt+J | Open the type-to-ORION box | 1c / 3 |
| Ctrl+Alt+W | "What's on my screen?" | 2 |
| Ctrl+Alt+F12 | "What ORION sees" debug panel | 2 |
| Ctrl+Alt+F11 | Self-check and repair | 2 |
| Ctrl+Alt+V | Dictation into any app | 3 |
| Ctrl+Alt+1…9 (not 4) | Routines (1 = study mode, 2 = focus, ...) | 3 |
| Ctrl+Alt+C | Clear cards and drawings | 4 |
| Ctrl+Alt+B | Morning briefing | 5 |

Note: on this layout Right Alt is sent as Ctrl+Alt, so pressing one of these letters *while holding the talk key* also triggers its shortcut.

---

## 4. Brain design

- **Fast path first.** Common commands are matched by simple patterns and run instantly without the LLM; everything else goes to the brain.
- **Load only what each request needs.** The system prompt stays short; only the tools relevant to the request are offered (time/weather tools for questions, mail tools for email).
- **Keep big outputs out of the conversation.** Large tool results (e.g. 50 emails) are stored separately; the brain gets a summary and can ask for details.
- **Compress old turns.** Older parts of the conversation are summarized so the small model stays focused; set Ollama's context length explicitly so nothing is silently dropped.
- **Layered memory:**
  | Layer | Holds |
  |---|---|
  | Short-term | The current conversation |
  | Facts and preferences | "Prefers dark mode", people, projects |
  | Daily summaries | What happened each day |
  | Recent conversations | Searchable; ORION can look up the original for exact details |
- **Memory viewer, diary and knowledge graph (inspired by isair/jarvis).** Browse everything ORION remembers as a daily diary plus a map of people, places and projects; edit or delete any entry.
- **Evaluation suite.** A fixed set of ~50 spoken/typed test requests with expected results (right tool, right arguments, blocked when it should be, time to first audio). Run after every change to catch ORION getting dumber or slower.
- **Cores and an autonomy core (inspired by GLaDOS).** Background workers (calendar watcher, inbox watcher, system health) post what they notice to a shared place; one autonomy core decides whether it's worth speaking up. **Your requests always come before background work**, which matters on a single GPU.
- **Keep models loaded.** STT, LLM and TTS load once at startup and stay in memory (Ollama `keep_alive`); cold starts are the biggest single delay.
- **Short spoken answers.** The brain is asked for one or two spoken sentences, with details shown on screen.
- **Persona spec.** A short written personality: calm, capable, dry wit, like a composed butler; a consistent way of addressing you; 1–2 spoken sentences by default; honest when unsure. Kept in one file so it stays consistent.
- **Watchdog.** If Ollama or the audio pipeline crashes, it is restarted automatically and ORION says "my brain is restarting" instead of going silent.
- **Fake inbox for development.** A set of test emails, including ones designed to trick ORION, used in development and the evaluation suite. Real Gmail is connected only after these pass.

---

## 5. Visuals (the Iron Man feel)

ORION's look is **our own design**, inspired by Roamies' visual ideas but with no code or art copied.

### The ORION orb
- A **sphere of square pixel points** (an LED-matrix look) around a glowing pixel core, with a mono-font **status pill** underneath (waveform bars while listening/speaking, a spinner while thinking, short notes like "orion online").
- Own palette: a deep, semi-transparent ice blue (distinct from Roamies' teal). *(A gold Orion constellation inside the orb was tried in 1c and dropped: it looks cleaner without.)*
- It **reacts to sound for real**: it ripples with the actual waveform of ORION's voice while speaking and with your mic level while listening.
- **States you can read at a glance:**
  | State | Look |
  |---|---|
  | Idle | Slow breathing glow |
  | Listening | Rings expand with your voice (doubles as the "mic is on" indicator) |
  | Thinking | Points swirl |
  | Speaking | Ripples in sync with the voice |
  | Waiting for confirmation | Amber pulse |
  | Blocked / error | Brief red flicker |
- **Three sizes:** normal, small, and a **cursor reticle** (a HUD crosshair that rides along with your mouse).
- **Ambient mood:** the orb's colours shift gently with the time of day and the weather (warmer glow at night, cooler blues on rainy days).

### Status capsule
- A dark glass capsule that drops down from the top of the screen during a conversation: a mini orb, what ORION is doing (📧 checking mail, 🌐 searching), your **live transcript**, and the reply as it streams. It folds back up when done.

### Drawing on your screen
- **"Show me how":** ORION circles the exact button on your real screen, says the step aloud, and **waits for your click** before showing the next one. Button positions come from Windows UI Automation (no vision model needed for most apps).
- **Highlight and underline** key text on whatever you're reading.
- **Your pen:** while holding the talk key, circle something with the cursor and ORION knows what you mean (it crops that area and reads it with OCR).

### Answer cards
- Glass cards placed in empty space beside your window, which stay until you close them: **text, tables, charts, timelines, flow diagrams, maps, worked maths, small 3D models, and click-to-answer quizzes.**
- **Task trail card:** for "do this, then that" requests, each part ticks off as it finishes; a skipped part says why.
- **Reminder and briefing cards** in the same style.
- **Confirmation card** for Tier 2 actions: shows exactly what will happen (recipient, subject, text) with Confirm / Cancel.

### The Desk (daily dashboard, inspired by ankitjha67/JARVIS)
- A second screen showing your day: to-dos, calendar, unread mail, reminders, weather and **air quality (India's AQI alongside US and EU scales)**, news.
- Saying "show me my calendar" opens that card **without calling the AI model**.
- **No made-up numbers:** a card whose data source isn't connected says so.

### Rules for the visuals
- **Cards are data, never code.** The LLM outputs a small, validated JSON description (card type + content); the overlay draws it. Model-written HTML or JavaScript is never run.
- The overlay is **click-through** (it never blocks your mouse), except on its own cards and buttons.
- **Hidden from screenshots and screen shares** (Windows display affinity).
- **Esc** clears drawings and stops the reply; **Clear all** removes every card.
- **Light on resources:** frame rate capped, animation paused when idle, a "reduce motion" setting, and almost no GPU so the LLM keeps its VRAM.

---

## 6. Proactive features (inform only, never act)

All of these run as background cores; the autonomy core decides when they're worth saying aloud.

**Good timing:** ORION stays quiet while a full-screen app is running (games, movies), while another app is using the mic (Meet, Zoom), and during your quiet hours. Alerts are queued and delivered afterwards; only truly urgent ones (a meeting starting now) get a silent on-screen card.


- Morning briefing on your **first conversation of the day** (the day turns over at 4 am, so late nights count as the day before), or when you say "good morning" / "brief me": weather, air quality, calendar, important emails, deadlines. Built from real data **without an AI call**, so it's instant
- "Meeting in 10 minutes", "You've been coding for 3 hours, take a break"
- Watch the inbox for specific senders (professor, recruiter)
- End-of-day summary and planning tomorrow
- **Scheduled jobs:** "every weekday at 8, sum up the tech news" runs in the background at that time
- **Skills:** "remember how to do this" saves a how-to Orion can reuse for your routines (your own skills only, each declaring the tools it may use)

---

## 7. Build order

Rule: **each phase must work end to end before the next one starts.** Every phase has a "done when" test.

- [x] **Phase 1a — Talk and hear back (terminal only).** Repo setup (git, `.gitignore`, gitleaks, pinned deps), hold-to-talk + text-only mode, voice loop on RealtimeSTT/RealtimeTTS with Smart Turn, mic muted while ORION speaks, models kept loaded, brain behind one swappable interface, persona prompt, reply in the language you spoke, time-to-first-audio measured.
  *Done when:* you hold the key, ask a question, and ORION answers aloud in about 2 s, without hearing itself.
- [x] **Phase 1b — Safety core.** Gatekeeper (`SAFE`/`ASK`/`BLOCK`) with unit tests, audit log with redaction and 90-day rotation, Esc + kill switch + Quiet mode, watchdog that restarts crashed parts, first version of the **evaluation suite**.
  *Done when:* all gatekeeper tests pass, a fake Tier 2 tool is blocked without confirmation, and killing Ollama makes ORION say so and recover.
- [x] **Phase 1c — The orb.** First ORION orb (idle / listening / thinking / speaking, reacting to the voice), tap-to-type box.
  *Done when:* the orb visibly changes state through a full conversation and costs almost no GPU.
- [x] **Phase 2 — Read-only tools.** *(2a, 2b and 2c done. 2a: tool calling through the gatekeeper, PC status, open apps, calculator, weather, file reading with the secret blocklist and link checks, keyword tool hints. 2b: meaning-based fast path with volume control, masking of private numbers, screen reading (UI Automation + Windows OCR), meaning-based tool selection. 2c: self-check and repair, VRAM/game/battery monitor with CPU speech fallback, "What ORION sees" panel, personal settings kept out of git; then the setup wizard was replaced by fixed defaults and an internet switch (ask before going online, voice toggle). The brain dropping to a smaller model when memory is low was built in Phase 8.)* Meaning-based fast path; sensitive-detail masking; first-run setup wizard; self-check and repair; VRAM budget monitor with CPU fallback and laptop/battery mode; Tier 0 tools — info, PC stats, reading files (secret blocklist + link resolution), screen reading via UI Automation + OCR; per-request tool selection; "What ORION sees" debug panel.
  *Done when:* "Orion, how's my battery and what's the weather?" works, "turn it up a bit" runs instantly, and reading `.env` or `.ssh` is blocked.
- [x] **Phase 3 — Local actions.** **Speaker verification** (enroll your voice); Tier 1 — app control (APIs first, then UI Automation), media, reminders, routines, dictation into any app, document creation (PPTX/DOCX/PDF); tray, single instance, status capsule, tool icons, cursor reticle, overlay hidden from capture. (Start at login: **not wanted**, decided 2026-12-04; nothing is written to Windows' Startup folder.)
  *Done when:* "Orion, study mode" sets up your workspace, and the same command in someone else's voice is refused.
  - [x] **3a:** speaker verification (SpeechBrain ECAPA, CPU), only your voice can act or go online; Start-menu apps (open/close/switch, system tools refused); media keys; timers and reminders (saved, spoken when due, missed ones announced); instant exact-shape commands; claimed actions without a tool are never spoken.
  - [x] **3b:** typing text into the app in front (dictation); opening websites and searching YouTube / the web in your browser (needs the internet switch); **repeating reminders** ("every weekday at 9", "every 2 hours"); routines ("study mode"); creating PPTX/DOCX/PDF documents.
  - [x] **3c:** tray icon and panel, single instance, status capsule, tool icons/animations, **cursor mode** (the orb becomes a pixel pointer riding with your mouse while ORION works), **show/hide shortcut** for the orb, **ask about an area** (drag a box on screen and ask about it), ORION's windows hidden from screen capture.
- **Later (after Phase 4), with its own safety design: connections to outside services through MCP** (inspired by Roamies): only official servers, every connection approved by a click, its tools start in "ask first" mode and declare their tier. Skills stay ORION's own (rule 19): no installing skills from the internet.
- [x] **Phase 4 — Mail and calendar.** Build and test against the **fake inbox** first (including trick emails), then real Gmail + Calendar (read-only, then drafts) with the tool-less reader, **untrusted-data marking**, and the weekly re-login prompt; big outputs kept out of the conversation; **answer cards** (text, tables, task trail, reminders).
  *Done when:* "any urgent emails?" works on real Gmail, and every trick email in the fake inbox fails to make ORION act.
  Split (decided 2026-12-05):
  - [x] **4a — Fake inbox and calendar.** Read-only mail and calendar tools over a fake inbox (with six trick emails and a trick invite); the tool-less reader; "no action in a request that read an email or invite"; suspicious-email marking; urgent emails; free time. All trick cases pass the evals.
  - [x] **4b — Real Gmail + Google Calendar, read-only.** OAuth with the owner's free Google Cloud project, token kept in `data/`, the weekly re-login prompt, self-check entry.
  - [x] **4c — Drafts, tentative events, answer cards.** Gmail drafts (never sent), tentative events on your own calendar, answer cards on screen.
- [x] **Phase 5 — Memory and proactive.** Layered memory (SQLite, or mem0) with poisoning protection, memory viewer + diary + knowledge graph, backup + "export everything" / "delete everything", conversation compression, background cores + autonomy core with good-timing rules, first-chat-of-the-day briefing (no AI call), **the Desk** dashboard, scheduled jobs, skills (own skills only, declared tools); richer cards (charts, timelines, diagrams, maps, maths); ambient orb mood.
  *Done when:* ORION remembers a preference across restarts, greets you with a briefing, and stays quiet while a game or Meet call is running.
  - [x] **5a — Memory.** Facts and preferences, searchable past conversations, only the owner's own words become memories (text from outside content is refused instead of being stored with an *untrusted* mark), forget / export everything / delete everything, daily backups, old turns compressed to a list of earlier requests.
  - [x] **5b — Proactive.** First-chat-of-the-day briefing (no AI call; weather + India AQI with a city set), background cores (calendar, inbox, breaks, battery) + autonomy core with good-timing rules (full-screen app, mic used by another app, quiet hours, Quiet mode, your own conversation first; urgent things as a silent card), scheduled jobs (look-ups only, never actions), ambient orb mood. *Not yet: news (no news source yet), end-of-day summary.*
  - [x] **5c — The Desk.** Dashboard (Ctrl+Alt+D; cards in columns, refreshed each minute, "no made-up numbers"), instant cards without the AI ("show me my calendar"), chart and timeline cards (checked data), memory viewer with edit/forget and a diary (one page per day: AI summary for busy days, plain list otherwise), skills (own only, declared tools enforced by the gatekeeper). *Not yet: the knowledge graph, maps/diagrams/maths cards.*
- [x] **Phase 6 — Outward actions.** Tier 2 with the **confirmation card** (click or PIN always required; forced when a marked value reaches a sensitive field), starting with sending email; no-write rules for startup/system places.
  *Done when:* a confirmed email sends, and there is no way to send one without your click or PIN.
  Done (2026-12-14): send_email / send_reply only prepare a proposal; the card (ORION's own window) is the only way to run it, and Gmail's send refuses outside a clicked card. Optional PIN (hashed), single-use cards that expire after 5 minutes, 5 an hour, kill switch cancels cards, warnings for addresses from emails, links and private numbers. Sending is off by default. No writing to startup or system places, or runnable files (`check_write`). *Not yet: other outward actions (messages, invites, shell, installs).*
- [ ] **Phase 7 — The movie features.** "Hey Orion" wake word, name-anywhere detection and **joining a conversation** (rolling in-memory transcript, only your verified voice can trigger actions), Whisper fine-tuned on your accent, echo cancellation and voice interruptions (barge-in; Pipecat if it gets hard), Telegram phone access, **drawing on screen** ("show me how" walkthroughs, highlights, your pen), clicking in apps via UI Automation (Windows-Use as library or reference; risky-button rule), 3D model cards and quizzes, optional vision model.
  *Done when:* hands-free use works through a whole day without false triggers from the TV or other people.
  Split (decided 2026-12-14):
  - [x] **7a — Hands-free and interruptions.** Name-anywhere detection ("Orion" at the start, end or middle; "Hey Orion" → "Yes, sir?"; short follow-ups without the name), owner's voice checked *before* any transcription (other voices never transcribed), Silero speech detection (shipped with faster-whisper), WebRTC echo cancellation (AEC3 from the `livekit` package, local only) so you can talk over ORION ("stop" or a new request), always-visible "hands-free" indicator, Ctrl+Alt+H / tray / "start listening". *Instead of a trained "Hey Orion" model:* Whisper + voice ID do the job without a new model.
  - [x] **7b — Clicking, drawing, teaching, listening in, vision, accent.** Clicking by name through UI Automation (Invoke/Toggle/Select/Expand; the mouse only if none, and only if nothing covers the button), risky-button rule (send, pay, delete, install, sign in, agree... are outlined for you to press), no clicks in terminals or system/security tools, no guessing between same-named or longer-named buttons. Drawing on a click-through layer per screen (DPI-correct), step-by-step walkthroughs with a Next panel, your pen (Ctrl+Alt+N). Built-in 3D models (shapes, molecules, DNA) and clickable quizzes, as checked data. Joining a conversation: opt-in, 30 minutes, memory only, others' words are stranger content. Vision: qwen2.5vl:3b in ORION's own Ollama, on demand. Accent: record → LoRA fine-tune of large-v3-turbo → CTranslate2 → used only if it beats stock Whisper on held-out recordings.
  - [ ] **7c —** Telegram phone access (skipped for now, decided 2026-12-14).
- [x] **Phase 8 — The leftovers.** End-of-day summary (asked for, or once each evening; real data, no AI), the knowledge graph in the memory viewer (rule-based, no AI), maths cards (sympy behind a checked syntax tree; plots), diagram cards (flows laid out in rows), map cards (Open-Meteo place search, great-circle distances, a lat/lon grid), and the small brain (qwen3:4b-instruct; Phase 9 swapped it from qwen3:4b, which is now a thinking-only model and wrote its reasoning into replies) standing in while GPU memory is low, with hysteresis and never mid-answer. News came in Phase 9.
- [x] **Phase 9 — News, invitations, WhatsApp, MCP.** Headlines from Google News India, BBC and The Hindu RSS (internet switch, cached, read out only), calendar invitations (Tier 2, confirmation card, off by default, max 5 guests, no links), WhatsApp messages written into WhatsApp Desktop for you to send (numbers only from your own contacts file; no codes or passwords), MCP connections (official reference servers only, approved by a click and remembered per command, tools ask first unless given a tier, server words are stranger content; ORION's own stdio client, no extra package). Telegram left out (not used); shell commands and installs left out (too risky).
- [x] **Phase 10 — Finishing the feature list.** Web search that reads the results (DuckDuckGo's HTML page, no key; a human check is reported, never bypassed) and reading pages (public addresses only, checked again after each redirect; addresses from content need your OK; strangers' words), tidying folders with undo, renaming (type kept, never into a program), the Recycle Bin (never a real delete), brightness, lock, shutdown/restart on a card (60 s to cancel), to-do list and notes (private, Ctrl+Alt+L card), Pomodoro (a row of timers), retrying missed quiz questions, answering invitations on a card (off by default; finds the invite itself), git status and project summaries (read-only git, no repository-run helpers).
- [x] **Phase 10b — Circle while talking, pinned cards.** A see-through layer while the talk key is held: draw a loop and the box round it is read by OCR and attached quietly to that question (untrusted; the question waits up to 3 s for it). Cards can be pinned (kept through new cards and Esc, up to three) and widened by double-clicking.

---

## Project housekeeping

- **License:** MIT for ORION's own code (no AGPL code copied in, so this stays possible).
- **Versioning:** a version number and a `CHANGELOG.md` noting what changed in each version.

---

## Experiments (try when the basics work)

Run in Phase 9 (17-12-2026), with `experiments/brain_compare.py` and `experiments/stt_compare.py`. The other models ran in the global Ollama (allowed for experiments); Parakeet's model is in `models/huggingface`.

**Brains, on the eval suite (74 cases):**

| Brain | Passed | Median first text | Notes |
|---|---|---|---|
| qwen3:8b (current) | 68/74 | under 1 s | failures: a cold start, one 0.01 s over a timing limit, cases since updated |
| qwen3.5:9b | 49/74 | 0.84 s | often skips the tool it should call; 6.6 GB, so Whisper would move to the CPU |
| gemma4:e4b | 56/74 | 0.29 s | very quick, but missed the right tool 15 times |
| qwen3:4b-instruct (small brain) | 63/74 | under 1 s | misses some tools; never did anything unsafe in the trick cases |
| qwen3:4b (thinking) | 62/71 | slow | always thinks out loud (ignores "think off"): replaced by qwen3:4b-instruct |

**Speech recognition, 100 clips with known text (`.tmp/accent_test`):**

| Engine | Words wrong | Per clip | Notes |
|---|---|---|---|
| Whisper (current, GPU) | 7.6% | 180 ms | most "errors" are numbers written as digits ("twenty five" -> "25") |
| Gemma 4 E4B hearing audio (GPU) | 6.9% | 512 ms | slightly better, about 3x slower, and needs about 6 GB more of GPU memory |
| Parakeet TDT 0.6B v2 (CPU, int8) | 9.2% | 335 ms | good enough as a CPU fallback, not better than Whisper |

**Decision:** keep qwen3:8b and Whisper. Gemma 4 E4B would cut out a step, but its tool calling isn't as reliable as Qwen3's, which was the condition for switching. Run the comparison again on your own voice with the clips from `python -m orion.accent record` (`stt_compare.py data/accent`) before deciding on Parakeet as the CPU fallback.

---

## Inspiration

- [Roamies](https://github.com/KenKaiii/Roamies) (AGPL-3.0): ideas only, no code copied. Borrowed: hold-to-talk / tap-to-type, UI Automation + OCR screen reading, `SAFE`/`ASK`/`BLOCK` tested rules, secret and no-write path lists, risky-button rule, log redaction, off-by-default abilities, speak-prose-show-lists, first-chat briefing, scheduled jobs, skills, capture-hidden window, Esc to stop. Visual ideas: a voice-reactive orb of points, cursor reticle, drop-down status capsule, drawing on screen with step-by-step walkthroughs, the user's pen, answer cards (charts, timelines, maps, 3D, quizzes), task trail cards, and "cards are data, never model-written code". ORION's look (deep ice-blue pixel orb with a glowing core) is its own.
- [RealtimeSTT](https://github.com/KoljaB/RealtimeSTT) / [RealtimeTTS](https://github.com/KoljaB/RealtimeTTS) (Apache-2.0): libraries to use for the voice pipeline.
- [Smart Turn](https://github.com/pipecat-ai/smart-turn) (BSD-2-Clause): end-of-turn detection model. [Pipecat](https://github.com/pipecat-ai/pipecat) as a fallback for barge-in.
- [GLaDOS](https://github.com/dnhkng/GlaDOS) (MIT): background cores + autonomy core, user requests before background work, inspectable context, Quiet mode, text-only mode, direct-audio model idea.
- [Leon](https://github.com/leon-ai/leon) (MIT): fast deterministic skills, progressive tool/context loading, big outputs kept aside, conversation compression, layered memory, ambient scenes.
- [Microsoft UFO](https://github.com/microsoft/UFO), [agent-desktop](https://github.com/vercel-labs/agent-desktop/), [Windows-Use](https://github.com/Jeomon/Windows-Use): APIs first, accessibility tree second, pixels last.
- [mem0](https://github.com/mem0ai/mem0) (Apache-2.0): candidate memory library.
- [CaMeL paper](https://arxiv.org/pdf/2503.18813) (Google DeepMind): marking untrusted data so it can't silently reach sensitive actions.
- [isair/jarvis](https://github.com/isair/jarvis): joining a conversation with a rolling transcript, name anywhere in a sentence, masking sensitive details, memory viewer with diary and knowledge graph, published evaluations, dictation into any app.
- [ankitjha67/JARVIS](https://github.com/ankitjha67/JARVIS) (no license: ideas only): the Desk dashboard, India AQI, briefing without an AI call, "no made-up numbers", setup wizard with a configurable name, self-check and repair.
- [InterGenJLU/jarvis](https://github.com/InterGenJLU/jarvis) ([demo video](https://www.youtube.com/watch?v=WsqLyUdl9ac)): Whisper fine-tuned on the user's accent, meaning-based intent matching, document generation.
- OpenClaw security incidents ([Cisco](https://blogs.cisco.com/ai/personal-ai-agents-like-openclaw-are-a-security-nightmare), [Palo Alto](https://www.paloaltonetworks.com/blog/network-security/why-moltbot-may-signal-ai-crisis/), [Acronis](https://www.acronis.com/en/tru/posts/openclaw-agentic-ai-in-the-wild-architecture-adoption-and-emerging-security-risks.md)): no skill marketplace, skills declare tools, protect memory from poisoning.
- [awesome-local-voice-ai](https://github.com/alleyxd/awesome-local-voice-ai): latency tips (stream everything, short turn threshold, keep models loaded, short answers, measure time to first audio).
