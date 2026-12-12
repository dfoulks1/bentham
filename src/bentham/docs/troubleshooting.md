---
type: Playbook
title: troubleshooting
description: Known limits and symptom-by-symptom checks.
tags:
- bentham
status: draft
generated:
  by: claude-code/claude-sonnet-5-5
  at: 2026-12-12T19:36:47Z
---

# Limits and troubleshooting

## Limits

- There is no retention setting yet: the database grows until you run `bentham clear`.
- Two servers on one database are not supported. Run one. `bentham status` shows it.
- The transcript collectors follow only the newest session file. Two active sessions of one agent flip between them.
- The process and network collectors poll (500 ms and 1 s). A short process or connection between polls is missed.
- Only your own processes' sockets are visible to the network collector.
- The dashboard loads the latest 500 events when it opens, and all search and chart queries run in the database, so a large history does not slow the page.

## Checks

| Symptom | Check |
|---|---|
| Not sure it works at all | `bentham check` tests the whole chain and says what to run if a link is broken |
| `bentham: port N is not available` | something else holds the port; `bentham up --port 7778` (it sets Claude Code's telemetry to the same port) |
| `hooks: no event yet` in `bentham status` | Claude Code was not restarted after `bentham up`, or it reads a different settings file (`bentham enable --settings PATH`) |
| The dashboard says it is waiting for the first event | the same: restart Claude Code, then run anything in it |
| Page says `disconnected` | the server is not running or the port differs: `bentham status` |
| Page loads, no tiles | browser console; `curl localhost:7777/panels.json` should list the panels |
| Processes tile empty | no process matches an enabled agent's `match` names: `pgrep -a claude`, or edit `agents.json` |
| Tool calls empty | hooks not in `settings.json`, or Claude Code not restarted after `enable` |
| Events stop after changing `storage.home` | run `bentham enable` again so the hook writes to the new spool |
| API requests empty | look in Raw for `otlp`. If records arrive, the attribute layout differs from what `panels/otel.js` assumes |
| Tokens empty | the transcript view is live only: send a message |
| A proxy shows nothing | the client still uses the real port; point it at the proxy port. `ss -ltn` should list it |
| A proxy port is in use | another program holds it; set a different `listen` in `agents.json` |
| Kiro shows nothing | `agents.json` needs `kiro.enabled`; the newest `*.jsonl` under `~/.kiro/sessions/cli` is read from its end, so only new activity appears |
| Coverage gaps climb | hooks are off or failing, or the hook and the server use different spool paths (`bentham setup` shows the server's) |
| `bentham: ... unknown option` | the config file has a key that is not in the configuration reference |
| Stop was pressed | run `bentham start` |
| Help page is stale | it rebuilds within a second of a source change; if not, restart the server |

## Tests and a second instance

Set `BENTHAM_HOME` to a throwaway directory (or `--db` and `BENTHAM_SPOOL`) when testing, or you will write into the live database. Run the tests with `uv run pytest`.
