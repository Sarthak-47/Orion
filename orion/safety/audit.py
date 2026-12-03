"""The audit log: what ORION did, when, and why. Stored locally, one file per day.

- Private text (email bodies, typed text, notes) is never written: only its length.
- Long digit runs (phone, card, Aadhaar numbers, OTPs) are masked in everything logged.
- Files older than the retention period (90 days) are deleted automatically.
"""

from __future__ import annotations

import json
import re
import threading
from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from orion.paths import LOGS

_FILE = re.compile(r"^audit-(\d{4}-\d{2}-\d{2})\.jsonl$")
_LONG_DIGITS = re.compile(r"(?<!\d)(?:\d[ -]?){5,}\d(?!\d)")


def mask_numbers(text: str) -> str:
    """Hide runs of 6+ digits (phone, card, ID numbers, OTPs)."""
    return _LONG_DIGITS.sub("[number]", text)


def _clean(value: Any) -> Any:
    if isinstance(value, str):
        return mask_numbers(value)
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_clean(v) for v in value]
    if isinstance(value, int | float | bool) or value is None:
        return value
    return mask_numbers(repr(value))


def redact_args(args: dict[str, Any], private_args: Iterable[str]) -> dict[str, Any]:
    """Arguments as they go into the log: private ones become their length."""
    private = set(private_args)
    out: dict[str, Any] = {}
    for key, value in args.items():
        if key in private:
            out[key] = f"[{len(str(value))} chars]"
        else:
            out[key] = _clean(value)
    return out


class AuditLog:
    def __init__(
        self,
        folder: Path | None = None,
        retention_days: int = 90,
        clock: Callable[[], datetime] = datetime.now,
    ) -> None:
        self.folder = folder or LOGS / "audit"
        self.retention_days = retention_days
        self._clock = clock
        self._lock = threading.Lock()
        self.folder.mkdir(parents=True, exist_ok=True)

    def record(self, event: str, **fields: Any) -> dict[str, Any]:
        """Append one entry. Callers pass already-redacted args; everything is number-masked again."""
        now = self._clock()
        entry = {"time": now.isoformat(timespec="seconds"), "event": event, **_clean(fields)}
        line = json.dumps(entry, ensure_ascii=False)
        with self._lock:
            path = self.folder / f"audit-{now.date().isoformat()}.jsonl"
            with path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        return entry

    def prune(self) -> list[Path]:
        """Delete log files older than the retention period. Returns what was deleted."""
        cutoff = self._clock().date() - timedelta(days=self.retention_days)
        deleted: list[Path] = []
        for path in self.folder.glob("audit-*.jsonl"):
            m = _FILE.match(path.name)
            if m and date.fromisoformat(m.group(1)) < cutoff:
                path.unlink()
                deleted.append(path)
        return deleted

    def entries(self, day: date | None = None) -> list[dict[str, Any]]:
        """Read one day's entries (today by default)."""
        day = day or self._clock().date()
        path = self.folder / f"audit-{day.isoformat()}.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
