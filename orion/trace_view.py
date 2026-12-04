"""Turn a request's Trace into readable text for the "What ORION sees" panel (no Qt here, so it is testable)."""

from __future__ import annotations

import json
from datetime import datetime

from orion.conversation import Trace

_SYSTEM_PREVIEW = 600  # the persona is long and the same every time: show its start only


def _secs(value: float | None) -> str:
    return "-" if value is None else f"{value:.2f} s"


def format_trace(trace: Trace | None) -> str:
    if trace is None:
        return "Nothing yet. Ask ORION something, then open this panel again (Ctrl+Alt+F12)."
    t = trace.timing
    lines = [
        f"Request at {datetime.fromtimestamp(trace.at):%H:%M:%S}",
        "",
        f"TIME TO FIRST AUDIO: {_secs(t.first_audio)}   (first text {_secs(t.first_text)}, total {_secs(t.total)})",
        "",
        "YOU (as the brain saw it, private numbers masked):",
        f"  {trace.question}",
        "",
    ]
    if trace.fast_path:
        lines += [f"FAST PATH: ran '{trace.fast_path}' instantly, without the brain.", "", f"ORION: {trace.reply}"]
        return "\n".join(lines)
    lines.append(f"TOOLS OFFERED ({len(trace.tools_offered)}): " + (", ".join(trace.tools_offered) or "none"))
    if trace.nudges:
        lines.append(f"NUDGES: the brain was told {trace.nudges}x to really use a tool instead of guessing.")
    lines.append("")
    if trace.tool_calls:
        lines.append("TOOL CALLS:")
        for name, args, result in trace.tool_calls:
            lines.append(f"  {name}({json.dumps(args, ensure_ascii=False)})")
            for row in result.splitlines()[:12]:
                lines.append(f"      {row}")
        lines.append("")
    lines += [f"ORION: {trace.reply}", "", "EXACT INPUT TO THE BRAIN:"]
    for m in trace.messages:
        content = m.get("content", "")
        if m["role"] == "system" and len(content) > _SYSTEM_PREVIEW:
            content = content[:_SYSTEM_PREVIEW] + f" ... [{len(content) - _SYSTEM_PREVIEW} more characters]"
        extra = ""
        if m.get("tool_calls"):
            extra = "  -> asks for: " + ", ".join(c["function"]["name"] for c in m["tool_calls"])
        label = m["role"].upper() + (f" ({m['tool_name']})" if m.get("tool_name") else "")
        lines.append(f"--- {label}{extra}")
        lines.append(content)
    return "\n".join(lines)
