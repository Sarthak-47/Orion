# Changelog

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
