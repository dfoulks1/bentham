"""Alert rules. Each event is checked as it is stored; a hit becomes an {src:"alert"} event whose `ref` is the trigger's id.
Add a rule by appending to RULES: (ev, ctx) -> list[{rule, severity, msg}] | None. Severities: high, medium, low, info."""
import asyncio
import json
import re
import time
from pathlib import Path

from .config import data_dir

HOME = str(Path.home())
SELF_DIRS = [str(Path(__file__).resolve().parent)]

SENSITIVE = [
    (r"\.vault\.ya?ml\b", "Ansible Vault file"), (r"\.eyaml\b", "eyaml secrets file"), (r"(^|[/\s])\.env(\.\w+)?(\s|$)", ".env file"),
    (r"[/~]\.ssh/", "SSH keys"), (r"[/~]\.gnupg\b|heyaml_keyring", "GPG keyring"), (r"[/~]\.aws/", "AWS credentials"),
    (r"(?i)(bao|vault|api|auth)[-_.]?token|\.token\b|credentials(\.json)?\b|id_(rsa|ed25519)\b", "token or credential file"),
]
COMMANDS = [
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


def new_ctx() -> dict:
    """Create the per-run context the rules share: a set of tool-call ids already examined, so a call seen by both the hook and the transcript is alerted once."""
    return {"seen": set()}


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
