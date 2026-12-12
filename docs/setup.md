Status: DRAFT (AI-generated, unreviewed). Written by Claude Sonnet 5.5 (`claude-sonnet-5-5`), 2026-12-11.

# Set up bentham

Back to the [overview](../README.md).

## The wrapper

`bentham` is one command for everything below. It needs no install: run it from its folder, or link it onto your `PATH` (`ln -s ~/local/bentham/bentham ~/bin/bentham`).

| Command | Does |
|---|---|
| `enable [--port N] [--dry-run]` | adds the hooks and telemetry settings for Claude Code to `~/.claude/settings.json` |
| `disable [--dry-run]` | removes exactly what `enable` added and restores any value it replaced |
| `start [--port N]`, `stop`, `restart`, `status` | run the monitor in the background; `status` also lists the agents |
| `logs [-n N]`, `clear` | follow or empty `events.jsonl` |
| `up`, `down` | `enable` + `start`, or `stop` + `disable` |

Details that matter:
- Every `enable` first copies `settings.json` to a timestamped `.bak-bentham-*` file.
- `--dry-run` prints the diff and changes nothing.
- The file is rewritten as 2-space JSON, so it may be reformatted. Settings that are not plain JSON are refused.
- Hooks and environment variables load at session start: restart Claude Code after `enable` or `disable`.
- `stop` checks the pid really is a bentham server before signalling it.

## Choosing agents

`enable` and `disable` take agent flags. With no flag the agent is Claude Code.

```
bentham enable --kiro --ollama --lmstudio --gpt
bentham disable --gpt
```

Naming agents only changes `agents.json`; it does not touch `settings.json`. The monitor reads that file every few seconds, so there is no restart.

| Flag | What gets watched | What you do |
|---|---|---|
| (none) / `--claude` | hooks, transcript, OTLP telemetry, processes, connections | restart Claude Code |
| `--kiro` | the newest `~/.kiro/sessions/cli/*.jsonl` (tool calls and results, and the stated purpose of each call), processes, connections | nothing |
| `--ollama` | a proxy on port 11435 to Ollama on 11434: model, tokens, real tokens per second | set `OLLAMA_HOST=127.0.0.1:11435` in the client |
| `--lmstudio` | a proxy on 1235 to LM Studio on 1234 | point the client at `http://127.0.0.1:1235/v1` |
| `--gpt` | a proxy on 8788 to `https://api.openai.com`, for any OpenAI-style client | set `OPENAI_BASE_URL=http://127.0.0.1:8788/v1` |

Limits:
- The ChatGPT web and desktop apps cannot be hooked. Only their processes and connections can show, and only if their process names are in `agents.json`.
- A proxy sees only traffic you route through it. A client that still talks to the real port is invisible to it.
- Kiro's file format was read from sessions on this machine. It is not a documented interface and may change.

### agents.json

Per-agent overrides, merged over the defaults in `agents.py`. Fields: `enabled`, `match` (process names to watch), `sessions` (Kiro's session folder), `proxy` (`listen` port and `upstream` URL). A custom agent can be defined here too. Example:

```json
{ "kiro": { "enabled": true, "match": ["kiro-cli", "kiro-cli-chat"] },
  "ollama": { "enabled": true, "proxy": { "listen": 11435, "upstream": "http://127.0.0.1:11434" } } }
```

## Wire up hooks and telemetry by hand

Skip this if you use `bentham enable`. It adds the tool-call, file and API-request data for Claude Code. Merge this into `~/.claude/settings.json` yourself (keep your existing keys):

```json
{
  "hooks": {
    "PreToolUse":  [{ "matcher": "", "hooks": [{ "type": "command", "command": "python3 /path/to/data-dir/hook/hook.py" }] }],
    "PostToolUse": [{ "matcher": "", "hooks": [{ "type": "command", "command": "python3 /path/to/data-dir/hook/hook.py" }] }]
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

Then restart Claude Code. Hooks and environment variables are read at session start.

- The hook command always exits 0, so it cannot block a tool call.
- With the monitor stopped, the hooks still append to `events.jsonl`, and the telemetry export fails quietly. Claude is not affected.
- If you change `PORT`, change `OTEL_EXPORTER_OTLP_ENDPOINT` to match.
- To remove it all: delete those keys and restart.

Not included on purpose: the `statusLine` setting (it would replace your status line) and `OTEL_LOG_TOOL_DETAILS` (off by default; it would put tool arguments into the telemetry).

### Optional: file access from the kernel

```
collectors/strace.sh <claude pid>
```

You run this yourself. It attaches `strace -f` to the Claude process and appends file opens for writing, execs, unlinks and renames to the log. Attaching may need `sudo` or `kernel.yama.ptrace_scope=0`. The monitor never starts it. Find the pid with `pgrep -a claude`.

