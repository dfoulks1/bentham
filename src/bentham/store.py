"""The database: events, widget layout, meta. All SQL lives in sql/*.sql (aiosql); this file only binds them."""
import asyncio
import json
import os
import sqlite3
import time
from pathlib import Path

import aiosql
import aiosqlite

from . import rules
from .config import db_path, spool_path

SQL = Path(__file__).parent / "sql"
queries = aiosql.from_path(SQL / "queries.sql", "aiosqlite", mandatory_parameters=False)
SKIP = {"_n"}


def summarize(ev: dict) -> str:
    """Pick the text a person would search for in an event.

    In order: the command, file path, pattern, process command line, strace line, alert message,
    endpoint or remote address; for token-usage events, ``"<model> in N out N"``.

    Args:
        ev: The event.

    Returns:
        At most 300 characters; the empty string if the event has nothing suitable.
    """
    inp = ev.get("input") or {}
    s = inp.get("command") or inp.get("file_path") or inp.get("pattern") or ev.get("cmd") or ev.get("line") or ev.get("msg") or ev.get("endpoint") or ev.get("remote")
    if not s and ev.get("kind") == "usage":
        s = f"{ev.get('model')} in {ev.get('in')} out {ev.get('out')}"
    return str(s or "")[:300]


def columns(ev: dict) -> dict:
    """Split an event into the indexed columns of the ``events`` table.

    Args:
        ev: The event.

    Returns:
        ``{t, src, kind, agent, tool, session, tool_use_id, pid, ok, ref, rule, severity, summary}``.
        ``t`` defaults to now; ``ok`` becomes 1 or 0; ``pid`` and ``ref`` are kept only if integers.
    """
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
    """Rebuild an event from a database row.

    Args:
        n: The row's ``n`` (event id).
        data: The row's JSON ``data``.

    Returns:
        The event dict with ``_n`` set to ``n``.
    """
    return {**json.loads(data), "_n": n}


class Store:
    """The database and everything that writes to or reads from it.

    One instance owns one SQLite connection (aiosqlite) for the life of the server. All SQL is in
    ``sql/queries.sql`` and bound with aiosql; this class adds the event pipeline (:meth:`add`),
    live publishing to open dashboards, and the spool drain.

    Attributes:
        path: The database file.
        conn: The open connection, or ``None`` before :meth:`open`.
        subs: Queues of connected SSE clients; every stored event is put on each.
        ctx: The shared rule context.
        coverage: The hook/transcript cross-check.
    """
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else db_path()
        self.conn: aiosqlite.Connection | None = None
        self.subs: set[asyncio.Queue] = set()
        self.ctx = rules.new_ctx()
        self.coverage = rules.Coverage()

    async def open(self) -> "Store":
        """Open the database, apply the schema, and return ``self``.

        Creates the file (mode 0600) if it does not exist, turns on WAL journalling and runs
        ``schema.sql`` (every statement is ``IF NOT EXISTS``, so an existing database is untouched).
        """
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
        await self.reload_rules()
        return self

    async def close(self):
        """Close the connection. Safe to call when it was never opened."""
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
        """Fetch one event.

        Args:
            n: The event id.

        Returns:
            The event with ``_n``, or ``None``.
        """
        r = await queries.get_event(self.conn, n=n)
        return hydrate(r["n"], r["data"]) if r else None

    async def recent(self, limit: int = 500) -> list[dict]:
        """The newest events, oldest first, for the dashboard's backlog.

        Args:
            limit: How many to return.

        Returns:
            Up to ``limit`` events.
        """
        rows = await many(queries.recent_events(self.conn, limit=limit))
        return [hydrate(r["n"], r["data"]) for r in reversed(rows)]

    async def search(self, p: dict, limit: int = 100, offset: int = 0) -> list[dict]:
        """Search events (see :func:`bentham.search.parse` for ``p``).

        Args:
            p: Query parameters from :func:`bentham.search.parse`.
            limit: Page size.
            offset: Rows to skip.

        Returns:
            Matching rows as column dicts (not the full event JSON), newest first.
        """
        rows = await many(queries.search_events(self.conn, **p, limit=limit, offset=offset))
        return [dict(r) for r in rows]

    async def export(self, p: dict) -> list[dict]:
        """Return full events matching ``p``, oldest first, for download.

        Args:
            p: Query parameters; only ``src``, ``tool_use_id``, ``n_from``, ``n_to`` and ``q`` are used.

        Returns:
            Events with ``_n``.
        """
        keys = ("src", "tool_use_id", "n_from", "n_to", "q")
        rows = await many(queries.export_events(self.conn, **{k: p[k] for k in keys}))
        return [hydrate(r["n"], r["data"]) for r in rows]

    async def timeseries(self, since, until, bucket, src=None, agent=None) -> list[dict]:
        """Event counts per time bucket and source.

        Args:
            since: Start, epoch ms.
            until: End, epoch ms.
            bucket: Bucket width, ms.
            src: Only this source, or ``None``.
            agent: Only this agent, or ``None``.

        Returns:
            ``[{ts, src, c}, ...]`` ordered by ``ts``.
        """
        return [dict(r) for r in await many(queries.timeseries(self.conn, since=since, until=until, bucket=bucket, src=src, agent=agent))]

    async def token_series(self, since, until, bucket) -> list[dict]:
        """Input and output tokens per time bucket and model, from transcript usage events.

        Args:
            since: Start, epoch ms.
            until: End, epoch ms.
            bucket: Bucket width, ms.

        Returns:
            ``[{ts, model, tok_in, tok_out}, ...]`` ordered by ``ts``.
        """
        return [dict(r) for r in await many(queries.token_series(self.conn, since=since, until=until, bucket=bucket))]

    async def facets(self, since, until) -> dict:
        """Top values and counts for ``src``, ``tool``, ``agent``, ``rule`` and ``severity``.

        Args:
            since: Start, epoch ms.
            until: End, epoch ms.

        Returns:
            ``{field: [{value, count}, ...]}``, most frequent first.
        """
        out: dict = {}
        for r in await many(queries.facets(self.conn, since=since, until=until)):
            out.setdefault(r["field"], []).append({"value": r["value"], "count": r["c"]})
        return out

    async def count(self) -> int:
        """Total number of stored events."""
        return await queries.count_events(self.conn)

    async def clear(self):
        """Delete every event. The search index follows through triggers; layout and preferences are kept."""
        await queries.delete_all_events(self.conn)
        await self.conn.commit()

    # ---- custom rules
    async def reload_rules(self) -> None:
        """Load the enabled custom rules into the rule context. Called on open and after every change, so edits are live at once."""
        self.ctx["custom"] = [dict(r) for r in await many(queries.list_rules(self.conn)) if r["enabled"]]

    async def rules_list(self) -> list[dict]:
        """All custom rules, including disabled ones, oldest first."""
        return [dict(r) for r in await many(queries.list_rules(self.conn))]

    async def rule_add(self, d: dict) -> dict:
        """Create a custom rule from user input.

        Args:
            d: Fields as for :func:`bentham.rules.clean_rule`.

        Returns:
            The stored rule, with its ``id``.

        Raises:
            ValueError: Invalid input, or the name is already used by another rule.
        """
        r = rules.clean_rule(d)
        try:
            rid = await queries.insert_rule(self.conn, **r, now=int(time.time() * 1000))
        except sqlite3.IntegrityError:
            raise ValueError(f"a rule named '{r['name']}' already exists") from None
        await self.conn.commit()
        await self.reload_rules()
        return dict(await queries.get_rule(self.conn, id=rid))

    async def rule_update(self, rid: int, d: dict) -> dict | None:
        """Replace a custom rule's fields.

        Args:
            rid: The rule id.
            d: Fields as for :func:`bentham.rules.clean_rule`.

        Returns:
            The updated rule, or ``None`` if there is no such id.

        Raises:
            ValueError: Invalid input, or the name belongs to another rule.
        """
        if not await queries.get_rule(self.conn, id=rid):
            return None
        r = rules.clean_rule(d)
        try:
            await queries.update_rule(self.conn, id=rid, **r, now=int(time.time() * 1000))
        except sqlite3.IntegrityError:
            raise ValueError(f"a rule named '{r['name']}' already exists") from None
        await self.conn.commit()
        await self.reload_rules()
        return dict(await queries.get_rule(self.conn, id=rid))

    async def rule_delete(self, rid: int) -> bool:
        """Delete a custom rule. Its past alerts stay in the history. Returns whether a rule was deleted."""
        found = bool(await queries.get_rule(self.conn, id=rid))
        await queries.delete_rule(self.conn, id=rid)
        await self.conn.commit()
        await self.reload_rules()
        return found

    async def rule_hits(self, since: int) -> dict:
        """How often each rule fired since a time.

        Args:
            since: Epoch milliseconds.

        Returns:
            ``{rule_name: {count, last}}``; custom rules appear as ``custom:<name>``.
        """
        return {r["rule"]: {"count": r["c"], "last": r["last"]} for r in await many(queries.rule_hits(self.conn, since=since))}

    async def rule_try(self, d: dict, sample: dict | None = None, limit: int = 5000) -> dict:
        """Try a rule before saving it: against one sample tool call, and against recent history.

        Args:
            d: The rule, as for :func:`bentham.rules.clean_rule` (it is validated but not stored).
            sample: Optional ``{"tool", "command", "file_path"}`` to test directly.
            limit: How many of the newest tool calls to scan.

        Returns:
            ``{"sample": bool | None, "scanned": int, "matches": int, "examples": [{n, tool, subject}, ...]}``
            with up to five examples.

        Raises:
            ValueError: The rule is invalid.
        """
        r = {**rules.clean_rule(d), "enabled": 1}
        out: dict = {"sample": None, "scanned": 0, "matches": 0, "examples": []}
        if sample:
            inp = {k: sample[k] for k in ("command", "file_path") if sample.get(k)}
            out["sample"] = rules.evaluate(r, {"tool": sample.get("tool") or ("Bash" if sample.get("command") else "Edit"), "input": inp}) is not None
        for row in await many(queries.recent_tool_events(self.conn, limit=limit)):
            ev = json.loads(row["data"])
            out["scanned"] += 1
            subject = rules.evaluate(r, ev)
            if subject is not None:
                out["matches"] += 1
                if len(out["examples"]) < 5:
                    out["examples"].append({"n": row["n"], "tool": ev.get("tool"), "subject": subject[:200]})
        return out

    # ---- layout
    async def layout(self) -> list[dict]:
        """All saved tile layouts.

        Returns:
            ``[{widget, w, h, pos, collapsed}, ...]`` ordered by ``pos``.
        """
        return [dict(r) for r in await many(queries.list_layout(self.conn))]

    async def save_layout(self, items: list[dict]):
        """Insert or update tile layouts.

        Values are clamped: ``w`` to 1-12 columns, ``h`` to 60-4000 px, ``pos`` to 0-10000 (defaulting to the item's index in the list).

        Args:
            items: Dicts with ``widget`` (required) and optional ``w``, ``h``, ``pos``, ``collapsed``.
        """
        now = int(time.time() * 1000)
        for i, it in enumerate(items):
            await queries.upsert_layout(self.conn, widget=str(it["widget"])[:120], w=_int(it.get("w"), 1, 12), h=_int(it.get("h"), 60, 4000), pos=_int(it.get("pos"), 0, 10_000) if it.get("pos") is not None else i, collapsed=int(bool(it.get("collapsed"))), updated=now)
        await self.conn.commit()

    async def get_pref(self, name: str) -> str | None:
        """Read a UI preference (stored in the ``meta`` table as ``pref.<name>``); ``None`` if never set."""
        return await queries.get_meta(self.conn, key=f"pref.{name}")

    async def set_pref(self, name: str, value: str) -> None:
        """Store a UI preference. Callers validate the value."""
        await queries.set_meta(self.conn, key=f"pref.{name}", value=value)
        await self.conn.commit()

    async def reset_layout(self):
        """Delete every saved tile layout; the dashboard returns to its defaults."""
        await queries.clear_layout(self.conn)
        await self.conn.commit()

    # ---- spool: hook.py appends lines here, we drain them into the database
    async def drain_spool(self, path: Path | None = None) -> int:
        """Load new lines from the hook spool into the database.

        Reads from the offset saved in ``meta`` (``spool_offset``), stops before a line that is still
        being written, stores each complete line through :meth:`add`, and saves the new offset. If the
        file shrank (truncated or replaced) it starts again from the beginning. Lines that are not JSON
        objects are skipped.

        Args:
            path: The spool file; defaults to the configured one.

        Returns:
            The number of events stored.
        """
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
