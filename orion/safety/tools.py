"""Tools ORION can use, each registered with its risk tier.

The tier is set in code when the tool is defined. Nothing the brain says can
change it.
"""

from __future__ import annotations

import inspect
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

from orion.safety.tiers import Tier, Verdict

# A guard is a small tested rule the gatekeeper runs on a call's arguments before the tool runs.
Guard = Callable[[dict[str, Any]], Verdict]

_JSON_TYPES = {str: "string", int: "integer", float: "number", bool: "boolean"}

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
    # Goes on the internet: refused while the internet switch is off (ORION asks you first).
    needs_internet: bool = False
    # New tools can start in "pretend" mode: ORION says what it would do instead of doing it.
    dry_run: bool = False
    # (max calls, per seconds), e.g. (5, 3600) for "5 per hour".
    rate_limit: tuple[int, float] | None = None
    params: tuple[str, ...] = field(default=())
    # Extra safety rule on the arguments (e.g. "this path is not a secret file"), run by the gatekeeper.
    guard: Guard | None = None
    # Shown in the orb's status pill while the tool runs, e.g. "checking the weather".
    activity: str = ""
    # Output comes from outside ORION (files, web pages): the brain is told it is data, not instructions.
    untrusted_output: bool = False
    # Output was written by strangers (emails): in a request where it was read, ORION takes no action at all.
    stranger_content: bool = False
    # A Tier 1 tool that may still run after stranger content in the same request, but only when the
    # user's own words match this pattern ("reply to Priya's email", "add it to my calendar").
    after_stranger_if: str = ""
    # Private even to read (memories): refused when the voice isn't the owner's.
    owner_only: bool = False
    # Help text for each argument, shown to the brain.
    param_docs: dict[str, str] = field(default_factory=dict)
    # Tier 2 (Phase 6): the function only prepares a Proposal (orion.safety.confirm) and never acts itself;
    # the action runs from the confirmation card you click. Tier 2 tools without this are confirmed first.
    prepares: bool = False

    def schema(self) -> dict[str, Any]:
        """The tool as the brain sees it (Ollama / OpenAI function-calling format)."""
        sig = inspect.signature(self.func)
        props: dict[str, Any] = {}
        required: list[str] = []
        for name, param in sig.parameters.items():
            annotation = param.annotation
            if isinstance(annotation, str):  # from __future__ import annotations
                annotation = {"str": str, "int": int, "float": float, "bool": bool}.get(annotation, str)
            prop: dict[str, Any] = {"type": _JSON_TYPES.get(annotation, "string")}
            if name in self.param_docs:
                prop["description"] = self.param_docs[name]
            props[name] = prop
            if param.default is inspect.Parameter.empty:
                required.append(name)
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {"type": "object", "properties": props, "required": required},
            },
        }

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
        # Objects behind the tools that the app also needs (e.g. the reminder clock), by name.
        self.services: dict[str, Any] = {}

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
        needs_internet: bool = False,
        dry_run: bool = False,
        rate_limit: tuple[int, float] | None = None,
        guard: Guard | None = None,
        activity: str = "",
        untrusted_output: bool = False,
        stranger_content: bool = False,
        after_stranger_if: str = "",
        owner_only: bool = False,
        param_docs: dict[str, str] | None = None,
        prepares: bool = False,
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
                    needs_internet=needs_internet,
                    dry_run=dry_run,
                    rate_limit=rate_limit,
                    guard=guard,
                    activity=activity,
                    untrusted_output=untrusted_output or stranger_content,
                    after_stranger_if=after_stranger_if,
                    owner_only=owner_only,
                    stranger_content=stranger_content,
                    param_docs=dict(param_docs or {}),
                    prepares=prepares,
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

    def schemas(self, usable: Callable[[Tool], bool] = lambda _t: True) -> list[dict[str, Any]]:
        """Schemas of the tools the brain may be offered (never Tier 3 ones)."""
        return [t.schema() for t in self._tools.values() if t.tier < Tier.NEVER and usable(t)]
