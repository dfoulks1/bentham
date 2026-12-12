---
type: Reference
title: configuration
description: Every setting, where it can be set, and in what order they win.
tags:
- bentham
status: draft
generated:
  by: claude-code/claude-sonnet-5-5
  at: 2026-12-12T19:36:41Z
---

# Configuration

bentham needs no configuration to run. Everything below is optional.

## Precedence

A setting can come from four places. The first that has a value wins:

1. a **command-line flag** (`--db`, `--port`, `--config`)
2. an **environment variable** (`BENTHAM_DB` and the others)
3. the **config file** (TOML)
4. the **built-in default**

## The config file

Optional. The server looks for `$BENTHAM_CONFIG`, else `~/.config/bentham/config.toml` (honouring `XDG_CONFIG_HOME`). Pick another file with `--config FILE`. A missing file is fine. An unknown key, bad TOML or a value of the wrong type is an error that names the file, so a typo never silently does nothing.

```toml
[server]
port = 7777

[storage]
db = "/srv/bentham/monitor.db"
```

## `bentham setup`

Prints the configuration in effect right now as a commented TOML template: every option, what it means, where its current value came from (flag, env, file, default) and which variable or flag overrides it. Options still at their default are commented out, so a file saved from this output pins only what you chose.

```
bentham setup                         # look
bentham setup > ~/.config/bentham/config.toml     # keep it
bentham --db /tmp/x.db setup          # see what a flag would change
```

The full table of options is in the configuration reference section, generated from the code.

## The database

`--db PATH` (or `BENTHAM_DB`, or `storage.db`) chooses the SQLite file. It is created, with its schema, on first start, mode 0600. WAL journalling and `synchronous=NORMAL` are fixed in code.

- **Backup:** with the server stopped, copy `monitor.db`; or while it runs, `sqlite3 monitor.db ".backup out.db"`. Copying only the main file of a running WAL database can miss recent writes.
- **Size:** there is no retention setting yet. `bentham clear` deletes every event (the layout and preferences are kept).
- **Moving it:** stop the server, move the file, point `--db` or `storage.db` at it, start.

## The hook and the spool

The hook runs inside Claude Code's environment under the system `python3`. It cannot read the config file (the system Python may be 3.10, without a TOML parser). So when the spool path in effect is not the default, `bentham enable` writes it into the hook command as `BENTHAM_SPOOL=...`. If you change `storage.home` or `storage.spool` later, run `bentham enable` again so the hook agrees with the server.

## agents.json

Per-agent overrides in `<home>/agents.json`, merged over the defaults and read live (no restart). Fields: `enabled`, `match` (process names to watch), `sessions` (Kiro's session folder), `proxy` (`listen` port and `upstream` URL). A custom agent can be defined here too.

```json
{ "kiro": { "enabled": true, "match": ["kiro-cli", "kiro-cli-chat"] },
  "ollama": { "enabled": true, "proxy": { "listen": 11435, "upstream": "http://127.0.0.1:11434" } } }
```

## Preferences set in the UI

The theme (dark, bright or system) and the dashboard layout (tile order, size, folded state) are stored in the database, not in the config file. See the web UI section.
