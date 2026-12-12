"""The database: events, widget layout, meta. All SQL lives in sql/*.sql (aiosql); this file only binds them."""
import asyncio
import json
import os
import time
from pathlib import Path

import aiosql
import aiosqlite

from . import rules
from .paths import db_path, spool_path

SQL = Path(__file__).parent / "sql"
queries = aiosql.from_path(SQL / "queries.sql", "aiosqlite", mandatory_parameters=False)
SKIP = {"_n"}


def summarize(ev: dict) -> str:
    inp = ev.get("input") or {}
    s = inp.get("command") or inp.get("file_path") or inp.get("pattern") or ev.get("cmd") or ev.get("line") or ev.get("msg") or ev.get("endpoint") or ev.get("remote")
    if not s and ev.get("kind") == "usage":
        s = f"{ev.get('model')} in {ev.get('in')} out {ev.get('out')}"
    return str(s or "")[:300]


def columns(ev: dict) -> dict:
    ok = ev.get("ok")
    pid = ev.get("pid")
    ref = ev.get("ref")
    return {
        "t": int(ev.get("t") or time.time() * 1000), "src": str(ev.get("src") or "unknown"), "kind": ev.get("kind"), "agent": ev.get("agent"),
        "tool": ev.get("tool"), "session": ev.get("session"), "tool_use_id": ev.get("tool_use_id"),
        "pid": pid if isinstance(pid, int) else None, "ok": None if ok is None else int(bool(ok)),
        "ref": ref if isinstance(ref, int) else None, "rule": ev.get("rule"), "severity": ev.get("severity"),
        "summary": summarize(ev),
    }


async def many(gen) -> list:
    """aiosql yields rows from an async generator for multi-row selects."""
    return [r async for r in gen]


def hydrate(n: int, data: str) -> dict:
    return {**json.loads(data), "_n": n}


class Store:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else db_path()
        self.conn: aiosqlite.Connection | None = None
        self.subs: set[asyncio.Queue] = set()
        self.ctx = rules.new_ctx()
        self.coverage = rules.Coverage()

    async def open(self) -> "Store":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        new = not self.path.exists()
        self.conn = await aiosqlite.connect(self.path)
        self.conn.row_factory = aiosqlite.Row
        await self.conn.execute("PRAGMA journal_mode=WAL")
        await self.conn.execute("PRAGMA synchronous=NORMAL")
        await self.conn.executescript((SQL / "schema.sql").read_text())
        await self.conn.commit()
        if new:
            os.chmod(self.path, 0o600)  # events hold commands and paths
        return self

    async def close(self):
        if self.conn:
            await self.conn.close()

    # ---- writing
    async def _insert(self, ev: dict, at: int | None = None) -> int:
        c = {**columns(ev), "data": json.dumps({k: v for k, v in ev.items() if k not in SKIP})}
        if at is None:
            n = await queries.insert_event(self.conn, **c)
        else:
            await queries.insert_event_at(self.conn, n=at, **c)
            n = at
        await self.conn.commit()
        return n

    async def add(self, ev: dict) -> int:
        """Store one event, publish it to live viewers, run the alert rules. Every source comes through here."""
        ev = {"t": int(time.time() * 1000), **ev}  # ev["t"] wins if the source has one
        n = await self._insert(ev)
        self.coverage.see(ev)
        self._publish(n, ev)
        for a in rules.check(ev, self.ctx):
            alert = {"t": int(time.time() * 1000), **a, "src": "alert", "ref": n, "tool": ev.get("tool"), "agent": ev.get("agent")}
            self._publish(await self._insert(alert), alert)
        return n

    def _publish(self, n: int, ev: dict):
        line = json.dumps({**ev, "_n": n})
        for q in list(self.subs):
            try:
                q.put_nowait(line)
            except asyncio.QueueFull:  # a stalled browser tab must not stall ingest: it reconnects and backfills
                self.subs.discard(q)

    # ---- reading
    async def get(self, n: int) -> dict | None:
        r = await queries.get_event(self.conn, n=n)
        return hydrate(r["n"], r["data"]) if r else None

    async def recent(self, limit: int = 500) -> list[dict]:
        rows = await many(queries.recent_events(self.conn, limit=limit))
        return [hydrate(r["n"], r["data"]) for r in reversed(rows)]

    async def search(self, p: dict, limit: int = 100, offset: int = 0) -> list[dict]:
        rows = await many(queries.search_events(self.conn, **p, limit=limit, offset=offset))
        return [dict(r) for r in rows]

    async def export(self, p: dict) -> list[dict]:
        keys = ("src", "tool_use_id", "n_from", "n_to", "q")
        rows = await many(queries.export_events(self.conn, **{k: p[k] for k in keys}))
        return [hydrate(r["n"], r["data"]) for r in rows]

    async def timeseries(self, since, until, bucket, src=None, agent=None) -> list[dict]:
        return [dict(r) for r in await many(queries.timeseries(self.conn, since=since, until=until, bucket=bucket, src=src, agent=agent))]

    async def token_series(self, since, until, bucket) -> list[dict]:
        return [dict(r) for r in await many(queries.token_series(self.conn, since=since, until=until, bucket=bucket))]

    async def facets(self, since, until) -> dict:
        out: dict = {}
        for r in await many(queries.facets(self.conn, since=since, until=until)):
            out.setdefault(r["field"], []).append({"value": r["value"], "count": r["c"]})
        return out

    async def count(self) -> int:
        return await queries.count_events(self.conn)

    async def clear(self):
        await queries.delete_all_events(self.conn)
        await self.conn.commit()

    # ---- layout
    async def layout(self) -> list[dict]:
        return [dict(r) for r in await many(queries.list_layout(self.conn))]

    async def save_layout(self, items: list[dict]):
        now = int(time.time() * 1000)
        for i, it in enumerate(items):
            await queries.upsert_layout(self.conn, widget=str(it["widget"])[:120], w=_int(it.get("w"), 1, 12), h=_int(it.get("h"), 60, 4000), pos=_int(it.get("pos"), 0, 10_000) if it.get("pos") is not None else i, collapsed=int(bool(it.get("collapsed"))), updated=now)
        await self.conn.commit()

    async def reset_layout(self):
        await queries.clear_layout(self.conn)
        await self.conn.commit()

    # ---- spool: hook.py appends lines here, we drain them into the database
    async def drain_spool(self, path: Path | None = None) -> int:
        f = Path(path) if path else spool_path()
        try:
            size = f.stat().st_size
        except OSError:
            return 0
        off = int(await queries.get_meta(self.conn, key="spool_offset") or 0)
        if size < off:
            off = 0  # truncated or replaced
        if size == off:
            return 0
        with open(f, "rb") as fh:
            fh.seek(off)
            chunk = fh.read(size - off)
        end = chunk.rfind(b"\n") + 1  # leave a half-written last line for the next pass
        count = 0
        for line in chunk[:end].splitlines():
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if isinstance(ev, dict):
                await self.add(ev)
                count += 1
        await queries.set_meta(self.conn, key="spool_offset", value=str(off + end))
        await self.conn.commit()
        return count

    async def import_jsonl(self, path: Path) -> int:
        """One-off: load an old events.jsonl. Line number becomes n, so alert refs and bookmarks stay valid."""
        count = 0
        with open(path, encoding="utf8") as fh:
            for i, line in enumerate(fh, 1):
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                if isinstance(ev, dict):
                    await self._insert(ev, at=i)
                    count += 1
        return count


def _int(v, lo, hi):
    if v is None:
        return None
    return max(lo, min(hi, int(v)))
