"""Tail the newest Claude Code transcript: tool calls and token usage, no hooks needed."""
from datetime import datetime
from pathlib import Path

from ..redact import safe_input
from ._tail import newest_jsonl, tail_newest

ROOT = Path.home() / ".claude" / "projects"


def _ms(ts):
    try:
        return int(datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp() * 1000)
    except (AttributeError, ValueError):
        return None


async def run(add):
    """Follow the newest Claude Code transcript under ``~/.claude/projects`` and emit events.

    For each assistant message: a ``transcript`` ``tool_use`` event per tool call (input redacted by
    :func:`bentham.redact.safe_input`) and one ``usage`` event with the token counts. Starts at the
    end of the file, so only new activity appears. The transcript's own timestamp is used for ``t``.

    Args:
        add: The coroutine that stores an event.
    """
    async def on_lines(lines, path):
        for o in lines or []:
            m = o.get("message")
            if o.get("type") != "assistant" or not isinstance(m, dict):
                continue
            t = _ms(o.get("timestamp"))
            for c in m.get("content") or []:
                if isinstance(c, dict) and c.get("type") == "tool_use":
                    inp = c.get("input") or {}
                    ev = {"src": "transcript", "kind": "tool_use", "tool_use_id": c.get("id"), "tool": c.get("name"), "input": safe_input(inp), "bg": bool(inp.get("run_in_background"))}
                    await add({**ev, "t": t} if t else ev)
            u = m.get("usage")
            if u:
                ev = {"src": "transcript", "kind": "usage", "model": m.get("model"), "in": u.get("input_tokens"), "out": u.get("output_tokens"), "cache_read": u.get("cache_read_input_tokens"), "cache_write": u.get("cache_creation_input_tokens")}
                await add({**ev, "t": t} if t else ev)

    await tail_newest(lambda: newest_jsonl(ROOT), on_lines)
