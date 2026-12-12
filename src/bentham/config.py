"""Configuration: one table of options, resolved from four layers.

Precedence, highest first:

1. a command-line flag (``--db``, ``--port``, ``--config``),
2. an environment variable (``BENTHAM_DB`` ...),
3. the config file (TOML; optional),
4. the built-in default.

The flags work by setting the matching environment variable early in
:func:`bentham.cli.main`, so a server started in the background inherits them
and there is one lookup path, not two.

The config file lives at ``$BENTHAM_CONFIG`` if set, else
``$XDG_CONFIG_HOME/bentham/config.toml`` (``~/.config/bentham/config.toml``).
A missing file is fine. A file with an unknown key or a value of the wrong type
is an error, so a typo never silently does nothing.

Every option is declared once in :data:`OPTIONS`. ``bentham setup`` prints that
table with the current values (see :func:`template`), and the documentation's
configuration reference is generated from it (see :func:`reference_md`), so the
two cannot drift from the code.

The Claude Code hook (``hook/hook.py``) does not read this module: it runs under
the system Python, which may be 3.10 without a TOML parser. ``bentham enable``
passes it the resolved spool path instead (see :func:`bentham.cli.hook_command`).
"""
import os
import sys
from dataclasses import dataclass
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - 3.10 only
    import tomli as tomllib


@dataclass(frozen=True)
class Option:
    """One configuration option.

    Attributes:
        key: Dotted name, ``section.name``; also the key's place in the TOML file.
        env: The environment variable that overrides the file.
        flag: The command-line flag that overrides the variable, or ``""``.
        default: The built-in default. ``None`` means derived at run time (see ``derived``).
        kind: ``int`` or ``str``; the type the value must have.
        help: One sentence for the template and the reference.
        derived: Plain-words description of a derived default, shown instead of ``None``.
    """

    key: str
    env: str
    flag: str
    default: object
    kind: type
    help: str
    derived: str = ""


OPTIONS = [
    Option("server.port", "BENTHAM_PORT", "--port", 7777, int, "TCP port the dashboard listens on (always on 127.0.0.1)."),
    Option("storage.home", "BENTHAM_HOME", "", None, str, "Directory for the database, spool, agents file, pid file and hook copy.", "$XDG_DATA_HOME/bentham, else ~/.local/share/bentham"),
    Option("storage.db", "BENTHAM_DB", "--db", None, str, "SQLite database file.", "<home>/monitor.db"),
    Option("storage.spool", "BENTHAM_SPOOL", "", None, str, "Queue file the Claude hook appends to; the server drains it into the database.", "<home>/spool.jsonl"),
    Option("storage.agents", "BENTHAM_AGENTS", "", None, str, "JSON file of per-agent overrides, read live by the server.", "<home>/agents.json"),
]
BY_KEY = {o.key: o for o in OPTIONS}
CONFIG_ENV = "BENTHAM_CONFIG"


def config_path() -> Path:
    """Return the config file location: ``$BENTHAM_CONFIG`` or the XDG default. The file may not exist."""
    if os.environ.get(CONFIG_ENV):
        return Path(os.environ[CONFIG_ENV]).expanduser()
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "bentham" / "config.toml"


def _flatten(d: dict, prefix: str = "") -> dict:
    out = {}
    for k, v in d.items():
        out.update(_flatten(v, f"{prefix}{k}.") if isinstance(v, dict) else {f"{prefix}{k}": v})
    return out


def load_file(path: Path | None = None) -> dict:
    """Read and validate the config file.

    Args:
        path: File to read; defaults to :func:`config_path`.

    Returns:
        A flat ``{"section.name": value}`` dict. Empty if the file does not exist.

    Raises:
        ValueError: The file is not valid TOML, has a key that is not in
            :data:`OPTIONS`, or has a value of the wrong type. The message names the
            file and, for an unknown key, lists the valid ones.
    """
    path = Path(path) if path else config_path()
    if not path.exists():
        return {}
    try:
        flat = _flatten(tomllib.loads(path.read_text()))
    except (tomllib.TOMLDecodeError, OSError) as e:
        raise ValueError(f"{path}: {e}") from e
    for k, v in flat.items():
        if k not in BY_KEY:
            raise ValueError(f"{path}: unknown option '{k}'. Valid options: {', '.join(BY_KEY)}")
        if not isinstance(v, BY_KEY[k].kind) or isinstance(v, bool):
            raise ValueError(f"{path}: '{k}' must be {BY_KEY[k].kind.__name__}, got {v!r}")
    return flat


def _expand(v):
    return str(Path(v).expanduser()) if isinstance(v, str) else v


def resolve() -> dict:
    """Resolve every option through the four layers.

    Returns:
        ``{key: (value, source)}`` where ``source`` is ``"flag"``, ``"env"``, ``"file"``,
        ``"default"`` or ``"derived"``. ``flag`` is reported when the variable was set by
        :func:`bentham.cli.main` from a flag (it records this in ``BENTHAM_FLAGS``).
        Paths are ``~``-expanded.

    Raises:
        ValueError: From :func:`load_file`, or an environment variable that is not an integer.
    """
    file = load_file()
    flagged = set(filter(None, os.environ.get("BENTHAM_FLAGS", "").split(",")))
    out: dict = {}
    for o in OPTIONS:
        if o.env in os.environ and os.environ[o.env] != "":
            raw = os.environ[o.env]
            try:
                val = o.kind(raw)
            except ValueError:
                raise ValueError(f"{o.env}={raw!r} must be {o.kind.__name__}") from None
            out[o.key] = (_expand(val), "flag" if o.env in flagged else "env")
        elif o.key in file:
            out[o.key] = (_expand(file[o.key]), "file")
        elif o.default is not None:
            out[o.key] = (o.default, "default")
        else:
            out[o.key] = (None, "derived")
    home = out["storage.home"][0] or str(Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "bentham")
    out["storage.home"] = (home, out["storage.home"][1] if out["storage.home"][0] else "derived")
    for key, name in (("storage.db", "monitor.db"), ("storage.spool", "spool.jsonl"), ("storage.agents", "agents.json")):
        if out[key][0] is None:
            out[key] = (str(Path(home) / name), "derived")
    return out


def get(key: str):
    """Return one resolved option value (see :func:`resolve`)."""
    return resolve()[key][0]


def data_dir() -> Path:
    """The data directory (``storage.home``), created with mode 0700 if missing."""
    d = Path(get("storage.home"))
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    return d


def db_path() -> Path:
    """The SQLite database file (``storage.db``)."""
    return Path(get("storage.db"))


def spool_path() -> Path:
    """The hook spool file (``storage.spool``)."""
    return Path(get("storage.spool"))


def agents_path() -> Path:
    """The agent overrides file (``storage.agents``)."""
    return Path(get("storage.agents"))


def hook_dir() -> Path:
    """Where ``bentham enable`` installs the hook: ``<home>/hook``."""
    return data_dir() / "hook"


def port() -> int:
    """The server port (``server.port``)."""
    return get("server.port")


def _toml(v) -> str:
    return str(v) if isinstance(v, int) else '"' + str(v).replace("\\", "\\\\").replace('"', '\\"') + '"'


def template() -> str:
    """Render the effective configuration as a commented TOML template.

    Options still at their default or derived value are written as comments, so a file
    saved from this output pins only what was chosen. Each option shows its source and,
    where there is one, the environment variable and flag that override it.

    Returns:
        TOML text ending in a newline. ``bentham setup > ~/.config/bentham/config.toml``
        turns it into a config file.

    Raises:
        ValueError: From :func:`resolve`.
    """
    res, path = resolve(), config_path()
    lines = [
        "# bentham configuration: the values in effect right now.",
        "# Save it as a config file:   bentham setup > " + str(path),
        "# Precedence: command-line flag > environment variable > this file > default.",
        f"# Config file: {path} ({'in use' if path.exists() else 'not present'})",
    ]
    section = None
    for o in OPTIONS:
        sec, name = o.key.split(".")
        if sec != section:
            lines += ["", f"[{sec}]"]
            section = sec
        val, src = res[o.key]
        over = ", ".join(x for x in (f"env {o.env}", f"flag {o.flag}" if o.flag else "") if x)
        lines.append(f"# {o.help}")
        lines.append(f"#   now: {src}; override with {over}" + (f"; default {o.derived}" if o.derived else ""))
        lines.append(("# " if src in ("default", "derived") else "") + f"{name} = {_toml(val)}")
    return "\n".join(lines) + "\n"


def reference_md() -> str:
    """Render :data:`OPTIONS` as a Markdown table for the documentation."""
    rows = ["| Option (TOML) | Environment | Flag | Default | Meaning |", "|---|---|---|---|---|"]
    for o in OPTIONS:
        rows.append(f"| `{o.key}` | `{o.env}` | {'`' + o.flag + '`' if o.flag else ''} | {o.derived or o.default} | {o.help} |")
    return "\n".join(rows)
