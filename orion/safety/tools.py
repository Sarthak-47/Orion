"""Tools ORION can use, each registered with its risk tier.

The tier is set in code when the tool is defined. Nothing the brain says can
change it.
"""

from __future__ import annotations

import inspect
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

from orion.safety.tiers import Tier

# Argument names whose contents are private: the audit log stores only their length.
DEFAULT_PRIVATE_ARGS = frozenset({"text", "body", "content", "message", "note", "password", "pin"})


@dataclass(frozen=True)
class Tool:
    name: str
    tier: Tier
    func: Callable[..., Any]
    description: str = ""
    # Arguments whose text is never written to the audit log.
    private_args: frozenset[str] = DEFAULT_PRIVATE_ARGS
    # Arguments where a value from untrusted content (an email, a web page) forces confirmation.
    sensitive_args: frozenset[str] = frozenset()
    # Powerful abilities (file writing, shell, clicking in apps) start switched off.
    needs_enabling: bool = False
    # New tools can start in "pretend" mode: ORION says what it would do instead of doing it.
    dry_run: bool = False
    # (max calls, per seconds), e.g. (5, 3600) for "5 per hour".
    rate_limit: tuple[int, float] | None = None
    params: tuple[str, ...] = field(default=())

    def describe(self, args: dict[str, Any]) -> str:
        """Plain description of a call, for confirmations and dry runs."""
        shown = ", ".join(f"{k}={_short(v)}" for k, v in args.items())
        return f"{self.name}({shown})"


def _short(value: Any, limit: int = 60) -> str:
    text = repr(value)
    return text if len(text) <= limit else text[: limit - 3] + "..."


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> Tool:
        if tool.name in self._tools:
            raise ValueError(f"Tool {tool.name!r} is already registered")
        if not tool.params:
            sig = inspect.signature(tool.func)
            tool = replace(tool, params=tuple(sig.parameters))
        self._tools[tool.name] = tool
        return tool

    def tool(
        self,
        tier: Tier,
        *,
        name: str | None = None,
        description: str = "",
        private_args: frozenset[str] = DEFAULT_PRIVATE_ARGS,
        sensitive_args: frozenset[str] = frozenset(),
        needs_enabling: bool = False,
        dry_run: bool = False,
        rate_limit: tuple[int, float] | None = None,
    ) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        """Decorator: `@registry.tool(Tier.READ, description="...")`."""

        def wrap(func: Callable[..., Any]) -> Callable[..., Any]:
            self.register(
                Tool(
                    name=name or func.__name__,
                    tier=tier,
                    func=func,
                    description=description or (func.__doc__ or "").strip(),
                    private_args=private_args,
                    sensitive_args=sensitive_args,
                    needs_enabling=needs_enabling,
                    dry_run=dry_run,
                    rate_limit=rate_limit,
                )
            )
            return func

        return wrap

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def __contains__(self, name: object) -> bool:
        return name in self._tools

    def __iter__(self):
        return iter(self._tools.values())

    def __len__(self) -> int:
        return len(self._tools)
