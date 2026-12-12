"""bentham: one command to wire up and run the agent monitor.

    bentham enable [--port N] [--dry-run]   add the hooks and telemetry env to ~/.claude/settings.json
    bentham disable [--dry-run]             remove exactly what enable added, restore what it replaced
    bentham serve [--port N]                run the server in the foreground
    bentham start [--port N]                run the server in the background
    bentham stop | restart | status
    bentham logs [-n N] [-f]                show (and follow) recent events from the database
    bentham clear                           delete every stored event
    bentham import FILE                     load an old events.jsonl into the database
    bentham setup                           print the effective configuration as a TOML template
    bentham check                           send a test event through the hook and confirm it reaches the database
    bentham up | down                       enable+start / stop+disable
    bentham --docs [SECTION|list]           print the documentation

Global flags (before or after the command):
    --db PATH        SQLite database file
    --config FILE    optional TOML config file (see `bentham setup`)

Precedence: flag > environment variable > config file > default.
Restart Claude Code after enable or disable: hooks and env are read at session start.
"""
import argparse
import copy
import json
import os
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import time
import traceback
import urllib.request
from pathlib import Path

from . import config
from .config import agents_path, data_dir, db_path, hook_dir

PKG = Path(__file__).resolve().parent
DEFAULT_PORT = config.BY_KEY["server.port"].default
AGENT_HELP = {
    "kiro": "tails ~/.kiro/sessions/cli; watches kiro processes. Edit match names in agents.json if yours differ.",
    "gpt": "OpenAI-style API via the proxy: set OPENAI_BASE_URL=http://127.0.0.1:8788/v1 in the client. The ChatGPT web/desktop app cannot be hooked: only its processes and connections show.",
    "ollama": "proxy on 11435: set OLLAMA_HOST=127.0.0.1:11435 in the client (the real Ollama stays on 11434).",
    "lmstudio": "proxy on 1235: point the client at http://127.0.0.1:1235/v1 (LM Studio's own server stays on 1234).",
}
EVENTS = ("PreToolUse", "PostToolUse")


def pidfile() -> Path:
    """The pid file written by ``start`` (``<home>/monitor.pid``): ``<pid> <port>``."""
    return data_dir() / "monitor.pid"


def out_file() -> Path:
    """Where the background server's stdout and stderr go (``<home>/monitor.out``)."""
    return data_dir() / "monitor.out"


def state_file() -> Path:
    """What ``enable`` added or replaced in settings.json, so ``disable`` can undo it exactly."""
    return data_dir() / "enabled.json"


def effective_port() -> int:
    """The port to serve on or point telemetry at.

    A flag, environment variable or config-file value wins. Otherwise the port saved by
    the last ``enable`` is used, so ``enable`` and ``start`` agree without repeating
    ``--port``. Otherwise the default, 7777.
    """
    val, src = config.resolve()["server.port"]
    if src != "default":
        return val
    st = state_file()
    return json.loads(st.read_text()).get("port", val) if st.exists() else val


def hook_command() -> str:
    """The shell command ``enable`` puts in settings.json for the Claude hook.

    It runs the installed copy of ``hook.py`` under the system ``python3``. When the
    spool path in effect is not the hook's own default (``~/.local/share/bentham/spool.jsonl``),
    the command is prefixed with ``BENTHAM_SPOOL=<path>``: the hook runs inside Claude Code's
    environment and cannot read this program's config file, so the path travels in the command.
    """
    default = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "bentham" / "spool.jsonl"
    spool = config.spool_path()
    env = f"BENTHAM_SPOOL={shlex.quote(str(spool))} " if spool != default else ""
    return f"{env}{shutil.which('python3') or 'python3'} {shlex.quote(str(hook_dir() / 'hook.py'))}"


def env_block(port: int) -> dict:
    """The telemetry environment variables ``enable`` puts in settings.json.

    Args:
        port: The server port the OTLP exporter should post to.

    Returns:
        ``{variable: value}`` for ``CLAUDE_CODE_ENABLE_TELEMETRY`` and the ``OTEL_*`` settings.
    """
    return {
        "CLAUDE_CODE_ENABLE_TELEMETRY": "1",
        "OTEL_LOGS_EXPORTER": "otlp",
        "OTEL_EXPORTER_OTLP_PROTOCOL": "http/json",
        "OTEL_EXPORTER_OTLP_ENDPOINT": f"http://127.0.0.1:{port}",
        "OTEL_LOGS_EXPORT_INTERVAL": "2000",
    }


def load(path: Path) -> dict:
    """Read a settings file as a JSON object.

    Args:
        path: The file; missing means an empty object.

    Returns:
        The parsed dict.

    Raises:
        SystemExit: The file is not plain JSON or not an object. Nothing is changed.
    """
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
    """Write a settings file atomically (temporary file, then rename) as 2-space JSON.

    Args:
        path: The file to replace.
        data: The settings object.
    """
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n")
    os.replace(tmp, path)


def ours(entry: dict) -> bool:
    """True if a settings.json hook entry is one bentham installed (this install, or a pre-rename claude-monitor one)."""
    for h in entry.get("hooks", []):
        cmd = h.get("command", "")
        if str(hook_dir() / "hook.py") in cmd or re.search(r"(claude-monitor/hook\.js|bentham/hook/hook\.(js|py))'?$", cmd):
            return True
    return False


def install_hook() -> None:
    """Copy the hook (``hook.py``, ``redact.py``, ``paths.py``) into ``<home>/hook/`` and remove any stale JavaScript copy.

    All three files are standard library only, so the hook runs under the system ``python3``.
    """
    hook_dir().mkdir(parents=True, exist_ok=True, mode=0o700)
    for src in ("hook/hook.py", "redact.py", "paths.py"):  # all stdlib-only
        shutil.copy2(PKG / src, hook_dir() / Path(src).name)
    for stale in ("hook.js", "redact.js"):
        (hook_dir() / stale).unlink(missing_ok=True)


def enabled(settings: dict) -> bool:
    """True if the settings already carry bentham's hook on every hooked event.

    Args:
        settings: The parsed settings.json.
    """
    return all(any(ours(e) for e in settings.get("hooks", {}).get(ev, [])) for ev in EVENTS)


def apply_enable(settings: dict, port: int) -> tuple[dict, dict]:
    """Return (new settings, state to remember). Idempotent: our own entries are replaced, never duplicated."""
    new = copy.deepcopy(settings)
    state: dict = {"port": port, "env": {}}
    hooks = new.setdefault("hooks", {})
    for ev in EVENTS:
        hooks[ev] = [e for e in hooks.get(ev, []) if not ours(e)] + [{"matcher": "", "hooks": [{"type": "command", "command": hook_command()}]}]
    env = new.setdefault("env", {})
    prior = json.loads(state_file().read_text())["env"] if state_file().exists() else {}  # keep the first-seen originals across re-enables
    for k, v in env_block(port).items():
        state["env"][k] = prior[k] if k in prior else env.get(k)  # None means "was absent"
        env[k] = v
    return new, state


def apply_disable(settings: dict, state: dict) -> tuple[dict, list]:
    """Remove bentham's entries from a settings object and restore what ``enable`` replaced.

    Hook entries that are ours are removed; other hooks stay. An environment variable is restored
    to its saved original (or removed if it was absent), unless someone changed it since: then it is
    left alone and a note is returned.

    Args:
        settings: The parsed settings.json.
        state: What ``enable`` saved (``enabled.json``).

    Returns:
        ``(new settings, notes)``.
    """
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
    """A unified diff of two settings objects, for ``--dry-run``.

    Returns:
        The diff text, or ``(no change)``.
    """
    import difflib
    x, y = (json.dumps(d, indent=2, sort_keys=True).splitlines() for d in (a, b))
    return "\n".join(difflib.unified_diff(x, y, "before", "after", lineterm="")) or "(no change)"


def chosen(a) -> list:
    """The agents named by the command-line flags; Claude if none.

    Args:
        a: The parsed arguments.

    Returns:
        A list of agent names.
    """
    picked = [n for n in ("claude", "kiro", "gpt", "ollama", "lmstudio") if getattr(a, n, False)]
    return picked or ["claude"]


def set_agent(name: str, on: bool, dry: bool) -> None:
    """Switch an agent on or off in ``agents.json``.

    Args:
        name: The agent name.
        on: Desired state.
        dry: Print what would happen and change nothing.
    """
    cfg = json.loads(agents_path().read_text()) if agents_path().exists() else {}
    cfg.setdefault(name, {})["enabled"] = on
    if dry:
        print(f"(dry run) {name}: enabled={on}")
        return
    agents_path().write_text(json.dumps(cfg, indent=2) + "\n")
    print(f"{name}: {'enabled' if on else 'disabled'}. The monitor picks this up within seconds." + (f" {AGENT_HELP[name]}" if on and name in AGENT_HELP else ""))


def agent_enabled(name: str) -> bool:
    """Whether an agent is switched on in ``agents.json`` (Claude is on by default).

    Args:
        name: The agent name.
    """
    cfg = json.loads(agents_path().read_text()) if agents_path().exists() else {}
    return cfg.get(name, {}).get("enabled", name == "claude")


def cmd_enable(a) -> None:
    """``bentham enable``: add the hook and telemetry settings.

    Names other than Claude only change ``agents.json``. For Claude: back up ``settings.json`` to a
    timestamped file, install the hook, write the entries (replacing an earlier bentham or
    claude-monitor entry, never duplicating) and save what was replaced in ``enabled.json``.

    Args:
        a: The parsed arguments (``port``, ``dry_run``, agent flags, ``settings``).
    """
    for n in chosen(a):
        if n != "claude":
            set_agent(n, True, a.dry_run)
    if "claude" not in chosen(a):
        return
    path = a.settings
    before = load(path)
    port = effective_port()
    after, state = apply_enable(before, port)
    if a.dry_run:
        print(diff(before, after))
        return
    if before == after and state_file().exists():
        install_hook()  # refresh the copied hook files, nothing else to do
        print(f"already enabled in {path} (port {port}).")
        return
    if path.exists():
        bak = path.with_name(f"{path.name}.bak-bentham-{time.strftime('%Y%m%d-%H%M%S')}")
        shutil.copy2(path, bak)
        print(f"backup: {bak}")
    path.parent.mkdir(parents=True, exist_ok=True)
    install_hook()
    save(path, after)
    state_file().write_text(json.dumps(state, indent=2))
    os.chmod(state_file(), 0o600)
    print(f"enabled in {path} (port {port}). Restart Claude Code to pick it up.")


def cmd_disable(a) -> None:
    """``bentham disable``: undo :func:`cmd_enable`.

    Args:
        a: The parsed arguments.
    """
    for n in chosen(a):
        if n != "claude":
            set_agent(n, False, a.dry_run)
    if "claude" not in chosen(a):
        return
    path = a.settings
    before = load(path)
    state = json.loads(state_file().read_text()) if state_file().exists() else {}
    if not state and not enabled(before):
        print("not enabled. Nothing to do.")
        return
    after, notes = apply_disable(before, state)
    if a.dry_run:
        print(diff(before, after))
        return
    save(path, after)
    state_file().unlink(missing_ok=True)
    print(f"disabled in {path}. Restart Claude Code to pick it up.")
    for n in notes:
        print(" ", n)


def running_pid() -> int | None:
    """The pid of the background server, if it is really running.

    Checks ``/proc/<pid>/cmdline`` for ``bentham`` so a reused pid is never signalled. A stale pid file is deleted.

    Returns:
        The pid, or ``None``.
    """
    if not pidfile().exists():
        return None
    try:
        pid = int(pidfile().read_text().split()[0])
        cmdline = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode()
    except (ValueError, OSError):
        pidfile().unlink(missing_ok=True)  # stale
        return None
    if "bentham" not in cmdline:  # pid reused by something else: never signal it
        pidfile().unlink(missing_ok=True)
        return None
    return pid


def saved_port() -> int:
    """The port the background server was started on (from the pid file), else :func:`effective_port`."""
    if pidfile().exists():
        parts = pidfile().read_text().split()
        if len(parts) > 1:
            return int(parts[1])
    return effective_port()


def cmd_start(a) -> None:
    """``bentham start``: run the server in the background.

    Starts ``python -m bentham serve`` detached, writes the pid file (``<pid> <port>``), and waits
    up to 8 s for the server to answer as that process. If it exits, or the port answers as something
    else, it fails and prints the end of the output file. Warns if the telemetry port
    in settings.json differs.

    Args:
        a: The parsed arguments.
    """
    if (pid := running_pid()):
        print(f"already running (pid {pid}, port {saved_port()})")
        return
    port = effective_port()
    with open(out_file(), "ab") as out:
        p = subprocess.Popen([sys.executable, "-m", "bentham", "serve", "--port", str(port)], env=os.environ, stdin=subprocess.DEVNULL, stdout=out, stderr=out, start_new_session=True)
    pidfile().write_text(f"{p.pid} {port}")
    up = False
    for _ in range(40):  # up to 8 s: answering as the process we started, not as something else that holds the port
        if p.poll() is not None:
            break
        try:
            up = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/service", timeout=1)).get("pid") == p.pid
        except (OSError, ValueError):
            up = False
        if up:
            break
        time.sleep(0.2)
    if not up:
        if p.poll() is None:
            p.kill()
        pidfile().unlink(missing_ok=True)
        tail = " | ".join(out_file().read_text(errors="replace").strip().splitlines()[-2:])
        sys.exit(f"bentham did not start on port {port}: {tail}\nFull output: {out_file()}")
    print(f"started pid {p.pid}: http://127.0.0.1:{port}")
    if state_file().exists() and json.loads(state_file().read_text()).get("port") != port:
        print(f"warning: settings point telemetry at port {json.loads(state_file().read_text()).get('port')}. Run: bentham enable --port {port}")


def cmd_stop(_a=None) -> None:
    """``bentham stop``: send SIGTERM to the background server and wait up to 3 seconds.

    Args:
        _a: Unused.

    Raises:
        SystemExit: The process is still alive after 3 seconds (it is left running).
    """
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
    pidfile().unlink(missing_ok=True)
    print(f"stopped pid {pid}")


def cmd_status(a) -> None:
    """``bentham status``: settings, server, answering or not, agents, database, config file.

    Args:
        a: The parsed arguments.
    """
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
    cf = config.config_path()
    print(f"config   : {cf if cf.exists() else '(none; defaults and environment)'}")
    if enabled(settings) and not pid:
        print("note     : hooks are on but the monitor is stopped. Events queue in the spool and load when it starts.")
    last = _last_hook_time()
    if enabled(settings) and pid:
        print(f"hooks    : {'last event ' + _ago(last) if last else 'no event yet. Restart Claude Code, then run anything in it.'}")
    if not enabled(settings) and not pid:
        print("next     : bentham up")


def _last_hook_time() -> int | None:
    """Epoch ms of the newest real hook event in the database (the ``bentham check`` test event does not count), or ``None``."""
    import sqlite3
    if not db_path().exists():
        return None
    try:
        con = sqlite3.connect(f"file:{db_path()}?mode=ro", uri=True)
        try:
            return con.execute("SELECT max(t) FROM events WHERE src = 'hook' AND session IS NOT 'bentham-check'").fetchone()[0]
        finally:
            con.close()
    except sqlite3.Error:
        return None


def _ago(t: int) -> str:
    """``12 s ago``, ``5 min ago`` or ``3 h ago`` for an epoch-ms time."""
    s = max(0, int(time.time() - t / 1000))
    return f"{s} s ago" if s < 120 else f"{s // 60} min ago" if s < 7200 else f"{s // 3600} h ago"


def _rows(limit: int, after: int = 0) -> list:
    import sqlite3
    con = sqlite3.connect(f"file:{db_path()}?mode=ro", uri=True)
    try:
        return con.execute("SELECT n, t, src, kind, tool, summary FROM events WHERE n > ? ORDER BY n DESC LIMIT ?", (after, limit)).fetchall()[::-1]
    finally:
        con.close()


def cmd_logs(a) -> None:
    """``bentham logs``: print the last ``-n`` events from the database; with ``-f``, keep polling for new ones.

    Args:
        a: The parsed arguments (``n``, ``follow``).
    """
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
    """``bentham clear``: delete every event (layout and preferences stay).

    Args:
        _a: Unused.
    """
    import sqlite3
    con = sqlite3.connect(db_path())
    con.execute("DELETE FROM events")  # triggers keep the search index in step
    con.commit()
    con.close()
    print("events deleted (layout kept)")


def cmd_serve(a) -> None:
    """Run the server in the foreground until it is stopped (Ctrl-C, SIGTERM, or Stop in the web UI).

    A Restart from the web UI ends the server loop and then re-executes this same command in
    the same process (so the pid and the pid file stay valid).
    """
    import asyncio

    from hypercorn.asyncio import serve
    from hypercorn.config import Config

    from .app import create_app
    port = effective_port()
    with socket.socket() as probe:  # a busy port is the commonest first-run failure: say so plainly, before anything starts
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("127.0.0.1", port))
        except OSError as e:
            sys.exit(f"bentham: port {port} is not available ({e.strerror}). Something else is using it. Choose another port: bentham up --port {port + 1}")
    cfg = Config()
    cfg.bind = [f"127.0.0.1:{port}"]
    print(f"bentham on http://127.0.0.1:{port}  (db: {db_path()})", flush=True)
    cfg.graceful_timeout = 2.0  # open event streams end at once when stop_event is set; this only bounds stragglers
    app = create_app()

    async def main():
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):  # Ctrl-C, `bentham stop` and the UI's Stop all end the same way
            loop.add_signal_handler(sig, app.stop_event.set)
        await serve(app, cfg, shutdown_trigger=app.stop_event.wait)

    try:
        asyncio.run(main())
    except Exception:
        traceback.print_exc()
        sys.stderr.flush()
        os._exit(1)  # a crashed server must not linger on a database thread and look alive
    if app.restart:
        print("restarting", flush=True)
        os.execv(sys.executable, [sys.executable, "-m", "bentham", "serve", "--port", str(port)])


def cmd_check(a) -> None:
    """``bentham check``: prove the wiring works without waiting for Claude Code.

    Sends one test event through the installed hook (the same command Claude Code runs) and waits for it to
    appear in the database through the spool and the server. Prints one line per link in the chain and,
    for the first one that fails, what to do. The test event is labelled ``bentham-check`` and stays in the history.

    Args:
        a: The parsed arguments (``settings``).

    Raises:
        SystemExit: A link failed (exit status 1).
    """
    def step(ok: bool, good: str, bad: str, fix: str) -> None:
        print(f"{'ok  ' if ok else 'FAIL'} {good if ok else bad}")
        if not ok:
            sys.exit(f"     {fix}")

    hook = hook_dir() / "hook.py"
    step(hook.exists(), f"hook installed ({hook})", "the hook is not installed", "Run: bentham enable")
    step(enabled(load(a.settings)), f"Claude Code settings point at it ({a.settings})", f"{a.settings} does not call the hook", "Run: bentham enable, then restart Claude Code")
    port = saved_port() or effective_port()
    base = f"http://127.0.0.1:{port}"
    try:
        urllib.request.urlopen(f"{base}/api/service", timeout=2).read()
        answering = True
    except OSError:
        answering = False
    step(answering, f"server answering ({base})", f"nothing is answering on {base}", "Run: bentham start")
    tid = f"check-{int(time.time() * 1000)}"
    ev = json.dumps({"hook_event_name": "PreToolUse", "session_id": "bentham-check", "cwd": str(Path.home()), "tool_name": "Bash", "tool_use_id": tid, "tool_input": {"command": "echo bentham check"}})
    t0 = time.time()
    r = subprocess.run(hook_command(), shell=True, input=ev, capture_output=True, text=True, timeout=30, check=False)
    step(r.returncode == 0, "hook ran", f"the hook exited {r.returncode}: {(r.stderr or r.stdout).strip()[-200:]}", f"Run it by hand to see why: {hook_command()}")
    found = False
    while time.time() - t0 < 6 and not found:  # the server drains the spool every 250 ms
        time.sleep(0.25)
        rows = json.load(urllib.request.urlopen(f"{base}/api/search?q=session:bentham-check&since=2m", timeout=3))["rows"]
        found = any(x.get("tool_use_id") == tid for x in rows)
    step(found, f"event reached the database in {time.time() - t0:.1f} s (hook, spool, server, database)", "the test event never reached the database", f"The server may be reading a different spool. Check: bentham status; spool is {config.spool_path()}")
    print(f"Everything between Claude Code's hook and this dashboard works. Open {base}, restart Claude Code, and use it:\nthe first real event clears the dashboard's waiting note.")


def cmd_setup(_a) -> None:
    """Print the effective configuration as a TOML template (see :func:`bentham.config.template`)."""
    print(config.template(), end="")


def cmd_docs(section: str) -> None:
    """Print the documentation (all of it, one section, or the section list for ``list``)."""
    from . import docs
    if section == "list":
        print("\n".join(docs.sections()))
        return
    try:
        print(docs.build(None if section == "all" else section))
    except KeyError:
        sys.exit(f"no section '{section}'. Choose from: {', '.join(docs.sections())}")


def cmd_import(a) -> None:
    """``bentham import FILE``: load an old ``events.jsonl`` into an empty database.

    The file's line numbers become event ids, so alert references from the old log stay valid.

    Args:
        a: The parsed arguments (``file``).

    Raises:
        SystemExit: The database already has events.
    """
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


def apply_flags(a) -> None:
    """Turn ``--config``, ``--db`` and ``--port`` into environment variables.

    This is how flags take precedence over everything else and reach a background server:
    :mod:`bentham.config` has one lookup path (environment, then file, then default), and
    ``BENTHAM_FLAGS`` records which variables came from flags so ``bentham setup`` can say so.
    """
    flagged = []
    if getattr(a, "config", None):
        os.environ[config.CONFIG_ENV] = str(Path(a.config).expanduser().resolve())
    if getattr(a, "db", None):
        os.environ["BENTHAM_DB"] = str(Path(a.db).expanduser().resolve())
        flagged.append("BENTHAM_DB")
    if getattr(a, "port", None):
        os.environ["BENTHAM_PORT"] = str(a.port)
        flagged.append("BENTHAM_PORT")
    os.environ["BENTHAM_FLAGS"] = ",".join(flagged)


def main() -> None:
    """Entry point of the ``bentham`` command: parse arguments, apply flags, dispatch to a ``cmd_*`` function."""
    ap = argparse.ArgumentParser(prog="bentham", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--settings", type=Path, default=Path.home() / ".claude" / "settings.json", help="settings file to edit (default ~/.claude/settings.json)")
    ap.add_argument("--version", action="version", version=f"bentham {__import__('bentham').__version__}")
    ap.add_argument("--docs", nargs="?", const="all", metavar="SECTION", help="print the documentation and exit ('list' shows the sections)")
    ap.add_argument("--config", type=Path, help=f"config file (default {config.config_path()}; optional)")
    ap.add_argument("--db", type=Path, help="SQLite database file (overrides BENTHAM_DB and the config file)")
    shared = argparse.ArgumentParser(add_help=False)  # the same two flags after the subcommand; SUPPRESS keeps a value given before it
    shared.add_argument("--config", type=Path, default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    shared.add_argument("--db", type=Path, default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    sub = ap.add_subparsers(dest="cmd")
    for name, fn in (("enable", cmd_enable), ("disable", cmd_disable), ("start", cmd_start), ("stop", cmd_stop), ("restart", None), ("status", cmd_status), ("logs", cmd_logs), ("clear", cmd_clear), ("serve", cmd_serve), ("setup", cmd_setup), ("check", cmd_check), ("import", cmd_import), ("up", None), ("down", None)):
        p = sub.add_parser(name, parents=[shared])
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
    try:
        apply_flags(a)
        if a.docs:
            return cmd_docs(a.docs)
        if not a.cmd:
            ap.error("a command is required. New here? Run `bentham up`, or `bentham --docs quickstart`")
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
    except ValueError as e:  # a bad config file or environment value: say so plainly, no traceback
        sys.exit(f"bentham: {e}")
