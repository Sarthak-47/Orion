"""The one interface every brain implements.

Swapping models (local Ollama today, something better later) means writing
another class with this shape and changing one setting.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Literal, Protocol, TypedDict


class Message(TypedDict):
    role: Literal["system", "user", "assistant"]
    content: str


class Brain(Protocol):
    def stream_reply(self, messages: list[Message]) -> Iterator[str]:
        """Yield the reply as text chunks, as soon as they are generated."""
        ...

    def warm_up(self) -> None:
        """Load the model so the first real request is fast."""
        ...
