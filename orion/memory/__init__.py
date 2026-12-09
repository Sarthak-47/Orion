"""ORION's memory: facts and preferences you tell it, and past conversations (see store.py)."""

from __future__ import annotations

from orion.memory.store import MemoryStore
from orion.memory.tools import MemoryTools
from orion.safety.tiers import Tier
from orion.safety.tools import ToolRegistry

__all__ = ["MemoryStore", "MemoryTools", "register_memory"]


def register_memory(registry: ToolRegistry, store: MemoryStore) -> MemoryTools:
    tools = MemoryTools(store)
    registry.tool(
        Tier.LOCAL,
        name="remember",
        activity="remembering",
        # Text that came from a file, the screen or a web page can't become a memory without asking.
        sensitive_args=frozenset({"fact"}),
        private_args=frozenset({"fact"}),
        rate_limit=(30, 3600),
        param_docs={"fact": "One short sentence about the user, e.g. 'Prefers tea over coffee'."},
    )(tools.remember)
    registry.tool(
        Tier.LOCAL,
        name="forget",
        activity="forgetting",
        param_docs={"what": "Words from the memory to remove, or 'that' for the last one."},
    )(tools.forget)
    registry.tool(Tier.READ, name="memories", activity="looking in memory", owner_only=True)(tools.memories)
    registry.tool(
        Tier.READ,
        name="recall",
        activity="looking in memory",
        owner_only=True,
        param_docs={"query": "The topic, in a few words."},
    )(tools.recall)
    registry.tool(Tier.LOCAL, name="export_everything", activity="exporting your data")(tools.export_everything)
    registry.services["memory"] = tools
    return tools
