"""The one interface every brain implements.

Swapping models (local Ollama today, something better later) means writing
another class with this shape and changing one setting.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any, Literal, NotRequired, Protocol, TypedDict


class Message(TypedDict):
    role: Literal["system", "user", "assistant", "tool"]
    content: str
    tool_calls: NotRequired[list[dict[str, Any]]]  # assistant asking for tools
    tool_name: NotRequired[str]  # a tool's result


@dataclass(frozen=True)
class ToolCall:
    """The brain asking to use a tool. It is only a request: the gatekeeper decides."""

    name: str
    arguments: dict[str, Any] = field(default_factory=dict)

    def as_message_part(self) -> dict[str, Any]:
        return {"function": {"name": self.name, "arguments": self.arguments}}


class Brain(Protocol):
    def stream_reply(self, messages: list[Message], tools: list[dict] | None = None) -> Iterator[str | ToolCall]:
        """Yield the reply as text chunks as soon as they are generated, plus any tool calls."""
        ...

    def warm_up(self) -> None:
        """Load the model so the first real request is fast."""
        ...
