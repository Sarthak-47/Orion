"""Coding help (Tier 0, read-only): git status and a short summary of a project folder.

- Only in folders ORION may read, with the same rules as reading files (no secrets, not ORION's own).
- Git runs with read-only commands only (status, log, branch), with no pager, no prompts and no
  helper programs a repository could set up to run code (fsmonitor, external diff, textconv, hooks).
- File names, commit messages and the README were written by whoever made the project: they are marked
  as outside content, like a file.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path

from orion.safety.paths import secret_reason

MAX_README = 1500
SAFE_CONFIG = [
    "-c", "core.fsmonitor=false",
    "-c", "core.untrackedCache=false",
    "-c", "diff.external=",
    "-c", "core.pager=cat",
    "-c", "core.hooksPath=" + os.devnull,
    "-c", "protocol.allow=never",
]  # fmt: skip
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def run_git(folder: Path, *args: str) -> str:
    git = shutil.which("git")
    if git is None:
        raise FileNotFoundError("git isn't installed")
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update({"GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0", "GIT_PAGER": "cat"})
    out = subprocess.run(
        [git, "--no-pager", *SAFE_CONFIG, "-C", str(folder), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
        env=env,
        creationflags=_NO_WINDOW,
    )
    if out.returncode != 0:
        raise OSError(out.stderr.strip()[:150] or "git failed")
    return out.stdout.strip()


class GitTools:
    def __init__(self, resolve: Callable[[str], Path], guard, git: Callable[..., str] = run_git) -> None:
        self.resolve = resolve
        self.guard = guard
        self.git = git

    def _repo(self, folder: str) -> Path | str:
        target = self.resolve(folder)
        if not target.is_dir():
            return f"There's no folder at {folder}."
        try:
            top = Path(self.git(target, "rev-parse", "--show-toplevel"))
        except (OSError, FileNotFoundError) as exc:
            return f"{target.name} isn't a git project ({str(exc)[:60]})."
        # The project's top folder must be allowed too (a repo can start above the folder you named).
        verdict = self.guard({"path": str(top)})
        if verdict.level.name != "SAFE":
            return f"BLOCKED: {verdict.reason}"
        return top

    def git_status(self, folder: str) -> str:
        """Git status of a project folder: the branch, whether it is ahead or behind, and changed files."""
        repo = self._repo(folder)
        if isinstance(repo, str):
            return repo
        status = self.git(repo, "status", "--short", "--branch", "--untracked-files=normal")
        lines = status.splitlines()
        head, files = (lines[0] if lines else ""), lines[1:]
        shown = [f for f in files if not secret_reason(f[3:].strip('"'))][:25]
        more = f" ... and {len(files) - len(shown)} more" if len(files) > len(shown) else ""
        last = self.git(repo, "log", "-1", "--format=%h %s (%cr)") if head else ""
        changed = "no changes" if not files else f"{len(files)} changed: " + ", ".join(shown) + more
        return f"{repo.name}: {head.removeprefix('## ')}; {changed}. Last commit: {last or 'none'}."

    def summarise_project(self, folder: str) -> str:
        """What a project folder is: its README (start), top-level files and recent commits, to summarise."""
        target = self.resolve(folder)
        if not target.is_dir():
            return f"There's no folder at {folder}."
        entries = sorted(
            (c for c in target.iterdir() if not c.name.startswith(".") and not secret_reason(c)),
            key=lambda c: (not c.is_dir(), c.name.lower()),
        )
        listing = ", ".join(c.name + ("/" if c.is_dir() else "") for c in entries[:40])
        readme = next((c for c in entries if c.is_file() and c.stem.lower() == "readme"), None)
        text = ""
        if readme is not None:
            text = readme.read_text(encoding="utf-8", errors="replace")[:MAX_README]
        commits = ""
        repo = self._repo(folder)
        if not isinstance(repo, str):
            commits = self.git(repo, "log", "-8", "--format=%h %s (%cr)")
        parts = [f"Project {target.name}.", f"Top level: {listing or 'empty'}."]
        if commits:
            parts.append("Recent commits:\n" + commits)
        if text:
            parts.append(f"README (start):\n{text}")
        return "\n".join(parts)
