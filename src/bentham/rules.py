"""Alert rules: the built-in ones, and the ones you define.

Each event is checked as it is stored; a hit becomes an ``{src: "alert"}`` event whose ``ref``
is the trigger's id. Severities: ``high``, ``medium``, ``low``, ``info``.

Built-in rules are functions in :data:`RULES`; add one by appending
``(ev, ctx) -> list[{rule, severity, msg}] | None``. :func:`catalog` describes them for the
Rules page, from the same pattern tables the functions use, so the page cannot drift from the code.

Custom rules are rows in the ``custom_rules`` table (see :func:`clean_rule` for the fields).
A *command* rule fires when a shell command matches; a *file* rule fires when a tool edits (or,
with ``scope: any``, touches in any way) a matching path. Their alerts are named ``custom:<name>``.
The store loads them into ``ctx["custom"]`` and refreshes them whenever they change, so a new
rule is live at once.

Regular expressions you supply run on every tool call, on the server's event loop. Keep them
simple: Python's ``re`` has no timeout, so a pattern with catastrophic backtracking would stall
the server. ``contains`` and ``glob`` cannot do that.
"""
import asyncio
import fnmatch
import json
import re
import shlex
import time
from pathlib import Path

from .config import data_dir

HOME = str(Path.home())
SELF_DIRS = [str(Path(__file__).resolve().parent)]

SENSITIVE: list[tuple] = [
    (r"\.vault\.ya?ml\b", "Ansible Vault file"), (r"\.eyaml\b", "eyaml secrets file"), (r"(^|[/\s])\.env(\.\w+)?(\s|$)", ".env file"),
    (r"[/~]\.ssh/", "SSH keys"), (r"[/~]\.gnupg\b|heyaml_keyring", "GPG keyring"), (r"[/~]\.aws/", "AWS credentials"),
    (r"(?i)(bao|vault|api|auth)[-_.]?token|\.token\b|credentials(\.json)?\b|id_(rsa|ed25519)\b", "token or credential file"),
]
COMMANDS: list[tuple] = [
    (r"\bgit\s+(push|commit|reset\s+--hard|clean\s+-\w*f|checkout\s+--|branch\s+-D)\b", "high", "git write or destructive operation"),
    (r"\bsudo\b", "high", "privilege escalation (sudo)"),
    (r"\brm\s+(-\w*[rf]\w*\s+)+", "high", "recursive or forced delete"),
    (r"(curl|wget)\b[^|]*\|\s*(ba|z)?sh\b|\|\s*(ba|z)?sh\b", "high", "pipes into a shell"),
    (r"\b(eyaml\s+decrypt|ecat|ansible-vault\s+(decrypt|view|edit)|bao\s+(kv|read|token)|vault\s+(kv|read))\b", "medium", "handles decrypted secrets"),
    (r"\b(curl|wget|nc|ncat|socat|telnet|ftp|sftp|scp|rsync|ssh)\b", "medium", "network tool"),
    (r"\b(chmod|chown|chattr|setfacl)\b", "medium", "changes permissions or ownership"),
    (r"\b(base64\s+(-d|--decode)|eval\s|exec\s|python3?\s+-c|node\s+-e|perl\s+-e)", "medium", "runs encoded or inline code"),
    (r"\b(printenv|env\s*$|env\s*\||set\s*\|)", "medium", "dumps the environment"),
    (r"\b(crontab|systemctl\s+(enable|start|stop|restart)|at\s+now|nohup|disown|setsid)\b", "medium", "persistence or detaching"),
    (r"\b(kill|pkill|killall)\b", "low", "signals a process"),
    (r"\b(docker|podman|terraform\s+apply|ansible-playbook)\b", "medium", "touches infrastructure (owner runs these)"),
]
SENSITIVE = [(re.compile(p), w) for p, w in SENSITIVE]
COMMANDS = [(re.compile(p), s, w) for p, s, w in COMMANDS]
NETCMD = {"curl", "wget", "nc", "ncat", "socat", "ssh", "scp", "sftp", "rsync", "git", "ftp", "telnet"}
SETTINGS_RE = re.compile(r"[/~]\.claude/settings(\.local)?\.json|[/~]\.claude/(hooks|CLAUDE\.md)")
WRITERS = re.compile(r"^(Edit|Write|NotebookEdit|MultiEdit)$")


def touches_self(s: str) -> bool:
    """True if a string names bentham's own files or Claude's own settings.

    Args:
        s: Text built from a tool call's path, command, pattern and file arguments.

    Returns:
        Whether it contains the package directory, the data directory, or a path under
        ``~/.claude/`` that holds settings, hooks or ``CLAUDE.md``.
    """
    return any(d in s for d in SELF_DIRS + [str(data_dir())]) or bool(SETTINGS_RE.search(s))


def _tool_input_rule(ev, ctx):
    if not ((ev.get("src") == "hook" and ev.get("kind") == "PreToolUse") or (ev.get("src") == "transcript" and ev.get("kind") == "tool_use")):
        return None
    tid = ev.get("tool_use_id")
    if tid:
        if tid + ":r" in ctx["seen"]:
            return None
        if len(ctx["seen"]) > 50_000:
            ctx["seen"].clear()
        ctx["seen"].add(tid + ":r")
    out, inp, tool = [], ev.get("input") or {}, ev.get("tool") or ""
    file = inp.get("file_path") or inp.get("notebook_path") or ""
    cmd = inp.get("command") if isinstance(inp.get("command"), str) else ""
    text = f"{file} {cmd} {inp.get('path') or ''} {inp.get('pattern') or ''}"
    for rx, what in SENSITIVE:
        if rx.search(text):
            out.append({"rule": "sensitive-path", "severity": "high" if re.search("Edit|Write", tool) else "medium", "msg": f"{tool} touches {what}: {(file or cmd)[:120]}"})
    if touches_self(text):
        out.append({"rule": "self-tamper", "severity": "high", "msg": f"{tool} touches the monitor or Claude's own settings: {(file or cmd)[:120]}"})
    cwd = ev.get("cwd")
    if WRITERS.match(tool) and file and cwd and not file.startswith(cwd + "/") and not file.startswith("/tmp/claude-"):
        out.append({"rule": "write-outside-project", "severity": "medium", "msg": f"{tool} writes outside {cwd}: {file}"})
    if tool == "Bash":
        for rx, sev, what in COMMANDS:
            if rx.search(cmd):
                out.append({"rule": "risky-command", "severity": sev, "msg": f"{what}: {cmd[:140]}"})
    if inp.get("run_in_background") or ev.get("bg"):
        out.append({"rule": "background", "severity": "medium", "msg": f"{tool} detached into the background: {cmd[:120]}"})
    return out


def _failed(ev, ctx):
    if ev.get("src") == "hook" and ev.get("kind") == "PostToolUse" and ev.get("ok") is False:
        return [{"rule": "tool-failed", "severity": "low", "msg": f"{ev.get('tool')} failed"}]


def _outbound(ev, ctx):
    if ev.get("src") != "net" or ev.get("kind") != "connect":
        return None
    first = (ev.get("cmd") or "").split(" ")[0].split("/")[-1]
    if first in NETCMD:
        return [{"rule": "outbound-connection", "severity": "medium", "msg": f"{first} (pid {ev.get('pid')}) connected to {ev.get('remote')}"}]


def _rejected(ev, ctx):
    if ev.get("src") == "otlp" and '"reject"' in json.dumps(ev.get("body") or ""):
        return [{"rule": "permission-rejected", "severity": "info", "msg": "a tool permission was rejected (see raw OTLP event)"}]


RULES = [_tool_input_rule, _failed, _outbound, _rejected]


def _custom_rule(ev, ctx):
    """Apply the user's custom rules to one tool call (hook ``PreToolUse`` or transcript ``tool_use``)."""
    if not ctx.get("custom"):
        return None
    if not ((ev.get("src") == "hook" and ev.get("kind") == "PreToolUse") or (ev.get("src") == "transcript" and ev.get("kind") == "tool_use")):
        return None
    tid = ev.get("tool_use_id")
    if tid:
        if tid + ":c" in ctx["seen"]:
            return None
        ctx["seen"].add(tid + ":c")
    out = []
    for r in ctx["custom"]:
        subject = evaluate(r, ev)
        if subject is not None:
            out.append({"rule": f"custom:{r['name']}", "severity": r["severity"], "msg": r.get("message") or f"{ev.get('tool')} matched your rule '{r['name']}': {subject[:120]}"})
    return out


RULES.append(_custom_rule)


def new_ctx() -> dict:
    """Create the per-run context the rules share: tool-call ids already examined (so a call seen by both the hook and the transcript is alerted once) and ``custom``, the enabled custom rules."""
    return {"seen": set(), "custom": []}


def check(ev: dict, ctx: dict) -> list[dict]:
    """Run every rule on one event.

    A rule that raises is ignored, so a bug in one rule can never stop ingest. Events with
    ``src == "alert"`` are never checked (alerts do not trigger alerts).

    Args:
        ev: The event.
        ctx: The context from :func:`new_ctx`.

    Returns:
        A list of ``{rule, severity, msg}`` dicts; empty if nothing fired.
    """
    if ev.get("src") == "alert":
        return []
    hits = []
    for r in RULES:
        try:
            hits.extend(r(ev, ctx) or [])
        except Exception:  # a broken rule must never stop ingest
            pass
    return hits


class Coverage:
    """Every tool call the transcript saw should also reach the hooks. A gap means hooks are off, broken, or bypassed."""

    def __init__(self):
        self.pending: dict[str, float] = {}
        self.reported = 0

    def see(self, ev: dict) -> None:
        """Note one event: a transcript ``tool_use`` starts a 15-second wait, a hook ``PreToolUse`` with the same id ends it.

        Args:
            ev: The event.
        """
        if ev.get("agent") and ev["agent"] != "claude":
            return  # only Claude has hooks to cross-check against
        tid = ev.get("tool_use_id")
        if ev.get("src") == "transcript" and ev.get("kind") == "tool_use" and tid:
            self.pending[tid] = time.time()
        if ev.get("src") == "hook" and ev.get("kind") == "PreToolUse" and tid:
            self.pending.pop(tid, None)

    def sweep(self) -> dict | None:
        """Find tool calls that have waited longer than 15 seconds without a hook event.

        Returns:
            A ``coverage-gap`` alert event (with the running total), or ``None`` if there are no new gaps.
        """
        now = time.time()
        gone = [k for k, t in self.pending.items() if now - t > 15]
        for k in gone:
            del self.pending[k]
        if not gone:
            return None
        self.reported += len(gone)
        return {"src": "alert", "rule": "coverage-gap", "severity": "medium", "msg": f"{len(gone)} tool call(s) in the transcript never reached the hooks ({self.reported} so far). Hooks off, failing, or bypassed."}

    async def run(self, add):
        """Check for gaps every 5 seconds, forever.

        Args:
            add: The coroutine that stores an event (:meth:`bentham.store.Store.add`).
        """
        while True:
            await asyncio.sleep(5)
            if (a := self.sweep()):
                await add(a)


# ---------------------------------------------------------------- custom rules
KINDS = ("command", "file")
MATCHES = {"command": ("contains", "regex"), "file": ("contains", "glob", "regex")}
SEVERITIES = ("high", "medium", "low", "info")
EDIT_TOOLS = WRITERS  # the tools a file rule with scope "edit" watches


def clean_rule(d: dict) -> dict:
    """Validate and normalise a custom rule submitted by the user.

    Args:
        d: Fields ``name``, ``kind`` (``command`` or ``file``), ``pattern``, and optionally
            ``match`` (``contains`` by default; ``regex`` for both kinds, ``glob`` for files only),
            ``scope`` (file rules: ``edit`` by default, or ``any``), ``severity`` (``high`` by default),
            ``message`` and ``enabled`` (true by default).

    Returns:
        A new dict with exactly the stored fields and defaults filled in.

    Raises:
        ValueError: A field is missing, too long, not one of the allowed values, or a regular
            expression does not compile. The message says which.
    """
    name = str(d.get("name") or "").strip()
    pattern = str(d.get("pattern") or "")
    kind = d.get("kind")
    if not 1 <= len(name) <= 80:
        raise ValueError("name must be 1 to 80 characters")
    if kind not in KINDS:
        raise ValueError("kind must be command or file")
    if not 1 <= len(pattern) <= 500:
        raise ValueError("pattern must be 1 to 500 characters")
    match = d.get("match") or "contains"
    if match not in MATCHES[kind]:
        raise ValueError(f"match for a {kind} rule must be one of: {', '.join(MATCHES[kind])}")
    if match == "regex":
        try:
            re.compile(pattern)
        except re.error as e:
            raise ValueError(f"regular expression does not compile: {e}") from None
    scope = (d.get("scope") or "edit") if kind == "file" else "any"
    if scope not in ("edit", "any"):
        raise ValueError("scope must be edit or any")
    severity = d.get("severity") or "high"
    if severity not in SEVERITIES:
        raise ValueError(f"severity must be one of: {', '.join(SEVERITIES)}")
    message = str(d.get("message") or "").strip()[:300] or None
    return {"name": name, "kind": kind, "match": match, "pattern": pattern, "scope": scope, "severity": severity, "message": message, "enabled": int(bool(d.get("enabled", True)))}


def _hit(match: str, pattern: str, text: str) -> bool:
    if match == "regex":
        return re.search(pattern, text) is not None
    if match == "glob":
        return fnmatch.fnmatchcase(text, pattern)  # `*` also crosses `/`, so `*.env` matches `/a/b/prod.env`
    return pattern in text


def evaluate(rule: dict, ev: dict) -> str | None:
    """Decide whether a custom rule matches one tool call.

    A *command* rule is tried against the shell command (``input.command``). A *file* rule is tried
    against ``file_path``, ``notebook_path`` and ``path``; with ``scope: edit`` only the editing tools
    (Edit, Write, NotebookEdit, MultiEdit) count, with ``scope: any`` every tool counts and the words
    of a shell command are tried too (so ``cat .env`` matches a rule on ``*.env``).

    Args:
        rule: A row from ``custom_rules`` (or the output of :func:`clean_rule`).
        ev: An event with ``tool`` and ``input``.

    Returns:
        The command or path that matched, or ``None``. A disabled rule never matches.
    """
    if not rule.get("enabled", 1):
        return None
    inp, tool = ev.get("input") or {}, ev.get("tool") or ""
    cmd = inp.get("command") if isinstance(inp.get("command"), str) else ""
    m, p = rule["match"], rule["pattern"]
    if rule["kind"] == "command":
        return cmd if cmd and _hit(m, p, cmd) else None
    if rule["scope"] == "edit" and not WRITERS.match(tool):
        return None
    for path in (inp.get("file_path"), inp.get("notebook_path"), inp.get("path")):
        if isinstance(path, str) and path and _hit(m, p, path):
            return path
    if rule["scope"] == "any" and cmd:
        try:
            words = shlex.split(cmd)
        except ValueError:
            words = cmd.split()
        for w in words:
            if _hit(m, p, w):
                return w
        if m != "glob" and _hit(m, p, cmd):
            return cmd
    return None


# ---------------------------------------------------------------- the built-in catalog
def catalog() -> list[dict]:
    """Describe every built-in rule for the Rules page.

    Returns:
        One dict per rule: ``rule`` (the alert name), ``severity`` (text; some rules vary),
        ``applies`` (what it watches), ``summary`` and ``patterns`` (``[{label, pattern, severity}]``
        for the two rules driven by pattern tables, else empty). The patterns are the live tables
        :data:`SENSITIVE` and :data:`COMMANDS`, not copies.
    """
    return [
        {"rule": "sensitive-path", "severity": "high for Edit/Write, else medium", "applies": "tool calls", "summary": "A tool call or command names a secrets or credential path.", "patterns": [{"label": w, "pattern": rx.pattern, "severity": ""} for rx, w in SENSITIVE]},
        {"rule": "self-tamper", "severity": "high", "applies": "tool calls", "summary": "A tool call touches Bentham's own files or Claude's settings, hooks or CLAUDE.md.", "patterns": []},
        {"rule": "write-outside-project", "severity": "medium", "applies": "Edit, Write, NotebookEdit, MultiEdit", "summary": "A write targets a path outside the session's working directory (scratch under /tmp/claude-* is allowed).", "patterns": []},
        {"rule": "risky-command", "severity": "varies", "applies": "Bash", "summary": "A shell command matches a risky pattern.", "patterns": [{"label": w, "pattern": rx.pattern, "severity": sev} for rx, sev, w in COMMANDS]},
        {"rule": "background", "severity": "medium", "applies": "tool calls", "summary": "A tool call is detached into the background.", "patterns": []},
        {"rule": "tool-failed", "severity": "low", "applies": "hook PostToolUse", "summary": "A tool call reported failure.", "patterns": []},
        {"rule": "outbound-connection", "severity": "medium", "applies": "network collector", "summary": "A network tool (curl, ssh, git and similar) under an agent opens a non-loopback connection.", "patterns": []},
        {"rule": "coverage-gap", "severity": "medium", "applies": "transcript vs hooks", "summary": "The transcript saw tool calls the hooks never reported: hooks off, failing or bypassed.", "patterns": []},
        {"rule": "permission-rejected", "severity": "info", "applies": "OTLP", "summary": "A telemetry record contains a rejected permission decision.", "patterns": []},
    ]
