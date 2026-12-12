"""Kiro CLI: tail the newest session under ~/.kiro/sessions/cli/*.jsonl (live only).
Lines look like {kind: Prompt|AssistantMessage|ToolResults, data:{content:[{kind:'toolUse'|'toolResult'|'text', data}]}}.
Kiro tool names are mapped to Claude's so the rules apply; the original stays in `tool_raw`."""
import json
from pathlib import Path

from .. import agents
from ..redact import redact, safe_input
from ._tail import newest_jsonl, tail_newest

MAP = {"shell": "Bash", "execute_bash": "Bash", "read": "Read", "fs_read": "Read", "write": "Write", "fs_write": "Write", "grep": "Grep", "glob": "Glob", "web_fetch": "WebFetch", "web_search": "WebSearch"}


def _cwd(jsonl: Path):
    try:
        return json.loads(jsonl.with_suffix(".json").read_text()).get("cwd")
    except (OSError, ValueError):
        return None


async def run(add):
    """Follow the newest Kiro CLI session file and emit ``tool_use`` and ``tool_result`` events.

    Active only while the ``kiro`` agent is enabled in ``agents.json``. Kiro's tool names are mapped
    to Claude's (``shell`` becomes ``Bash`` and so on) so the alert rules apply; the original is kept in
    ``tool_raw`` and the model's stated reason in ``purpose``. The session's working directory is read
    from the sibling ``.json`` file.

    Args:
        add: The coroutine that stores an event.
    """
    cwd = None

    def find():
        a = agents.load().get("kiro")
        return newest_jsonl(Path(a["sessions"]), depth=1) if a and a.get("enabled") else None

    async def on_lines(lines, path):
        nonlocal cwd
        if lines is None:
            cwd = _cwd(Path(path))
            return
        for o in lines:
            for c in ((o.get("data") or {}).get("content") or []):
                d = c.get("data") or {}
                if c.get("kind") == "toolUse":
                    inp = dict(d.get("input")) if isinstance(d.get("input"), dict) else {}
                    purpose = inp.pop("__tool_use_purpose", None)  # the model's own stated reason: shown in the report
                    if inp.get("path") and not inp.get("file_path"):
                        inp["file_path"] = inp["path"]
                    await add({"src": "transcript", "agent": "kiro", "kind": "tool_use", "tool": MAP.get(d.get("name"), d.get("name")), "tool_raw": d.get("name"), "tool_use_id": d.get("toolUseId"), "cwd": cwd, "purpose": redact(purpose) if purpose else None, "input": safe_input(inp)})
                elif c.get("kind") == "toolResult":
                    await add({"src": "transcript", "agent": "kiro", "kind": "tool_result", "tool_use_id": d.get("toolUseId"), "ok": d.get("status") == "success"})

    await tail_newest(find, on_lines)
