import json

import httpx
import pytest

from orion.brain.ollama import BrainError, OllamaBrain
from orion.config import BrainConfig


def make_brain(handler) -> OllamaBrain:
    cfg = BrainConfig()
    client = httpx.Client(base_url=cfg.base_url, transport=httpx.MockTransport(handler))
    return OllamaBrain(cfg, client=client)


def test_streams_chunks_and_sends_expected_payload():
    sent = {}

    def handler(request: httpx.Request) -> httpx.Response:
        sent.update(json.loads(request.content))
        lines = [
            {"message": {"content": "Four"}, "done": False},
            {"message": {"content": ", sir."}, "done": False},
            {"message": {"content": ""}, "done": True},
        ]
        return httpx.Response(200, text="\n".join(json.dumps(x) for x in lines))

    brain = make_brain(handler)
    out = list(brain.stream_reply([{"role": "user", "content": "2+2?"}]))
    assert out == ["Four", ", sir."]
    assert sent["model"] == "qwen3:8b"
    assert sent["think"] is False
    assert sent["keep_alive"] == "30m"
    assert sent["stream"] is True
    # Every reply is capped, so a model stuck in a loop can't talk forever.
    assert sent["options"]["num_predict"] == 1500


def test_warm_up_uses_same_context_as_requests():
    """A different context size makes Ollama reload the model on the first question."""
    bodies = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(200, text=json.dumps({"message": {"content": ""}, "done": True}))

    brain = make_brain(handler)
    brain.warm_up()
    list(brain.stream_reply([{"role": "user", "content": "hi"}]))
    assert bodies[0]["options"] == bodies[1]["options"]
    assert bodies[0]["keep_alive"] == bodies[1]["keep_alive"]


def test_error_from_server_raises_brain_error():
    brain = make_brain(lambda r: httpx.Response(200, text=json.dumps({"error": "model not found"})))
    with pytest.raises(BrainError, match="model not found"):
        list(brain.stream_reply([{"role": "user", "content": "hi"}]))


def test_bad_status_raises_brain_error():
    brain = make_brain(lambda r: httpx.Response(500, text="boom"))
    with pytest.raises(BrainError, match="500"):
        list(brain.stream_reply([{"role": "user", "content": "hi"}]))


def test_tool_calls_are_yielded_and_tools_are_sent():
    from orion.brain.base import ToolCall

    sent = {}

    def handler(request: httpx.Request) -> httpx.Response:
        sent.update(json.loads(request.content))
        lines = [
            {
                "message": {
                    "content": "",
                    "tool_calls": [
                        {"function": {"name": "weather", "arguments": {"city": "Pune"}}},
                        {"function": {"name": "pc_status", "arguments": "{}"}},
                    ],
                },
                "done": False,
            },
            {"message": {"content": ""}, "done": True},
        ]
        return httpx.Response(200, text="\n".join(json.dumps(x) for x in lines))

    tools = [{"type": "function", "function": {"name": "weather"}}]
    out = list(make_brain(handler).stream_reply([{"role": "user", "content": "weather?"}], tools=tools))
    assert out == [ToolCall("weather", {"city": "Pune"}), ToolCall("pc_status", {})]
    assert sent["tools"] == tools


def test_no_tools_key_when_there_are_no_tools():
    sent = {}

    def handler(request: httpx.Request) -> httpx.Response:
        sent.update(json.loads(request.content))
        return httpx.Response(200, text=json.dumps({"message": {"content": "hi"}, "done": True}))

    list(make_brain(handler).stream_reply([{"role": "user", "content": "hi"}]))
    assert "tools" not in sent
