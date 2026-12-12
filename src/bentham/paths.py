"""Where bentham keeps its files. One directory, mode 0700. Override with BENTHAM_HOME (tests, a second instance)."""
import os
from pathlib import Path


def data_dir() -> Path:
    """The data directory, created with mode 0700 if missing.

    ``$BENTHAM_HOME`` if set, else ``$XDG_DATA_HOME/bentham`` or ``~/.local/share/bentham``.
    This module reads the environment only (it is copied next to the hook, which cannot parse
    the config file); the server uses :mod:`bentham.config` instead.
    """
    base = os.environ.get("BENTHAM_HOME")
    d = Path(base) if base else Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "bentham"
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    return d


def db_path() -> Path:
    """The SQLite file: ``$BENTHAM_DB`` or ``<data dir>/monitor.db``."""
    return Path(os.environ.get("BENTHAM_DB") or data_dir() / "monitor.db")


def spool_path() -> Path:
    """hook.py appends here; the server drains it into the database."""
    return Path(os.environ.get("BENTHAM_SPOOL") or data_dir() / "spool.jsonl")


def agents_path() -> Path:
    """The agent overrides file: ``$BENTHAM_AGENTS`` or ``<data dir>/agents.json``."""
    return Path(os.environ.get("BENTHAM_AGENTS") or data_dir() / "agents.json")


def hook_dir() -> Path:
    """Where ``bentham enable`` installs the hook: ``<data dir>/hook``."""
    return data_dir() / "hook"  # enable copies hook.py here so settings.json never points into a uvx cache that can be pruned
