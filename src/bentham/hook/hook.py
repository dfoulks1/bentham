#!/usr/bin/env python3
"""Claude Code hook: read the hook JSON on stdin, append one redacted line to the spool. Never blocks, never fails (exit 0).
Stdlib only and Python 3.8+, so it runs under any python3. `bentham enable` copies it, with redact.py and paths.py, to the data dir."""
import json
import os
import sys
import time

try:
    from paths import spool_path
    from redact import safe_input

    h = json.load(sys.stdin)
    kind = h.get("hook_event_name")
    ev = {"t": int(time.time() * 1000), "src": "hook", "kind": kind, "session": h.get("session_id"), "cwd": h.get("cwd"), "tool": h.get("tool_name"),
          "tool_use_id": h.get("tool_use_id"), "duration_ms": h.get("duration_ms"), "input": safe_input(h.get("tool_input"))}
    if kind == "PostToolUse":  # a failed call's tool_response is an error string; success is an object. The body is never logged.
        r = h.get("tool_response")
        ev["ok"] = isinstance(r, dict) and not (r.get("is_error") or r.get("error"))
    line = json.dumps({k: v for k, v in ev.items() if v is not None}) + "\n"
    fd = os.open(spool_path(), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.write(fd, line.encode())  # one write on an O_APPEND fd: concurrent hooks cannot interleave
    finally:
        os.close(fd)
except Exception:
    pass
sys.exit(0)
