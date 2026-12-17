"""Tidying files (Tier 1: local, and every step can be undone).

- Only inside the folders ORION may read (Documents, Downloads, Desktop by default), never secrets,
  shortcuts or ORION's own files: the same rules as reading (orion.safety.paths.check_read).
- Organising a folder moves the files at its top level into subfolders by type (Pictures, Documents...).
  Nothing is overwritten (a clash gets " (2)"), half-finished downloads are left alone, and "undo the
  tidy" puts every file back.
- Renaming stays in the same folder and keeps the file type; ORION never renames a file into a program.
- Deleting only ever moves a file or folder to the Recycle Bin, where you can restore it. ORION never
  deletes anything for good.
"""

from __future__ import annotations

import json
import re
import sys
import time
from collections.abc import Callable, Iterable
from pathlib import Path

from orion.paths import DATA
from orion.safety.paths import RUNNABLE_SUFFIXES, check_read, secret_reason
from orion.safety.tiers import Level, Verdict

UNDO_FILE = DATA / "tidy_undo.json"
MAX_MOVES = 500
GROUPS = {
    "Pictures": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".heic", ".svg", ".tif", ".tiff", ".ico"},
    "Videos": {".mp4", ".mkv", ".mov", ".avi", ".webm", ".wmv", ".flv", ".m4v"},
    "Music": {".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a", ".opus", ".wma"},
    "Documents": {".pdf", ".doc", ".docx", ".odt", ".rtf", ".txt", ".md", ".epub", ".pages"},
    "Spreadsheets": {".xls", ".xlsx", ".csv", ".ods", ".numbers"},
    "Slides": {".ppt", ".pptx", ".odp", ".key"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".iso"},
    "Installers": {".exe", ".msi", ".msix", ".appx", ".appinstaller"},
    "Code": {".py", ".js", ".ts", ".java", ".c", ".cpp", ".h", ".cs", ".go", ".rs", ".ipynb", ".json", ".html",
             ".css", ".sql", ".sh", ".xml", ".yaml", ".yml", ".toml"},
}  # fmt: skip
IN_PROGRESS = {".crdownload", ".part", ".partial", ".download", ".tmp", ".opdownload"}
_BAD_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def group_for(path: Path) -> str:
    suffix = path.suffix.lower()
    for group, suffixes in GROUPS.items():
        if suffix in suffixes:
            return group
    return "Other"


def free_name(target: Path) -> Path:
    """target, or 'name (2).ext', 'name (3).ext'... if it is taken."""
    if not target.exists():
        return target
    for n in range(2, 1000):
        candidate = target.with_name(f"{target.stem} ({n}){target.suffix}")
        if not candidate.exists():
            return candidate
    raise OSError("too many files with that name")


def recycle_windows(path: Path) -> None:
    """Move to the Recycle Bin (SHFileOperationW with FOF_ALLOWUNDO): restorable, never a real delete."""
    import ctypes
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [
            ("hwnd", wintypes.HWND),
            ("wFunc", wintypes.UINT),
            ("pFrom", wintypes.LPCWSTR),
            ("pTo", wintypes.LPCWSTR),
            ("fFlags", ctypes.c_uint16),
            ("fAnyOperationsAborted", wintypes.BOOL),
            ("hNameMappings", ctypes.c_void_p),
            ("lpszProgressTitle", wintypes.LPCWSTR),
        ]

    fo_delete, allow_undo, no_confirm, silent, no_ui = 3, 0x40, 0x10, 0x4, 0x400
    op = SHFILEOPSTRUCTW(
        None, fo_delete, str(path) + "\0", None, allow_undo | no_confirm | silent | no_ui, False, None, None
    )
    code = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if code != 0 or op.fAnyOperationsAborted:
        raise OSError(f"Windows couldn't move it to the Recycle Bin (code {code})")


class Tidier:
    def __init__(
        self,
        folders: Iterable[Path],
        protected: Iterable[Path] = (),
        resolve: Callable[[str], Path] | None = None,
        recycle: Callable[[Path], None] | None = None,
        undo_file: Path = UNDO_FILE,
    ) -> None:
        self.folders = [Path(f) for f in folders]
        self.protected = list(protected)
        self.resolve = resolve or self._resolve
        self.recycle = recycle or (recycle_windows if sys.platform == "win32" else None)
        self.undo_file = undo_file

    def _resolve(self, path: str) -> Path:
        from orion.tools.files import FileReader

        return FileReader(self.folders, self.protected).resolve(path)

    def _allowed(self, target: Path) -> Verdict:
        return check_read(target, self.folders, self.protected)

    def guard(self, args: dict) -> Verdict:
        """The gatekeeper's check before any tidy tool runs."""
        path = args.get("path") or args.get("folder") or ""
        if not path:
            return Verdict.block("Say which file or folder.")
        target = self.resolve(str(path))
        verdict = self._allowed(target)
        if verdict.level != Level.SAFE:
            return verdict
        if any(target.resolve() == f.resolve() for f in self.folders) and "folder" not in args:
            return Verdict.block(f"ORION won't rename or delete the {target.name} folder itself.")
        return Verdict.safe()

    def _check(self, path: str) -> Path:
        target = self.resolve(path)
        verdict = self._allowed(target)
        if verdict.level != Level.SAFE:
            raise PermissionError(verdict.reason)
        return target

    # -- tools -------------------------------------------------------------

    def organise_folder(self, folder: str = "Downloads") -> str:
        """Tidy a folder (Downloads by default): move the loose files at its top level into subfolders by type
        (Pictures, Videos, Documents, Archives, Installers...). Nothing is deleted or overwritten, and it can
        be undone with undo_tidy."""
        root = self._check(folder or "Downloads")
        if not root.is_dir():
            return f"There's no folder called {folder}."
        moves: list[list[str]] = []
        counts: dict[str, int] = {}
        for child in sorted(root.iterdir(), key=lambda c: c.name.lower()):
            if not child.is_file() or child.is_symlink() or secret_reason(child):
                continue
            if child.suffix.lower() in IN_PROGRESS or child.suffix.lower() in (".lnk", ".url"):
                continue
            if child.name.lower() in ("desktop.ini", "thumbs.db"):
                continue
            group = group_for(child)
            dest_dir = root / group
            dest_dir.mkdir(exist_ok=True)
            dest = free_name(dest_dir / child.name)
            child.rename(dest)
            moves.append([str(child), str(dest)])
            counts[group] = counts.get(group, 0) + 1
            if len(moves) >= MAX_MOVES:
                break
        if not moves:
            return f"{root.name} is already tidy: no loose files to sort."
        self._save_undo({"when": time.time(), "folder": str(root), "moves": moves})
        summary = ", ".join(f"{n} into {g}" for g, n in sorted(counts.items(), key=lambda kv: -kv[1]))
        return f"Tidied {root.name}: moved {len(moves)} files ({summary}). Say 'undo the tidy' to put them back."

    def undo_tidy(self) -> str:
        """Put back every file the last organise_folder moved."""
        try:
            data = json.loads(self.undo_file.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            return "There's no tidy to undo."
        back = missing = 0
        for original, moved in reversed(data.get("moves", [])):
            src, dest = Path(moved), Path(original)
            if self._allowed(src).level != Level.SAFE or self._allowed(dest).level != Level.SAFE:
                continue
            if not src.exists():
                missing += 1
                continue
            src.rename(free_name(dest))
            back += 1
        for group in GROUPS.keys() | {"Other"}:
            sub = Path(data.get("folder", "")) / group
            if sub.is_dir() and not any(sub.iterdir()):
                sub.rmdir()  # only the empty folders the tidy made
        self.undo_file.unlink(missing_ok=True)
        note = f" ({missing} had been moved or deleted since)" if missing else ""
        return f"Put {back} files back where they were{note}."

    def _save_undo(self, data: dict) -> None:
        self.undo_file.parent.mkdir(parents=True, exist_ok=True)
        self.undo_file.write_text(json.dumps(data), encoding="utf-8")

    def rename_file(self, path: str, new_name: str) -> str:
        """Rename a file or folder in Documents, Downloads or Desktop. It stays in the same folder and keeps
        its type (the extension is kept if new_name has none)."""
        target = self._check(path)
        if not target.exists():
            return f"There's no file at {path}."
        new_name = str(new_name).strip().strip(".")
        if not new_name or _BAD_NAME.search(new_name) or new_name in (".", ".."):
            return "That name can't be used for a file (no slashes or : * ? \" < > |)."
        if target.is_file() and not Path(new_name).suffix:
            new_name += target.suffix
        new = target.with_name(new_name)
        if target.is_file() and new.suffix.lower() != target.suffix.lower():
            if new.suffix.lower() in RUNNABLE_SUFFIXES:
                return f"ORION never renames a file into a {new.suffix} file: those can run programs."
            return f"That would change the file's type from {target.suffix} to {new.suffix}. Ask the user to confirm."
        verdict = self._allowed(new)
        if verdict.level != Level.SAFE:
            return f"BLOCKED: {verdict.reason}"
        if new.exists() and new.name.lower() != target.name.lower():
            return f"There's already a {new.name} there."
        target.rename(new)
        return f"Renamed {target.name} to {new.name}."

    def move_to_recycle_bin(self, path: str) -> str:
        """Delete a file or folder by moving it to the Recycle Bin, where the user can restore it.
        ORION never deletes anything for good."""
        target = self._check(path)
        if not target.exists():
            return f"There's no file at {path}."
        if self.recycle is None:
            return "The Recycle Bin is only on Windows."
        self.recycle(target)
        return f"Moved {target.name} to the Recycle Bin. You can restore it from there."
