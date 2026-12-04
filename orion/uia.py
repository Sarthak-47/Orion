"""The uiautomation library, with its log kept in logs\\ (by default it writes @AutomationLog.txt
into whatever folder ORION was started from)."""

from __future__ import annotations

from orion.paths import LOGS


def uia():
    import uiautomation as ua

    LOGS.mkdir(parents=True, exist_ok=True)
    ua.Logger.SetLogFile(str(LOGS / "uiautomation.log"))
    return ua
