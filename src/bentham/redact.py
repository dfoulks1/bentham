"""Strip anything that could be a secret before it reaches the database or the page. hook/redact.js is the Node twin: keep them in step (tests/test_redact.py checks both)."""
import re

PATTERNS = [re.compile(r"(--?token[= ]+)\S+", re.I), re.compile(r"\bs\.[A-Za-z0-9]{20,}\b"), re.compile(r"\bENC\[[^\]]*\]?"), re.compile(r"(password|secret|api[_-]?key|token)=\S+", re.I)]
# Tool inputs: keep what says WHAT was touched, drop bodies.
BODY_KEYS = {"content", "new_string", "old_string", "new_source", "edits", "newStr", "oldStr", "body", "contextSummary", "taskResult"}


def redact(s) -> str:
    out = str(s)
    for pat in PATTERNS:
        out = pat.sub(lambda m: (m.group(1) + "[REDACTED]") if pat.groups else "[REDACTED]", out)
    return out[:400]


def safe_input(inp) -> dict:
    return {k: redact(v) if isinstance(v, str) else v for k, v in (inp or {}).items() if k not in BODY_KEYS}
