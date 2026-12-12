---
type: Reference
title: http api
description: The HTTP endpoints and the rules that protect them.
tags:
- bentham
status: draft
generated:
  by: claude-code/claude-sonnet-5-5
  at: 2026-12-12T19:36:44Z
---

# HTTP API

The server listens on `127.0.0.1` only. The route list is generated from the code in the Python reference (`bentham.app`); this page is the summary.

| Route | Method | Does |
|---|---|---|
| `/events` | GET | Server-Sent Events: the last 500 events, then live ones. `?once` returns just the backlog |
| `/event/<n>` | GET | one event |
| `/export` | GET | download events (`jsonl`, `json`, `csv`) |
| `/v1/*` | POST | OTLP/HTTP+JSON receiver for Claude Code telemetry |
| `/api/search` | GET | search; `q`, `since`, `until`, `limit` (max 1000), `offset` |
| `/api/timeseries` | GET | event counts per time bucket and source |
| `/api/tokens` | GET | input and output tokens per bucket and model |
| `/api/facets` | GET | top values for src, tool, agent, rule, severity |
| `/api/layout` | GET, PUT, DELETE | tile order, size and folded state |
| `/api/prefs` | GET, PUT | UI preferences (`theme`) |
| `/api/service` | GET, POST | status; `{"action": "stop"}` or `{"action": "restart"}` |
| `/api/docs` | GET | this documentation; `?section=`, `?format=html` |
| `/help`, `/help/<section>` | GET | the documentation as pages |

The chart endpoints take `since` (default `1h`), `until` and `bucket` (milliseconds; default about 60 buckets).

## Protection

Two checks run before every request:

- **Host**: the `Host` header must be `127.0.0.1`, `localhost` or `[::1]`. This stops a web page from reaching the server through a DNS-rebinding trick.
- **State-changing requests** (anything but GET, HEAD and OPTIONS) must carry the header `X-Bentham: 1`, and if they have an `Origin` header it must be the server's own. A web page on another site cannot set that header without a CORS preflight, which the server never grants, so no other page can stop the server, change the layout or clear anything. `/v1/*` is exempt because Claude Code cannot send the header; it only stores events.

```
curl -X POST -H 'X-Bentham: 1' -H 'content-type: application/json' \
     -d '{"action":"restart"}' http://127.0.0.1:7777/api/service
```

Documentation responses carry an `ETag`; send `If-None-Match` to get a `304`.

## Rules

- `GET /api/rules`: `{builtin, custom, hits, days}`.
- `POST /api/rules`: create a custom rule (`name`, `kind` command or file, `pattern`, optional `match`, `scope`, `severity`, `message`, `enabled`). 201, or 400 with `{error}`.
- `PUT /api/rules/<id>`, `DELETE /api/rules/<id>`: replace or delete. 404 if unknown.
- `POST /api/rules/try`: `{rule, sample?}` returns how many of the last 5000 tool calls the rule would match, without saving it.

Writes need the `X-Bentham: 1` header like every other state-changing call. The pages are `/explore` and `/rules`.
