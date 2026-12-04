"""Brain backed by a local Ollama model."""

from __future__ import annotations

import json
from collections.abc import Iterator

import httpx

from orion.brain.base import Message, ToolCall
from orion.config import BrainConfig


class BrainError(RuntimeError):
    pass


class OllamaBrain:
    def __init__(self, cfg: BrainConfig, client: httpx.Client | None = None) -> None:
        self.cfg = cfg
        self._client = client or httpx.Client(base_url=cfg.base_url, timeout=httpx.Timeout(120.0, connect=5.0))

    def _options(self) -> dict:
        # num_predict caps every reply, so a model stuck in a loop can never talk forever.
        return {"num_ctx": self.cfg.context_tokens, "num_predict": self.cfg.max_reply_tokens}

    def _payload(self, messages: list[Message], stream: bool = True, tools: list[dict] | None = None) -> dict:
        payload = {
            "model": self.cfg.model,
            "messages": messages,
            "stream": stream,
            # Thinking models (Qwen3) answer much faster for voice with thinking off.
            "think": False,
            "keep_alive": self.cfg.keep_alive,
            "options": self._options(),
        }
        if tools:
            payload["tools"] = tools
        return payload

    def stream_reply(self, messages: list[Message], tools: list[dict] | None = None) -> Iterator[str | ToolCall]:
        try:
            with self._client.stream("POST", "/api/chat", json=self._payload(messages, tools=tools)) as resp:
                if resp.status_code != 200:
                    resp.read()
                    raise BrainError(f"Ollama returned {resp.status_code}: {resp.text[:200]}")
                for line in resp.iter_lines():
                    if not line:
                        continue
                    data = json.loads(line)
                    if err := data.get("error"):
                        raise BrainError(str(err))
                    message = data.get("message", {})
                    if chunk := message.get("content"):
                        yield chunk
                    for call in message.get("tool_calls") or []:
                        fn = call.get("function", {})
                        args = fn.get("arguments") or {}
                        if isinstance(args, str):  # some models send the arguments as a JSON string
                            try:
                                args = json.loads(args)
                            except json.JSONDecodeError:
                                args = {}
                        yield ToolCall(str(fn.get("name", "")), args if isinstance(args, dict) else {})
                    if data.get("done"):
                        break
        except httpx.HTTPError as exc:
            raise BrainError(f"Cannot reach the brain at {self.cfg.base_url}: {exc}") from exc

    def warm_up(self) -> None:
        """Load the model into GPU memory with an empty request."""
        try:
            # Same options as real requests, or Ollama reloads the model on the first question.
            self._client.post(
                "/api/generate",
                json={
                    "model": self.cfg.model,
                    "prompt": "",
                    "keep_alive": self.cfg.keep_alive,
                    "options": self._options(),
                },
            ).raise_for_status()
        except httpx.HTTPError as exc:
            raise BrainError(f"Could not load {self.cfg.model}: {exc}") from exc
