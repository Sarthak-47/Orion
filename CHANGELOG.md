# Changelog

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
