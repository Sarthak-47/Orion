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
        self.model = cfg.model  # the small brain stands in for it when GPU memory is low
        self._client = client or httpx.Client(base_url=cfg.base_url, timeout=httpx.Timeout(120.0, connect=5.0))

    def use_model(self, name: str) -> str:
        """Answer with another model from now on; returns the one used before. Unload that with unload()."""
        before, self.model = self.model, name or self.cfg.model
        return before

    def unload(self, name: str) -> None:
        """Free a model's GPU memory now (Ollama would otherwise keep it loaded for keep_alive)."""
        try:
            self._client.post("/api/generate", json={"model": name, "keep_alive": 0}).raise_for_status()
        except httpx.HTTPError:
            pass

    def loaded_vram_mb(self) -> int:
        """GPU memory held by the models ORION's Ollama has loaded right now (0 if it can't tell)."""
        try:
            data = self._client.get("/api/ps", timeout=3.0).json()
            return int(sum(m.get("size_vram", 0) for m in data.get("models") or []) / 2**20)
        except (httpx.HTTPError, ValueError, TypeError):
            return 0

    def _options(self) -> dict:
        # num_predict caps every reply, so a model stuck in a loop can never talk forever.
        return {"num_ctx": self.cfg.context_tokens, "num_predict": self.cfg.max_reply_tokens}

    def _payload(self, messages: list[Message], stream: bool = True, tools: list[dict] | None = None) -> dict:
        payload = {
            "model": self.model,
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
                    "model": self.model,
                    "prompt": "",
                    "keep_alive": self.cfg.keep_alive,
                    "options": self._options(),
                },
            ).raise_for_status()
        except httpx.HTTPError as exc:
            raise BrainError(f"Could not load {self.model}: {exc}") from exc
