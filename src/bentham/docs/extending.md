---
type: Guide
title: extending
description: Add a tile, an alert rule, a collector or a query.
tags:
- bentham
status: draft
generated:
  by: claude-code/claude-sonnet-5-5
  at: 2026-12-12T19:36:46Z
---

# Extending bentham

## A tile (JavaScript)

Drop a file in `static/panels/`. Files starting with `_` are helpers and are not loaded as tiles. The default export is a Panel (see the Panel type in the JavaScript reference), or an array of them:

```js
import { esc, tag, time, addRow } from './_util.js';
/** Hosts the agent resolved. @type {Panel} */
export default {
  title: 'My tile', group: 'Security', order: 60, size: 's',
  onEvent(ev, body) {
    if (ev.src !== 'net') return;
    addRow(body, `${time(ev.t)}${tag('net')}<b>${esc(ev.remote)}</b>`);
  },
};
```

Give it JSDoc comments: they appear in the JavaScript reference and on the Help page. Changing a tile's `title` forgets its saved layout, because the layout is keyed by title.

## An alert rule (Python)

Append a function to `RULES` in `rules.py`. It receives the event and a context and returns a list of `{rule, severity, msg}` or nothing:

```python
def _big_read(ev, ctx):
    if ev.get("tool") == "Read" and "/etc/" in (ev.get("input") or {}).get("file_path", ""):
        return [{"rule": "reads-etc", "severity": "low", "msg": "read under /etc"}]
RULES.append(_big_read)
```

A rule that raises is skipped: a broken rule never stops ingest. Alerts are stored as events with `src: alert` and `ref` pointing at the trigger.

## A collector (Python)

A collector is a module in `collectors/` with `async def run(add)`. Call `await add({...})` for each event: that stores it, streams it and runs the rules. Register it in `collectors/__init__.py`. The file-tailing helpers in `collectors/_tail.py` follow the newest file in a directory, live only.

Anything that can append a JSON line to the spool file (`<home>/spool.jsonl`) is also a source: the server drains it into the database every 250 ms.

## A query (SQL)

Add a named statement to `sql/queries.sql`:

```sql
-- name: slowest_tools
SELECT tool, max(json_extract(data, '$.duration_ms')) AS ms FROM events
WHERE src = 'hook' AND kind = 'PostToolUse' GROUP BY tool ORDER BY ms DESC LIMIT :limit;
```

aiosql turns it into `await queries.slowest_tools(conn, limit=10)`. A multi-row select yields rows from an async generator: collect them with `many(...)` in `store.py`. Use `EXPLAIN QUERY PLAN` and add an index in `schema.sql` to tune.

## Documentation

Hand-written pages are Markdown files in `bentham/docs/`, an OKF bundle managed with bowerbird (`uvx bowerbird-mcp`). Python docstrings (Google style) and JSDoc comments are added automatically. Add a page name to `ORDER` in `docs.py` to place it. Run `bentham --docs list` to see the sections.
