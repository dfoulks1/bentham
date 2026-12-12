"""Which agents are watched, and how. agents.json (written by `bentham enable --kiro` etc.) overrides these defaults per agent; read live, no restart."""
import json
from pathlib import Path

from .config import agents_path

DEFAULTS: dict[str, dict] = {
    "claude": {"enabled": True, "match": ["claude"]},
    "kiro": {"enabled": False, "match": ["kiro", "kiro-cli", "kiro-cli-chat"], "sessions": str(Path.home() / ".kiro" / "sessions" / "cli")},
    "gpt": {"enabled": False, "match": ["chatgpt", "codex"], "proxy": {"listen": 8788, "upstream": "https://api.openai.com"}},
    "ollama": {"enabled": False, "match": ["ollama"], "proxy": {"listen": 11435, "upstream": "http://127.0.0.1:11434"}},
    "lmstudio": {"enabled": False, "match": ["lm-studio", "LM Studio", "lms"], "proxy": {"listen": 1235, "upstream": "http://127.0.0.1:1234"}},
}
_cache: dict = {"key": None, "data": DEFAULTS}


def load() -> dict:
    """Return the agent table: built-in defaults merged with ``agents.json``.

    The file is re-read only when its modification time changes, so editing it takes effect
    within a poll interval and no restart is needed. A missing or unreadable file means defaults.
    Per-agent keys override the default's; the nested ``proxy`` dict is merged key by key. An
    agent that appears only in the file is added as defined there.

    Returns:
        ``{agent_name: {"enabled": bool, "match": [process names], ...}}``. Kiro entries carry
        ``sessions`` (a directory); proxied agents carry ``proxy`` (``listen`` port and ``upstream`` URL).
    """
    f = agents_path()
    try:
        key = (str(f), f.stat().st_mtime_ns)
    except OSError:
        key = (str(f), -1)
    if key == _cache["key"]:
        return _cache["data"]
    try:
        user = json.loads(f.read_text())
    except (OSError, ValueError):
        user = {}
    data: dict = {}
    for k, d in DEFAULTS.items():
        u = user.get(k) or {}
        data[k] = {**d, **u}
        if "proxy" in d:
            data[k]["proxy"] = {**d["proxy"], **(u.get("proxy") or {})}
    data.update({k: u for k, u in user.items() if k not in data})  # a custom agent defined only in agents.json
    _cache.update(key=key, data=data)
    return data


def enabled() -> list[tuple[str, dict]]:
    """List the agents that are switched on.

    Returns:
        ``[(name, config), ...]`` for every agent whose ``enabled`` is true. The process
        collector uses it to decide which process trees to follow.
    """
    return [(k, a) for k, a in load().items() if a.get("enabled")]
