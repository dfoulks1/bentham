"""Parse a search box string into query parameters.

    tool:Bash severity:high src:alert since:1h  rm -rf        -> field filters + free text
Fields: src kind agent tool rule severity session id(tool_use_id) ok. Times: since:/until: take 30s 15m 2h 7d or epoch ms.
Free text is matched as prefixes against the summary, tool, kind and rule columns (FTS5).
"""
import re
import shlex
import time

FIELDS = {"src", "kind", "agent", "tool", "rule", "severity", "session", "ok"}
UNITS = {"s": 1000, "m": 60_000, "h": 3_600_000, "d": 86_400_000}


def parse_time(v: str, now_ms: int | None = None) -> int:
    now = now_ms if now_ms is not None else int(time.time() * 1000)
    m = re.fullmatch(r"(\d+)([smhd])", v)
    if m:
        return now - int(m.group(1)) * UNITS[m.group(2)]
    return int(v)


def fts_query(words: list[str]) -> str | None:
    terms = [w.replace('"', '""') for w in words if re.search(r"\w", w)]
    return " ".join(f'"{t}"*' for t in terms) or None


def parse(q: str, now_ms: int | None = None) -> dict:
    p: dict = {k: None for k in FIELDS | {"tool_use_id"}}
    p.update(since=0, until=2**62, n_from=0, n_to=2**62, q=None)
    words = []
    try:
        parts = shlex.split(q or "")
    except ValueError:  # unbalanced quote: treat the whole thing as text
        parts = (q or "").split()
    for tok in parts:
        k, _, v = tok.partition(":")
        if v and k in FIELDS:
            p[k] = (1 if v in ("1", "true", "yes") else 0) if k == "ok" else v
        elif v and k == "id":
            p["tool_use_id"] = v
        elif v and k in ("since", "until"):
            try:
                p[k] = parse_time(v, now_ms)
            except ValueError:
                words.append(tok)
        else:
            words.append(tok)
    p["q"] = fts_query(words)
    return p
