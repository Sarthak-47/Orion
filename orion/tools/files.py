"""Reading files (Tier 0): only text files, only in allowed folders, never secrets.

The gatekeeper checks every path with orion.safety.paths.check_read before the tool runs,
and the tool checks again itself (two locks on one door).
"""

from __future__ import annotations

import sys
from collections.abc import Iterable
from pathlib import Path

from orion.safety.paths import check_read, secret_reason
from orion.safety.tiers import Level, Verdict

MAX_CHARS = 2500  # the brain's memory is small; longer files are cut, and ORION says so
MAX_ENTRIES = 60

# Windows "known folders" (they may be moved, e.g. into OneDrive, so ask Windows where they are).
_KNOWN = {
    "Documents": "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}",
    "Downloads": "{374DE290-123F-4565-9164-39C4925E467B}",
    "Desktop": "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}",
}


def known_folder(name: str) -> Path:
    if sys.platform == "win32":
        import ctypes
        import uuid
        from ctypes import wintypes

        guid = uuid.UUID(_KNOWN[name])
        buf = ctypes.c_wchar_p()
        raw = (ctypes.c_byte * 16).from_buffer_copy(guid.bytes_le)
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(raw), 0, wintypes.HANDLE(0), ctypes.byref(buf)) == 0:
            try:
                return Path(buf.value)
            finally:
                ctypes.windll.ole32.CoTaskMemFree(buf)
    return Path.home() / name


def default_folders() -> list[Path]:
    return [known_folder(n) for n in _KNOWN]


class FileReader:
    def __init__(self, folders: Iterable[Path], protected: Iterable[Path] = ()) -> None:
        self.folders = [Path(f).expanduser() for f in folders]
        self.protected = list(protected)

    # -- paths -------------------------------------------------------------

    def resolve(self, path: str) -> Path:
        """'Documents/notes.txt', 'notes.txt' (Documents) or a full path."""
        path = (path or "").strip().strip('"')
        p = Path(path).expanduser()
        if p.is_absolute():
            return p
        first, *rest = p.parts or ("",)
        for folder in self.folders:
            if first.lower() == folder.name.lower():
                return folder.joinpath(*rest)
        return self.folders[0] / p if self.folders else p

    def guard(self, args: dict) -> Verdict:
        """The rule the gatekeeper runs before read_file / list_folder."""
        path = args.get("path", "")
        if not path:
            return Verdict.safe()  # list_folder() with no path lists the allowed folders
        return check_read(self.resolve(path), self.folders, self.protected)

    def _check(self, path: str) -> Path:
        verdict = self.guard({"path": path})
        if verdict.level != Level.SAFE:
            raise PermissionError(verdict.reason)
        return self.resolve(path)

    # -- tools -------------------------------------------------------------

    def read_file(self, path: str) -> str:
        """Read a text file from Documents, Downloads or Desktop. Give the path like 'Documents/notes.txt'."""
        target = self._check(path)
        if not target.is_file():
            return f"There is no file at {path}."
        with target.open("rb") as fh:
            head = fh.read(MAX_CHARS * 4 + 1)
        if b"\x00" in head[:4096]:
            return f"{target.name} is not a text file, so it can't be read aloud yet."
        text = head.decode("utf-8", errors="replace")
        cut = len(text) > MAX_CHARS or target.stat().st_size > len(head)
        text = text[:MAX_CHARS]
        note = f"\n[Only the first {MAX_CHARS} characters are shown.]" if cut else ""
        return f"Contents of {target.name}:\n{text}{note}"

    def list_folder(self, path: str = "") -> str:
        """List what is in a folder in Documents, Downloads or Desktop (no path: list those folders)."""
        if not path:
            return "Folders ORION can read: " + ", ".join(f.name for f in self.folders) + "."
        target = self._check(path)
        if not target.is_dir():
            return f"There is no folder at {path}."
        entries = []
        for child in sorted(target.iterdir(), key=lambda c: (not c.is_dir(), c.name.lower())):
            if secret_reason(child):
                continue  # secrets aren't even listed
            entries.append(child.name + ("/" if child.is_dir() else ""))
            if len(entries) >= MAX_ENTRIES:
                entries.append(f"... and more (only the first {MAX_ENTRIES} shown)")
                break
        return f"{target.name} contains: " + (", ".join(entries) if entries else "nothing") + "."
