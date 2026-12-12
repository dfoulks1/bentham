"""Which agents are watched, and how. agents.json (written by `bentham enable --kiro` etc.) overrides these defaults per agent; read live, no restart."""
import json
from pathlib import Path

from .paths import agents_path

DEFAULTS = {
    "claude": {"enabled": True, "match": ["claude"]},
    "kiro": {"enabled": False, "match": ["kiro", "kiro-cli", "kiro-cli-chat"], "sessions": str(Path.home() / ".kiro" / "sessions" / "cli")},
    "gpt": {"enabled": False, "match": ["chatgpt", "codex"], "proxy": {"listen": 8788, "upstream": "https://api.openai.com"}},
    "ollama": {"enabled": False, "match": ["ollama"], "proxy": {"listen": 11435, "upstream": "http://127.0.0.1:11434"}},
    "lmstudio": {"enabled": False, "match": ["lm-studio", "LM Studio", "lms"], "proxy": {"listen": 1235, "upstream": "http://127.0.0.1:1234"}},
}
_cache: dict = {"key": None, "data": DEFAULTS}


def load() -> dict:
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
    data = {}
    for k, d in DEFAULTS.items():
        u = user.get(k) or {}
        data[k] = {**d, **u}
        if "proxy" in d:
            data[k]["proxy"] = {**d["proxy"], **(u.get("proxy") or {})}
    data.update({k: u for k, u in user.items() if k not in data})  # a custom agent defined only in agents.json
    _cache.update(key=key, data=data)
    return data


def enabled() -> list[tuple[str, dict]]:
    return [(k, a) for k, a in load().items() if a.get("enabled")]
