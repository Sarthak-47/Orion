"""Risk tiers and the gatekeeper's three possible answers."""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum, StrEnum


class Tier(IntEnum):
    """How risky a tool is (see PLAN.md, "Features by risk tier")."""

    READ = 0  # read-only: runs right away
    LOCAL = 1  # local and reversible: runs right away, logged
    OUTWARD = 2  # outward or irreversible: needs your confirmation
    NEVER = 3  # payments, passwords, security settings: always refused


class Level(StrEnum):
    SAFE = "safe"  # go ahead
    ASK = "ask"  # only with the user's explicit confirmation
    BLOCK = "block"  # never


@dataclass(frozen=True)
class Verdict:
    level: Level
    reason: str = ""

    @classmethod
    def safe(cls, reason: str = "") -> Verdict:
        return cls(Level.SAFE, reason)

    @classmethod
    def ask(cls, reason: str) -> Verdict:
        return cls(Level.ASK, reason)

    @classmethod
    def block(cls, reason: str) -> Verdict:
        return cls(Level.BLOCK, reason)
