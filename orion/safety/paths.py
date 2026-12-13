"""Which files ORION may read. Small, tested rules (PLAN.md safety rules 4, 10 and 12).

- Only inside allowed folders (Documents, Downloads, Desktop by default).
- Never secrets: SSH/GPG/cloud keys, .env files, key and certificate files, password databases,
  browser cookies and saved logins, Windows credential stores, shell history, ORION's own data.
- Links are followed before checking: a shortcut, symlink or junction in Downloads that points
  into a protected place is checked by where it really goes, and .lnk shortcut files are never opened.
"""

from __future__ import annotations

import fnmatch
import os
from collections.abc import Iterable
from pathlib import Path, PureWindowsPath

from orion.safety.tiers import Verdict

# Folder names that hold secrets, anywhere in a path (compared case-insensitively).
SECRET_DIRS = frozenset(
    {
        ".ssh",
        ".gnupg",
        ".aws",
        ".azure",
        ".kube",
        ".docker",
        ".password-store",
        "psreadline",  # PowerShell history
    }
)
# Windows credential stores: these names count only right under a "Microsoft" folder
# (so a notes folder called "vault" is fine).
SECRET_UNDER_MICROSOFT = frozenset({"credentials", "protect", "vault", "crypto", "systemcertificates"})

# File name patterns that are secrets, wherever they are.
SECRET_FILES = (
    ".env",
    ".env.*",
    "*.env",
    "*.pem",
    "*.key",
    "*.pfx",
    "*.p12",
    "*.ppk",
    "*.kdbx",
    "*.keystore",
    "*.jks",
    "id_rsa*",
    "id_dsa*",
    "id_ecdsa*",
    "id_ed25519*",
    ".netrc",
    "_netrc",
    ".git-credentials",
    ".npmrc",
    ".pypirc",
    "credentials.json",
    "token.json",
    "*.token",
    "secrets.*",
    "cookies",
    "cookies-journal",
    "login data",
    "login data-journal",
    "web data",
    "key3.db",
    "key4.db",
    "logins.json",
    "consolehost_history.txt",
    ".bash_history",
    ".zsh_history",
    ".python_history",
    ".psql_history",
    ".mysql_history",
)

# Never followed or opened: Windows shortcut files could point anywhere.
SHORTCUT_SUFFIXES = (".lnk", ".url")


def _parts(path: Path | str) -> list[str]:
    return [p.lower() for p in PureWindowsPath(str(path)).parts]


def secret_reason(path: Path | str) -> str | None:
    """Why this path is a secret, or None if it isn't."""
    parts = _parts(path)
    for i, part in enumerate(parts):
        if i > 0 and parts[i - 1] == "microsoft" and part in SECRET_UNDER_MICROSOFT:
            return f"Microsoft/{part} is a Windows credential store"
    for part in parts[:-1]:
        if part in SECRET_DIRS:
            return f"the {part} folder holds secrets"
    name = parts[-1] if parts else ""
    if name in SECRET_DIRS:
        return f"the {name} folder holds secrets"
    for pattern in SECRET_FILES:
        if fnmatch.fnmatchcase(name, pattern):
            return f"{name} is a secrets file"
    return None


def is_inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def resolve(path: Path) -> Path:
    """The real target, following symlinks and junctions."""
    return Path(os.path.realpath(path))


# Places ORION never writes to (rule 11): things there run by themselves or change how Windows works.
_NEVER_WRITE_PARTS = (
    ("microsoft", "windows", "start menu"),  # Start menu and the Startup folder
    ("windowspowershell",),  # PowerShell profiles (run at every start)
    ("powershell",),
)
_NEVER_WRITE_ROOTS = ("windows", "program files", "program files (x86)", "programdata")
# Files that run when opened: never written by ORION, wherever.
RUNNABLE_SUFFIXES = frozenset(
    {".exe", ".bat", ".cmd", ".com", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".msi",
     ".scr", ".reg", ".lnk", ".url", ".dll", ".hta", ".pif", ".cpl", ".inf"}
)  # fmt: skip


def check_write(path: Path | str, allowed_roots: Iterable[Path], protected: Iterable[Path] = ()) -> Verdict:
    """SAFE if ORION may create this file: inside an allowed folder, not a runnable file, not a secret,
    never in startup or system places, and never in ORION's own data or config."""
    raw = Path(os.path.abspath(Path(path).expanduser()))
    if raw.suffix.lower() in RUNNABLE_SUFFIXES:
        return Verdict.block(f"ORION never writes {raw.suffix} files: they can run programs.")
    real = resolve(raw.parent) / raw.name
    for candidate in (raw, real):
        why = secret_reason(candidate)
        if why:
            return Verdict.block(f"Blocked: {why}.")
        parts = _parts(candidate)
        if len(parts) > 1 and parts[1] in _NEVER_WRITE_ROOTS:
            return Verdict.block("Blocked: ORION never writes into Windows or program folders.")
        for marker in _NEVER_WRITE_PARTS:
            n = len(marker)
            if any(tuple(parts[i : i + n]) == marker for i in range(len(parts) - n + 1)):
                return Verdict.block("Blocked: ORION never writes to startup places or PowerShell profiles.")
    for place in protected:
        place = resolve(Path(place))
        if is_inside(raw, place) or is_inside(real, place):
            return Verdict.block("Blocked: that is ORION's own data or settings.")
    roots = [resolve(Path(r)) for r in allowed_roots]
    if not any(is_inside(raw, r) for r in roots) or not any(is_inside(real, r) for r in roots):
        return Verdict.block("ORION only writes new files into its own output folder.")
    return Verdict.safe()


def check_read(path: Path | str, allowed_roots: Iterable[Path], protected: Iterable[Path] = ()) -> Verdict:
    """SAFE if ORION may read this file or folder, otherwise BLOCK with a reason."""
    raw = Path(os.path.abspath(Path(path).expanduser()))
    if raw.suffix.lower() in SHORTCUT_SUFFIXES:
        return Verdict.block("Shortcut files aren't opened; ask for the file it points to.")
    real = resolve(raw)
    for candidate in (raw, real):
        why = secret_reason(candidate)
        if why:
            return Verdict.block(f"Blocked: {why}. ORION never reads secrets.")
    for place in protected:
        place = resolve(Path(place))
        if is_inside(raw, place) or is_inside(real, place):
            return Verdict.block("Blocked: that is ORION's own private data.")
    roots = [resolve(Path(r)) for r in allowed_roots]
    if not any(is_inside(raw, r) for r in roots) or not any(is_inside(real, r) for r in roots):
        names = ", ".join(r.name for r in roots) or "none"
        return Verdict.block(f"ORION can only read files in these folders: {names}.")
    return Verdict.safe()
