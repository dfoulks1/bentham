"""Strip anything that could be a secret before it reaches the database or the page."""
import re

PATTERNS = [re.compile(r"(--?token[= ]+)\S+", re.I), re.compile(r"\bs\.[A-Za-z0-9]{20,}\b"), re.compile(r"\bENC\[[^\]]*\]?"), re.compile(r"(password|secret|api[_-]?key|token)=\S+", re.I)]
# Tool inputs: keep what says WHAT was touched, drop bodies.
BODY_KEYS = {"content", "new_string", "old_string", "new_source", "edits", "newStr", "oldStr", "body", "contextSummary", "taskResult"}


def redact(s) -> str:
    """Replace anything that looks like a secret in a string.

    Patterns: the argument after ``--token``, tokens starting ``s.`` with 20 or more characters,
    ``ENC[...]`` blobs, and ``password=``, ``secret=``, ``api_key=`` or ``token=`` values. The result is
    cut to 400 characters.

    Args:
        s: Any value; it is converted with ``str()`` first.

    Returns:
        The redacted, truncated string. A match with a leading label (``--token abc``) keeps the label
        and becomes ``--token [REDACTED]``.

    Example:
        >>> redact("curl --token abc123 x")
        'curl --token [REDACTED] x'
    """
    out = str(s)
    for pat in PATTERNS:
        out = pat.sub(lambda m: (m.group(1) + "[REDACTED]") if pat.groups else "[REDACTED]", out)
    return out[:400]


def safe_input(inp) -> dict:
    """Make a tool's input safe to store: drop bodies, redact strings.

    Keeps what says *what was touched* (``file_path``, ``command``, ``pattern``) and drops what is
    content (``content``, ``new_string``, ``old_string``, ``edits`` and similar, see ``BODY_KEYS``), so
    a file the agent writes is recorded by path, not by text.

    Args:
        inp: The tool input dict, or ``None``.

    Returns:
        A new dict without body keys, string values passed through :func:`redact`.
    """
    return {k: redact(v) if isinstance(v, str) else v for k, v in (inp or {}).items() if k not in BODY_KEYS}
