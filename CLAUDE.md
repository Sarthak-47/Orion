# ORION — Project Rules

These rules come from the project owner and override any default behaviour.

## 1. Nothing leaves the project folder
- Every file ORION or its tooling creates (code, models, caches, logs, data, temp files) lives inside this project folder.
- Caches and model downloads are redirected into the project (git-ignored), e.g. `UV_CACHE_DIR`, `PIP_CACHE_DIR`, `HF_HOME`, `TORCH_HOME`, `OLLAMA_MODELS`, `TMP` / `TEMP` set to folders under the project.
- No global installs, no changes to system or user settings, no global environment variables.
- **AI models stay in the project:** ORION starts its own Ollama process with `OLLAMA_MODELS` pointing to a git-ignored folder inside the project. Ollama's global model folder is not used.
- The only thing that goes outside is a `git push` to the project's GitHub repo (see rule 3).

## 2. All dependencies go in the virtual environment
- The virtual environment `.venv/` is created from the existing **Python 3.11** (`C:\Users\Sarthak Singh\AppData\Local\Programs\Python\Python311\python.exe`). No new Python is installed.
- Every Python package is installed **only** inside the project's virtual environment (`.venv/`).
- Never `pip install` into a system or Anaconda Python. Never `pip install --user`.
- Dependency versions are pinned (lock file committed).

## 3. Git and GitHub
- Repository: https://github.com/Sarthak-47/Orion (public).
- Commits and pushes are made **only** as `Sarthak-47 <0906sarthak@gmail.com>`, set in this repo's local git config. (The owner knows this email is public in commit history and chose it.)
- **When to push:** after each finished, tested step (for example "Phase 1a done"), without asking each time. Never push broken or untested work.
- **No `Co-Authored-By` lines, no "Generated with" footers, no AI attribution of any kind** in commits, PR descriptions or tags. Not even Claude.
- Never commit secrets, tokens, `.env` files, models, caches, logs or personal data (`.gitignore` + gitleaks).

## 4. CI/CD
- GitHub Actions runs lint, tests and a secret scan on every push and pull request.
- CI never needs API keys, models or personal data; tests use fakes (e.g. the fake inbox).

## 5. When anything is unclear, ask first
- If a request, a rule, or the right action is unclear, **ask the owner before acting**.
- This includes anything that would install software, touch files outside this folder, push to GitHub, or spend money.

## Reference
- The full design lives in [PLAN.md](PLAN.md).
