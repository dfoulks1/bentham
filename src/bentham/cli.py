"""bentham: one command to wire up and run the agent monitor.

    bentham enable [--port N] [--dry-run]   add the hooks and telemetry env to ~/.claude/settings.json
    bentham disable [--dry-run]             remove exactly what enable added, restore what it replaced
    bentham serve [--port N]                run the server in the foreground
    bentham start [--port N]                run the server in the background
    bentham stop | restart | status
    bentham logs [-n N] [-f]                show (and follow) recent events from the database
    bentham clear                           delete every stored event
    bentham import FILE                     load an old events.jsonl into the database
    bentham up | down                       enable+start / stop+disable

Restart Claude Code after enable or disable: hooks and env are read at session start.
"""
import argparse
import copy
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from .paths import agents_path, data_dir, db_path, hook_dir

PKG = Path(__file__).resolve().parent
HOOK = f"{shutil.which('python3') or 'python3'} {hook_dir() / 'hook.py'}"  # a stable copy: enable installs it, so a pruned uvx cache cannot break the hook
PIDFILE = data_dir() / "monitor.pid"
OUT = data_dir() / "monitor.out"
STATE = data_dir() / "enabled.json"  # what enable added or replaced, so disable can undo it exactly
AGENTS = agents_path()  # per-agent overrides, read live by the monitor (no restart)
DEFAULT_PORT = 7777
AGENT_HELP = {
    "kiro": "tails ~/.kiro/sessions/cli; watches kiro processes. Edit match names in agents.json if yours differ.",
    "gpt": "OpenAI-style API via the proxy: set OPENAI_BASE_URL=http://127.0.0.1:8788/v1 in the client. The ChatGPT web/desktop app cannot be hooked: only its processes and connections show.",
    "ollama": "proxy on 11435: set OLLAMA_HOST=127.0.0.1:11435 in the client (the real Ollama stays on 11434).",
    "lmstudio": "proxy on 1235: point the client at http://127.0.0.1:1235/v1 (LM Studio's own server stays on 1234).",
}
EVENTS = ("PreToolUse", "PostToolUse")


def env_block(port: int) -> dict:
    return {
        "CLAUDE_CODE_ENABLE_TELEMETRY": "1",
        "OTEL_LOGS_EXPORTER": "otlp",
        "OTEL_EXPORTER_OTLP_PROTOCOL": "http/json",
        "OTEL_EXPORTER_OTLP_ENDPOINT": f"http://127.0.0.1:{port}",
        "OTEL_LOGS_EXPORT_INTERVAL": "2000",
    }


def load(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text())
    except json.JSONDecodeError as e:
        sys.exit(f"{path} is not plain JSON ({e}). Nothing was changed.")
    if not isinstance(data, dict):
        sys.exit(f"{path} is not a JSON object. Nothing was changed.")
    return data


def save(path: Path, data: dict) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n")
    os.replace(tmp, path)


def ours(entry: dict) -> bool:
    # also matches the pre-package location, so enable replaces an old install instead of duplicating it
    return any(h.get("command") == HOOK or re.search(r"(claude-monitor/hook\.js|bentham/hook/hook\.(js|py))$", h.get("command", "")) for h in entry.get("hooks", []))


def install_hook() -> None:
    hook_dir().mkdir(parents=True, exist_ok=True, mode=0o700)
    for src in ("hook/hook.py", "redact.py", "paths.py"):  # all stdlib-only
        shutil.copy2(PKG / src, hook_dir() / Path(src).name)
    for stale in ("hook.js", "redact.js"):
        (hook_dir() / stale).unlink(missing_ok=True)


def enabled(settings: dict) -> bool:
    return all(any(ours(e) for e in settings.get("hooks", {}).get(ev, [])) for ev in EVENTS)


def apply_enable(settings: dict, port: int) -> tuple[dict, dict]:
    """Return (new settings, state to remember). Idempotent: our own entries are replaced, never duplicated."""
    new, state = copy.deepcopy(settings), {"port": port, "env": {}}
    hooks = new.setdefault("hooks", {})
    for ev in EVENTS:
        hooks[ev] = [e for e in hooks.get(ev, []) if not ours(e)] + [{"matcher": "", "hooks": [{"type": "command", "command": HOOK}]}]
    env = new.setdefault("env", {})
    prior = json.loads(STATE.read_text())["env"] if STATE.exists() else {}  # keep the first-seen originals across re-enables
    for k, v in env_block(port).items():
        state["env"][k] = prior[k] if k in prior else env.get(k)  # None means "was absent"
        env[k] = v
    return new, state


def apply_disable(settings: dict, state: dict) -> tuple[dict, list]:
    new, notes = copy.deepcopy(settings), []
    hooks = new.get("hooks", {})
    for ev in EVENTS:
        kept = [e for e in hooks.get(ev, []) if not ours(e)]
        if kept:
            hooks[ev] = kept
        else:
            hooks.pop(ev, None)
    if not hooks:
        new.pop("hooks", None)
    env = new.get("env", {})
    for k, v in env_block(state.get("port", DEFAULT_PORT)).items():
        if env.get(k) != v:
            notes.append(f"left {k} alone: it is no longer the value enable set")
            continue
        orig = state.get("env", {}).get(k)
        if orig is None:
            env.pop(k, None)
        else:
            env[k] = orig
    if not env:
        new.pop("env", None)
    return new, notes


def diff(a: dict, b: dict) -> str:
    import difflib
    x, y = (json.dumps(d, indent=2, sort_keys=True).splitlines() for d in (a, b))
    return "\n".join(difflib.unified_diff(x, y, "before", "after", lineterm="")) or "(no change)"


def chosen(a) -> list:
    picked = [n for n in ("claude", "kiro", "gpt", "ollama", "lmstudio") if getattr(a, n, False)]
    return picked or ["claude"]


def set_agent(name: str, on: bool, dry: bool) -> None:
    cfg = json.loads(AGENTS.read_text()) if AGENTS.exists() else {}
    cfg.setdefault(name, {})["enabled"] = on
    if dry:
        print(f"(dry run) {name}: enabled={on}")
        return
    AGENTS.write_text(json.dumps(cfg, indent=2) + "\n")
    print(f"{name}: {'enabled' if on else 'disabled'}. The monitor picks this up within seconds." + (f" {AGENT_HELP[name]}" if on and name in AGENT_HELP else ""))


def agent_enabled(name: str) -> bool:
    cfg = json.loads(AGENTS.read_text()) if AGENTS.exists() else {}
    return cfg.get(name, {}).get("enabled", name == "claude")


def cmd_enable(a) -> None:
    for n in chosen(a):
        if n != "claude":
            set_agent(n, True, a.dry_run)
    if "claude" not in chosen(a):
        return
    path = a.settings
    before = load(path)
    port = a.port or (json.loads(STATE.read_text()).get("port") if STATE.exists() else None) or DEFAULT_PORT
    after, state = apply_enable(before, port)
    if a.dry_run:
        print(diff(before, after))
        return
    if path.exists():
        bak = path.with_name(f"{path.name}.bak-bentham-{time.strftime('%Y%m%d-%H%M%S')}")
        shutil.copy2(path, bak)
        print(f"backup: {bak}")
    path.parent.mkdir(parents=True, exist_ok=True)
    install_hook()
    save(path, after)
    STATE.write_text(json.dumps(state, indent=2))
    os.chmod(STATE, 0o600)
    print(f"enabled in {path} (port {port}). Restart Claude Code to pick it up.")


def cmd_disable(a) -> None:
    for n in chosen(a):
        if n != "claude":
            set_agent(n, False, a.dry_run)
    if "claude" not in chosen(a):
        return
    path = a.settings
    before = load(path)
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    if not state and not enabled(before):
        print("not enabled. Nothing to do.")
        return
    after, notes = apply_disable(before, state)
    if a.dry_run:
        print(diff(before, after))
        return
    save(path, after)
    STATE.unlink(missing_ok=True)
    print(f"disabled in {path}. Restart Claude Code to pick it up.")
    for n in notes:
        print(" ", n)


def running_pid() -> int | None:
    if not PIDFILE.exists():
        return None
    try:
        pid = int(PIDFILE.read_text().split()[0])
        cmdline = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode()
    except (ValueError, OSError):
        PIDFILE.unlink(missing_ok=True)  # stale
        return None
    if "bentham" not in cmdline:  # pid reused by something else: never signal it
        PIDFILE.unlink(missing_ok=True)
        return None
    return pid


def saved_port() -> int:
    if PIDFILE.exists():
        parts = PIDFILE.read_text().split()
        if len(parts) > 1:
            return int(parts[1])
    return json.loads(STATE.read_text()).get("port", DEFAULT_PORT) if STATE.exists() else DEFAULT_PORT


def cmd_start(a) -> None:
    if (pid := running_pid()):
        print(f"already running (pid {pid}, port {saved_port()})")
        return
    port = a.port or (json.loads(STATE.read_text()).get("port") if STATE.exists() else None) or DEFAULT_PORT
    with open(OUT, "ab") as out:
        p = subprocess.Popen([sys.executable, "-m", "bentham", "serve", "--port", str(port)], env=os.environ, stdin=subprocess.DEVNULL, stdout=out, stderr=out, start_new_session=True)
    PIDFILE.write_text(f"{p.pid} {port}")
    time.sleep(0.8)
    if p.poll() is not None:
        PIDFILE.unlink(missing_ok=True)
        sys.exit(f"monitor exited at once. See {OUT}")
    print(f"started pid {p.pid}: http://127.0.0.1:{port}")
    if STATE.exists() and json.loads(STATE.read_text()).get("port") != port:
        print(f"warning: settings point telemetry at port {json.loads(STATE.read_text()).get('port')}. Run: bentham enable --port {port}")


def cmd_stop(_a=None) -> None:
    pid = running_pid()
    if not pid:
        print("not running")
        return
    os.kill(pid, signal.SIGTERM)
    for _ in range(30):
        time.sleep(0.1)
        if not Path(f"/proc/{pid}").exists():
            break
    else:
        sys.exit(f"pid {pid} did not exit after SIGTERM. Left it running.")
    PIDFILE.unlink(missing_ok=True)
    print(f"stopped pid {pid}")


def cmd_status(a) -> None:
    settings = load(a.settings)
    pid, port = running_pid(), saved_port()
    print(f"settings : {'ENABLED' if enabled(settings) else 'disabled'} ({a.settings})")
    print(f"monitor  : {f'running pid {pid}, http://127.0.0.1:{port}' if pid else 'stopped'}")
    if pid:
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/panels.json", timeout=2).read()
            print("http     : answering")
        except Exception as e:
            print(f"http     : NOT answering ({e})")
    for n in ("claude", "kiro", "gpt", "ollama", "lmstudio"):
        print(f"agent    : {n:9} {'ON ' if (enabled(settings) if n == 'claude' else agent_enabled(n)) else 'off'}")
    db = db_path()
    print(f"database : {db} ({db.stat().st_size if db.exists() else 0} bytes)")
    if enabled(settings) and not pid:
        print("note     : hooks are on but the monitor is stopped. Events queue in the spool and load when it starts.")


def _rows(limit: int, after: int = 0) -> list:
    import sqlite3
    con = sqlite3.connect(f"file:{db_path()}?mode=ro", uri=True)
    try:
        return con.execute("SELECT n, t, src, kind, tool, summary FROM events WHERE n > ? ORDER BY n DESC LIMIT ?", (after, limit)).fetchall()[::-1]
    finally:
        con.close()


def cmd_logs(a) -> None:
    if not db_path().exists():
        sys.exit("no database yet")
    last = 0
    for n, t, src, kind, tool, summary in _rows(a.n):
        print(f"#{n} {time.strftime('%H:%M:%S', time.localtime(t / 1000))} {src:10} {tool or kind or '':14} {summary[:120]}")
        last = n
    while a.follow:
        time.sleep(1)
        for n, t, src, kind, tool, summary in _rows(1000, last):
            print(f"#{n} {time.strftime('%H:%M:%S', time.localtime(t / 1000))} {src:10} {tool or kind or '':14} {summary[:120]}", flush=True)
            last = n


def cmd_clear(_a) -> None:
    import sqlite3
    con = sqlite3.connect(db_path())
    con.execute("DELETE FROM events")  # triggers keep the search index in step
    con.commit()
    con.close()
    print("events deleted (layout kept)")


def cmd_serve(a) -> None:
    import asyncio

    from hypercorn.asyncio import serve
    from hypercorn.config import Config

    from .app import create_app
    port = a.port or (json.loads(STATE.read_text()).get("port") if STATE.exists() else None) or DEFAULT_PORT
    cfg = Config()
    cfg.bind = [f"127.0.0.1:{port}"]
    print(f"bentham on http://127.0.0.1:{port}  (db: {db_path()})", flush=True)
    asyncio.run(serve(create_app(), cfg))


def cmd_import(a) -> None:
    import asyncio

    from .store import Store

    async def go():
        s = await Store().open()
        if await s.count():
            sys.exit("the database already has events. Run `bentham clear` first: imported ids are the file's line numbers.")
        n = await s.import_jsonl(a.file)
        await s.close()
        print(f"imported {n} events from {a.file}")

    asyncio.run(go())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--settings", type=Path, default=Path.home() / ".claude" / "settings.json", help="settings file to edit (default ~/.claude/settings.json)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("enable", cmd_enable), ("disable", cmd_disable), ("start", cmd_start), ("stop", cmd_stop), ("restart", None), ("status", cmd_status), ("logs", cmd_logs), ("clear", cmd_clear), ("serve", cmd_serve), ("import", cmd_import), ("up", None), ("down", None)):
        p = sub.add_parser(name)
        p.set_defaults(fn=fn)
        if name in ("enable", "start", "restart", "up", "serve"):
            p.add_argument("--port", type=int)
        if name in ("enable", "disable", "up", "down"):
            for ag in ("claude", "kiro", "gpt", "ollama", "lmstudio"):
                p.add_argument(f"--{ag}", action="store_true", help=f"{'enable/disable' if name != 'up' else 'enable'} watching {ag} (default: claude)")
            p.add_argument("--dry-run", action="store_true", help="show the settings.json diff and change nothing")
        if name == "logs":
            p.add_argument("-n", type=int, default=20)
            p.add_argument("-f", "--follow", action="store_true")
        if name == "import":
            p.add_argument("file", type=Path)
    a = ap.parse_args()
    if a.cmd == "restart":
        cmd_stop()
        cmd_start(a)
    elif a.cmd == "up":
        cmd_enable(a)
        if not a.dry_run:
            cmd_start(a)
    elif a.cmd == "down":
        if not a.dry_run and not any(getattr(a, n) for n in ("claude", "kiro", "gpt", "ollama", "lmstudio")):
            cmd_stop()  # no agent named: stop the monitor and unhook Claude. Naming agents only switches those off.
        cmd_disable(a)
    else:
        a.fn(a)

