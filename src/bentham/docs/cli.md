---
type: Reference
title: cli
description: Every bentham command and flag.
tags:
- bentham
status: draft
generated:
  by: claude-code/claude-sonnet-5-5
  at: 2026-12-12T19:36:42Z
---

# Command line

```
bentham [--settings FILE] [--config FILE] [--db PATH] COMMAND [options]
bentham --docs [SECTION|list]
```

`--config` and `--db` work before or after the command.

| Command | Does |
|---|---|
| `enable [--port N] [--dry-run] [agent flags]` | adds the hook and telemetry settings for Claude Code to `~/.claude/settings.json` |
| `disable [--dry-run] [agent flags]` | removes exactly what `enable` added and restores any value it replaced |
| `serve [--port N]` | runs the server in the foreground |
| `start [--port N]`, `stop`, `restart`, `status` | run the server in the background; `status` also lists the agents |
| `logs [-n N] [-f]` | prints recent events from the database; `-f` follows |
| `clear` | deletes every event (layout and preferences are kept) |
| `import FILE` | loads an old `events.jsonl` into an empty database; the line number becomes the event id |
| `setup` | prints the effective configuration as a TOML template |
| `check` | sends a test event through the installed hook and waits for it to reach the database; prints one `ok` or `FAIL` line per link (hook installed, settings point at it, server answering, hook ran, event arrived) and what to run if one fails. The test event is labelled `bentham-check` and stays in the history |
| `up`, `down` | `enable` + `start`, or `stop` + `disable` |
| `--docs [SECTION]` | prints the documentation; `--docs list` shows the section names |

## Details that matter

- Every `enable` first copies `settings.json` to a timestamped `.bak-bentham-*` file.
- `--dry-run` prints the diff and changes nothing.
- The settings file is rewritten as 2-space JSON, so it may be reformatted. Settings that are not plain JSON are refused.
- `enable` installs the hook into `<home>/hook/` and points settings there.
- A hook entry from the earlier claude-monitor is recognised and replaced, not duplicated.
- `stop` checks the pid really belongs to a bentham server before signalling it.
- If the port you ask for is taken, the server exits and says so in `monitor.out`.

## Choosing agents

`enable` and `disable` take agent flags. With none, the agent is Claude Code. Naming other agents only changes `agents.json` and takes effect within seconds.

| Flag | What gets watched | What you do |
|---|---|---|
| (none) / `--claude` | hooks, transcript, OTLP telemetry, processes, connections | restart Claude Code |
| `--kiro` | the newest `~/.kiro/sessions/cli/*.jsonl`, processes, connections | nothing |
| `--ollama` | a proxy on 11435 to Ollama on 11434: model, tokens, tokens per second | set `OLLAMA_HOST=127.0.0.1:11435` in the client |
| `--lmstudio` | a proxy on 1235 to LM Studio on 1234 | point the client at `http://127.0.0.1:1235/v1` |
| `--gpt` | a proxy on 8788 to `https://api.openai.com`, for any OpenAI-style client | set `OPENAI_BASE_URL=http://127.0.0.1:8788/v1` |

Limits: the ChatGPT web and desktop apps cannot be hooked (only their processes and connections can show). A proxy sees only traffic you route through it. Kiro's session format was read from sessions on one machine; it is not a documented interface.

## Wiring settings by hand

Skip this if you use `enable`. Merge into `~/.claude/settings.json`, keeping your other keys (use the real path of the installed hook):

```json
{
  "hooks": {
    "PreToolUse":  [{ "matcher": "", "hooks": [{ "type": "command", "command": "python3 <home>/hook/hook.py" }] }],
    "PostToolUse": [{ "matcher": "", "hooks": [{ "type": "command", "command": "python3 <home>/hook/hook.py" }] }]
  },
  "env": {
    "CLAUDE_CODE_ENABLE_TELEMETRY": "1",
    "OTEL_LOGS_EXPORTER": "otlp",
    "OTEL_EXPORTER_OTLP_PROTOCOL": "http/json",
    "OTEL_EXPORTER_OTLP_ENDPOINT": "http://127.0.0.1:7777",
    "OTEL_LOGS_EXPORT_INTERVAL": "2000"
  }
}
```

The hook always exits 0, so it cannot block a tool call. If you change the port, change `OTEL_EXPORTER_OTLP_ENDPOINT` to match. Not included on purpose: `statusLine` (it would replace your status line) and `OTEL_LOG_TOOL_DETAILS` (it would put tool arguments into the telemetry).

## Optional: file access from the kernel

```
strace.sh <claude pid>
```

You run this yourself (in `collectors/`). It attaches `strace -f` to the Claude process and appends file opens for writing, execs, unlinks and renames to the spool. Attaching may need `sudo` or `kernel.yama.ptrace_scope=0`. The server never starts it.
