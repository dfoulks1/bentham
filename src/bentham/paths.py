"""Where bentham keeps its files. One directory, mode 0700. Override with BENTHAM_HOME (tests, a second instance)."""
import os
from pathlib import Path


def data_dir() -> Path:
    base = os.environ.get("BENTHAM_HOME")
    d = Path(base) if base else Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "bentham"
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    return d


def db_path() -> Path:
    return Path(os.environ.get("BENTHAM_DB") or data_dir() / "monitor.db")


def spool_path() -> Path:
    """hook.js appends here; the server drains it into the database. Same default as hook.js."""
    return Path(os.environ.get("BENTHAM_SPOOL") or data_dir() / "spool.jsonl")


def agents_path() -> Path:
    return Path(os.environ.get("BENTHAM_AGENTS") or data_dir() / "agents.json")


def hook_dir() -> Path:
    return data_dir() / "hook"  # enable copies hook.js here so settings.json never points into a uvx cache that can be pruned
