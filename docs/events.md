Status: DRAFT (AI-generated, unreviewed). Written by Claude Sonnet 5.5 (`claude-sonnet-5-5`), 2026-12-11.

# Event format

Back to the [overview](../README.md).

One JSON object per line in `events.jsonl`. Every event has `t` (epoch milliseconds) and `src`. The server adds `_n`, the line number, when it streams or serves an event: that number is the event's id in the page, in `/event/<n>` and in `inspect.html#<n>`. Events from agents other than Claude Code carry `agent` (`kiro`, `ollama`, `lmstudio`, `gpt`).

| `src` | Fields |
|---|---|
| `hook` | `kind` (`PreToolUse` or `PostToolUse`), `session`, `cwd`, `tool`, `tool_use_id`, `duration_ms` (Post only), `input` (redacted), `ok` (Post only) |
| `transcript` | `kind: "tool_use"` with `tool`, `tool_use_id`, `input`, `bg`, and for Kiro `tool_raw`, `purpose`, `cwd`; `kind: "tool_result"` (Kiro) with `tool_use_id`, `ok`; or `kind: "usage"` (Claude) with `model`, `in`, `out`, `cache_read`, `cache_write` |
| `llm` | from the proxy: `kind: "request"` with `endpoint`, `model`, `stream`, `status`, `dur_ms`, `ttft_ms`, `in`, `out`, `tok_s`; or `kind: "error"` |
| `proc` | `kind` (`start` or `exit`), `pid`, `ppid`, `agent`, `claude` (root pid), `cmd` (redacted) |
| `net` | `kind` (`connect` or `close`), `pid`, `agent`, `remote` (`ip:port`), `cmd`. Loopback is excluded |
| `alert` | `rule`, `severity` (`high`, `medium`, `low`, `info`), `msg`, `ref` (the `_n` of the event that triggered it), `tool`, `agent` |
| `otlp` | `path` (`/v1/logs`, `/v1/metrics`), `body` (the OTLP JSON, as received) |
| `strace` | `line` |

`tok_s` from the proxy is the server's own figure for Ollama (output tokens over `eval_duration`). For other servers it is output tokens over the whole request time, so treat it as approximate.

## Export

`GET /export?format=jsonl|json|csv` downloads the log. Optional filters: `src=`, `q=` (text match), `from=` and `to=` (line numbers). The page's Export menu builds these URLs. The CSV has `n,time,src,kind,tool,pid,detail`. `GET /event/<n>` returns one event.
