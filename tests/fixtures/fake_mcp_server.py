"""A tiny MCP server over stdio for tests: one 'echo' tool and one 'add' tool."""

import json
import sys

TOOLS = [
    {"name": "echo", "description": "Say the text back.",
     "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}},
    {"name": "add", "description": "Add two numbers.",
     "inputSchema": {"type": "object", "properties": {"a": {"type": "number"}, "b": {"type": "number"}},
                     "required": ["a", "b"]}},
    {"name": "tags", "description": "Takes a list (not offered).",
     "inputSchema": {"type": "object", "properties": {"items": {"type": "array"}}}},
]  # fmt: skip

print("starting up (a log line, not JSON)", flush=True)
for line in sys.stdin:
    msg = json.loads(line)
    if "id" not in msg:
        continue
    method, params = msg["method"], msg.get("params", {})
    if method == "initialize":
        result = {"protocolVersion": params["protocolVersion"], "capabilities": {"tools": {}},
                  "serverInfo": {"name": "fake", "version": "1"}}  # fmt: skip
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        args = params["arguments"]
        if params["name"] == "echo":
            text = args["text"]
        elif params["name"] == "add":
            text = str(args["a"] + args["b"])
        else:
            print(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -1, "message": "no"}}), flush=True)
            continue
        result = {"content": [{"type": "text", "text": text}]}
    else:
        print(
            json.dumps({"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": "unknown"}}), flush=True
        )
        continue
    print(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": result}), flush=True)
