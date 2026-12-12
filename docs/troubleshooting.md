Status: DRAFT (AI-generated, unreviewed). Written by Claude Sonnet 5.5 (`claude-sonnet-5-5`), 2026-12-11.

# Limits and troubleshooting

Back to the [overview](../README.md).

## Limits

- `events.jsonl` has no rotation. Run `bentham clear` when it gets large.
- Two monitors on one log process every event twice and duplicate every alert. Run one. `bentham status` shows it.
- The transcript collectors follow only the newest session file. Two active sessions of one agent flip between them.
- The process and network collectors poll (500 ms and 1 s). A short process or connection between polls is missed, and a very short process may show as `[comm]`.
- Only your own processes' sockets are visible to the network collector.
- Line numbers (`_n`) are lines in the current log. Clearing the log restarts them.

## Checks

| Symptom | Check |
|---|---|
| Page says `disconnected` | the monitor is not running or the port differs: `bentham status` |
| Page loads, no tiles | browser console; `curl localhost:7777/panels.json` should list the panels |
| Processes tile empty | no process matches an enabled agent's `match` names: `pgrep -a claude`, or edit `agents.json` |
| Tool calls empty | hooks not in `settings.json`, or Claude Code not restarted after `enable` |
| API requests empty | look in Raw for `otlp`. If records arrive, the attribute layout differs from what `panels/otel.js` assumes |
| Tokens empty | the transcript view is live only: send a message |
| A proxy shows nothing | the client still uses the real port; point it at the proxy port ([setup.md](setup.md#choosing-agents)). `ss -ltn` should list the proxy port |
| A proxy port is in use | another program holds it; set a different `listen` in `agents.json` |
| Kiro shows nothing | `agents.json` must have `kiro.enabled`; the newest `*.jsonl` under `~/.kiro/sessions/cli` is read from its end, so only new activity appears |
| Coverage gaps climb | hooks are off, failing, or the monitor's log path differs from the hook's (`BENTHAM_LOG`) |

## Tests and shared logs

Set `BENTHAM_LOG` and `BENTHAM_AGENTS` to throwaway paths when testing, or you will write into the live log.
