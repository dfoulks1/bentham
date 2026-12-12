---
type: Reference
title: events and search
description: The event format, the database tables, the search syntax and export.
tags:
- bentham
status: draft
generated:
  by: claude-code/claude-sonnet-5-5
  at: 2026-12-12T19:36:44Z
---

# Events, database and search

## An event

Every event has `t` (epoch milliseconds) and `src`. The database adds `n`, the event's id (shown as `_n` when events are streamed or served): the number used by the page, `/event/<n>` and `inspect.html#<n>`. Events from agents other than Claude Code carry `agent` (`kiro`, `ollama`, `lmstudio`, `gpt`).

| `src` | Fields |
|---|---|
| `hook` | `kind` (`PreToolUse` or `PostToolUse`), `session`, `cwd`, `tool`, `tool_use_id`, `duration_ms` (Post only), `input` (redacted), `ok` (Post only) |
| `transcript` | `kind: "tool_use"` with `tool`, `tool_use_id`, `input`, `bg`, and for Kiro `tool_raw`, `purpose`, `cwd`; `kind: "tool_result"` (Kiro) with `tool_use_id`, `ok`; or `kind: "usage"` (Claude) with `model`, `in`, `out`, `cache_read`, `cache_write` |
| `llm` | from the proxy: `kind: "request"` with `endpoint`, `model`, `stream`, `status`, `dur_ms`, `ttft_ms`, `in`, `out`, `tok_s`; or `kind: "error"` |
| `proc` | `kind` (`start` or `exit`), `pid`, `ppid`, `agent`, `claude` (root pid), `cmd` (redacted) |
| `net` | `kind` (`connect` or `close`), `pid`, `agent`, `remote` (`ip:port`), `cmd`. Loopback is excluded |
| `alert` | `rule`, `severity` (`high`, `medium`, `low`, `info`), `msg`, `ref` (the `n` of the event that triggered it), `tool`, `agent` |
| `otlp` | `path` (`/v1/logs`, `/v1/metrics`), `body` (the OTLP JSON, as received) |
| `strace` | `line` |

`tok_s` from the proxy is the server's own figure for Ollama (output tokens over `eval_duration`). For other servers it is output tokens over the whole request time, so treat it as approximate.

## Tables

| Table | Holds |
|---|---|
| `events` | one row per event: indexed columns (`t`, `src`, `kind`, `agent`, `tool`, `session`, `tool_use_id`, `pid`, `ok`, `ref`, `rule`, `severity`), a `summary` (the command, path or message a person would search for) and the full event as JSON in `data` |
| `events_fts` | an FTS5 full-text index over `summary`, `tool`, `kind` and `rule`, kept in step by triggers |
| `widget_layout` | one row per dashboard tile: `w` (columns), `h` (pixels), `pos`, `collapsed` |
| `meta` | key and value: UI preferences (`pref.theme`) and the spool read offset |

All queries live in `sql/queries.sql` as named statements loaded by aiosql, so they can be tuned without touching Python.

## Search

The search box syntax (used by `/api/search` and the `q` parameter of `/export`) is field filters plus free text:

```
tool:Bash severity:high since:1h rm -rf
src:alert rule:self-tamper
id:toolu_01ABC
```

| Filter | Matches |
|---|---|
| `src:` `kind:` `agent:` `tool:` `rule:` `severity:` `session:` | the column exactly |
| `id:` | `tool_use_id` exactly |
| `ok:true` / `ok:false` | success of a tool call |
| `since:` `until:` | a time: `30s`, `15m`, `2h`, `7d` (ago) or epoch milliseconds |
| anything else | free text: each word is a prefix match over the summary, tool, kind and rule |

Quote a phrase with double quotes. Words are matched as tokens, so `/etc/passwd` finds `etc` and `passwd`. Results come newest first.

## Export

`GET /export?format=jsonl|json|csv`. Optional: `src=`, `q=` (search syntax), `from=` and `to=` (event ids), `tool_use_id=`. The CSV has `n,time,src,kind,tool,pid,detail`. `GET /event/<n>` returns one event.
