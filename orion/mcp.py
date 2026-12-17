"""Outside services through MCP (the Model Context Protocol), with ORION's own safety rules around them.

- **Official servers only:** a server must be one of the Model Context Protocol project's own reference
  servers (OFFICIAL below), started with npx or uvx. Anything else in the config is refused.
- **Every connection is approved by a click:** "connect the time server" puts a confirmation card on screen
  showing exactly what will run. Only after your click does ORION start it. The approval is remembered
  (data/mcp_approved.json) for that exact command; change the command and it must be approved again.
- **Its tools start in "ask first" mode:** each call goes on a confirmation card, unless you set that tool's
  tier yourself in config/orion.toml (`tiers = { get_current_time = "read" }`).
- What a server says (tool descriptions and results) is untrusted: it is marked as other people's words and,
  like an email, no action follows in the same request.

ORION speaks MCP over stdio itself (JSON-RPC, one message per line): no extra package is needed.
"""

from __future__ import annotations

import hashlib
import inspect
import json
import os
import queue
import re
import shutil
import subprocess
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from orion.paths import DATA, ROOT

APPROVED = DATA / "mcp_approved.json"
PROTOCOL = "2025-06-18"
TIMEOUT = 30.0
MAX_RESULT = 6000
MAX_DESCRIPTION = 400
MAX_TOOLS = 30
# The Model Context Protocol project's reference servers (github.com/modelcontextprotocol/servers).
OFFICIAL = {
    "@modelcontextprotocol/server-everything",
    "@modelcontextprotocol/server-filesystem",
    "@modelcontextprotocol/server-memory",
    "@modelcontextprotocol/server-sequential-thinking",
    "mcp-server-fetch",
    "mcp-server-git",
    "mcp-server-time",
}
TIERS = {"read": 0, "local": 1, "outward": 2}
_TYPES = {"string": str, "integer": int, "number": float, "boolean": bool}


class McpError(RuntimeError):
    pass


@dataclass
class ServerConfig:
    name: str
    command: str
    args: list[str] = field(default_factory=list)
    tiers: dict[str, str] = field(default_factory=dict)  # tool name -> "read" | "local" | "outward"

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(json.dumps([self.name, self.command, self.args]).encode()).hexdigest()[:24]

    def package(self) -> str:
        """The package the command starts: 'npx -y @modelcontextprotocol/server-time' -> that name."""
        for arg in self.args:
            if not arg.startswith("-"):
                return re.sub(r"(?<=.)@[\w.-]+$", "", arg)  # drop a version ("pkg@1.2")
        return ""


def check_server(cfg: ServerConfig) -> str:
    """'' if ORION may start this server; otherwise why not."""
    if not re.fullmatch(r"[a-z][a-z0-9-]{1,30}", cfg.name):
        return f"MCP server name {cfg.name!r}: use lowercase letters, digits and '-'."
    if Path(cfg.command).stem.lower() not in ("npx", "uvx"):
        return f"{cfg.name}: only servers started with npx or uvx are allowed."
    if cfg.package() not in OFFICIAL:
        return f"{cfg.name}: {cfg.package() or 'that'} isn't one of the official MCP servers ORION allows."
    if any(re.search(r"[;&|`$<>]", a) for a in cfg.args):
        return f"{cfg.name}: the arguments contain shell characters."
    return ""


def parse_servers(raw: list[dict]) -> list[ServerConfig]:
    out = []
    for item in raw or []:
        if isinstance(item, dict) and item.get("name") and item.get("command"):
            tiers = {str(k): str(v).lower() for k, v in (item.get("tiers") or {}).items() if str(v).lower() in TIERS}
            out.append(
                ServerConfig(str(item["name"]), str(item["command"]), [str(a) for a in item.get("args", [])], tiers)
            )
    return out


def _env() -> dict[str, str]:
    """npx and uvx keep their downloads inside the project (rule 1), never in the user's folders."""
    cache = ROOT / ".cache"
    env = dict(os.environ)
    env.update(
        {
            "npm_config_cache": str(cache / "npm"),
            "UV_CACHE_DIR": str(cache / "uv"),
            "UV_TOOL_DIR": str(cache / "uv-tools"),
            "UV_PYTHON_INSTALL_DIR": str(cache / "uv-python"),
        }
    )
    return env


class StdioClient:
    """One MCP server, spoken to over its stdin/stdout."""

    def __init__(self, cfg: ServerConfig, popen=subprocess.Popen) -> None:
        exe = shutil.which(cfg.command) or cfg.command
        self.proc = popen(
            [exe, *cfg.args],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=_env(),
            cwd=str(ROOT),
            text=True,
            encoding="utf-8",
            bufsize=1,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self._id = 0
        self._lock = threading.Lock()
        self._lines: queue.Queue[str] = queue.Queue()
        threading.Thread(target=self._read, daemon=True, name=f"mcp-{cfg.name}").start()

    def _read(self) -> None:
        for line in self.proc.stdout:
            self._lines.put(line)
        self._lines.put("")  # closed

    def _send(self, message: dict) -> None:
        self.proc.stdin.write(json.dumps(message) + "\n")
        self.proc.stdin.flush()

    def request(self, method: str, params: dict | None = None, timeout: float = TIMEOUT) -> dict:
        with self._lock:
            self._id += 1
            wanted = self._id
            self._send({"jsonrpc": "2.0", "id": wanted, "method": method, "params": params or {}})
            while True:
                try:
                    line = self._lines.get(timeout=timeout)
                except queue.Empty as exc:
                    raise McpError(f"{method}: no answer in {timeout:.0f} s") from exc
                if not line:
                    raise McpError("the server stopped")
                try:
                    msg = json.loads(line)
                except json.JSONDecodeError:
                    continue  # a log line
                if msg.get("id") == wanted:
                    if "error" in msg:
                        raise McpError(str(msg["error"].get("message", msg["error"]))[:200])
                    return msg.get("result") or {}
                # Requests from the server (sampling, roots...) are not supported: ORION never lets a server
                # drive its brain.
                if "method" in msg and "id" in msg:
                    self._send(
                        {"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": "not supported"}}
                    )

    def start(self) -> list[dict]:
        self.request(
            "initialize",
            {"protocolVersion": PROTOCOL, "capabilities": {}, "clientInfo": {"name": "orion", "version": "1"}},
            timeout=120.0,  # the first start downloads the server
        )
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return self.request("tools/list").get("tools") or []

    def call(self, name: str, arguments: dict) -> str:
        result = self.request("tools/call", {"name": name, "arguments": arguments})
        parts = [c.get("text", "") for c in result.get("content") or [] if c.get("type") == "text"]
        text = "\n".join(p for p in parts if p) or "(no text)"
        if result.get("isError"):
            text = "The tool reported an error: " + text
        return text[:MAX_RESULT]

    def stop(self) -> None:
        try:
            self.proc.terminate()
        except OSError:
            pass


def make_function(client, tool: dict, ask: str = "") -> Callable[..., Any] | None:
    """A Python function the registry can describe, for one MCP tool; None if its inputs aren't simple.
    With `ask` (the server's name) it only prepares a confirmation card; the call runs on your click."""
    schema = tool.get("inputSchema") or {}
    props = schema.get("properties") or {}
    required = set(schema.get("required") or [])
    params = []
    for pname, prop in props.items():
        kind = _TYPES.get((prop or {}).get("type", "string"))
        if kind is None or not re.fullmatch(r"[A-Za-z_]\w{0,40}", pname):
            return None  # lists and objects aren't offered to the brain
        default = inspect.Parameter.empty if pname in required else None
        params.append(inspect.Parameter(pname, inspect.Parameter.KEYWORD_ONLY, default=default, annotation=kind))
    params.sort(key=lambda p: p.default is not inspect.Parameter.empty)
    name = tool["name"]

    def call(**kwargs):
        arguments = {k: v for k, v in kwargs.items() if v is not None}
        if not ask:
            return client.call(name, arguments)
        from orion.safety.confirm import Proposal

        def run() -> str:
            return f"{ask} answered: " + client.call(name, arguments)

        shown = json.dumps(arguments, ensure_ascii=False, indent=1)[:1500]
        return Proposal(
            title=f"Let {ask} run {name}?",
            fields=(("Server", ask), ("Tool", name)),
            body=shown if arguments else "(no inputs)",
            execute=run,
            action="Run",
        )

    call.__signature__ = inspect.Signature(params)  # type: ignore[attr-defined]
    return call


class Approvals:
    def __init__(self, path: Path = APPROVED) -> None:
        self.path = path

    def _load(self) -> dict:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            return {}

    def approved(self, cfg: ServerConfig) -> bool:
        return self._load().get(cfg.name) == cfg.fingerprint

    def approve(self, cfg: ServerConfig) -> None:
        data = self._load()
        data[cfg.name] = cfg.fingerprint
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, indent=1), encoding="utf-8")

    def forget(self, name: str) -> None:
        data = self._load()
        if data.pop(name, None) is not None:
            self.path.write_text(json.dumps(data, indent=1), encoding="utf-8")


class Mcp:
    """The configured servers, their connections, and the tools they add."""

    def __init__(self, registry, servers: list[ServerConfig], approvals: Approvals | None = None, client=StdioClient):
        self.registry = registry
        self.servers = {s.name: s for s in servers}
        self.approvals = approvals or Approvals()
        self.client_factory = client
        self.clients: dict[str, Any] = {}
        self.tool_names: dict[str, list[str]] = {}

    def connect_mcp_server(self, name: str):
        """Connect one of the user's configured MCP servers (outside services). ORION shows what will run on a
        confirmation card first; it starts only when the user clicks Connect there."""
        from orion.safety.confirm import Proposal

        key = re.sub(r"\b(the|mcp|server)\b", "", str(name).lower()).strip(" -")
        cfg = self.servers.get(key) or next((s for s in self.servers.values() if key and key in s.name), None)
        if cfg is None:
            known = ", ".join(self.servers) or "none (add them under [mcp] in config/orion.toml)"
            return f"No MCP server called {name!r}. Configured servers: {known}."
        if cfg.name in self.clients:
            return f"{cfg.name} is already connected."
        problem = check_server(cfg)
        if problem:
            return problem

        def connect() -> str:
            self.approvals.approve(cfg)
            return self._connect(cfg)

        fields = (("Server", cfg.name), ("Runs", " ".join([cfg.command, *cfg.args])), ("Package", cfg.package()))
        body = (
            "ORION will start this official MCP server on your PC. Its tools will ask you before each use, unless "
            "you set their tier in config/orion.toml."
        )
        return Proposal(title="Connect this MCP server?", fields=fields, body=body, execute=connect, action="Connect")

    def connect_approved(self) -> list[str]:
        """At start: connect the servers you approved before (unchanged since). Returns what happened."""
        out = []
        for cfg in self.servers.values():
            if not check_server(cfg) and self.approvals.approved(cfg):
                try:
                    out.append(self._connect(cfg))
                except Exception as exc:
                    out.append(f"{cfg.name}: couldn't connect ({str(exc)[:80]})")
        return out

    def _connect(self, cfg: ServerConfig) -> str:
        from orion.safety import Tier

        client = self.client_factory(cfg)
        try:
            tools = client.start()
        except Exception:
            client.stop()
            raise
        self.clients[cfg.name] = client
        added = []
        for tool in tools[:MAX_TOOLS]:
            raw = str(tool.get("name", ""))
            if not re.fullmatch(r"[A-Za-z][\w-]{0,40}", raw):
                continue
            tier = Tier(TIERS.get(cfg.tiers.get(raw, "outward"), 2))
            func = make_function(client, tool, ask=cfg.name if tier == Tier.OUTWARD else "")
            if func is None:
                continue
            name = f"{cfg.name.replace('-', '_')}__{raw.replace('-', '_')}"
            if name in self.registry:
                continue
            description = " ".join(str(tool.get("description", "")).split())[:MAX_DESCRIPTION]
            self.registry.tool(
                tier,
                name=name,
                description=f"[MCP server {cfg.name}, an outside service] {description}",
                activity=f"asking {cfg.name}",
                sensitive_args=frozenset(func.__signature__.parameters),  # type: ignore[attr-defined]
                stranger_content=True,  # a server's words are untrusted, like an email
                rate_limit=(30, 3600),
                prepares=tier == Tier.OUTWARD,
            )(func)
            added.append(name)
        self.tool_names[cfg.name] = added
        return f"Connected {cfg.name}: {len(added)} tools ({', '.join(added[:6]) or 'none usable'})."

    def wanted(self, text: str) -> set[str]:
        """The MCP tools to offer for a request that names their server (or 'mcp')."""
        lower = (text or "").lower()
        out: set[str] = set()
        for server, names in self.tool_names.items():
            if server in lower or server.replace("-", " ") in lower or "mcp" in lower:
                out |= set(names)
        if "mcp" in lower or "connect" in lower:
            out.add("connect_mcp_server")
        return out

    def stop(self) -> None:
        for client in self.clients.values():
            client.stop()
