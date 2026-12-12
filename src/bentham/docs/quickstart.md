---
type: Playbook
title: quickstart
description: Install, hook up Claude Code, start the server, open the dashboard.
tags:
- bentham
status: draft
generated:
  by: claude-code/claude-sonnet-5-5
  at: 2026-12-12T19:36:41Z
---

# Quick start

## Install and run

From a checkout (this is the supported route today):

```
uv sync
uv run bentham up
```

`uv sync` creates `.venv` from `uv.lock`. Once the package is published to PyPI the same will work with no checkout: `uvx bentham up`. It is not published yet.

`up` does two things: `enable` (adds the hook and the telemetry settings to `~/.claude/settings.json`, after saving a timestamped backup) and `start` (runs the server in the background).

Open `http://127.0.0.1:7777`.

**Restart Claude Code** after the first `enable`. Hooks and environment variables are read at session start.

## Check it

```
bentham status
```

shows whether the settings are enabled, whether the server is running and answering, which agents are on, the database path and size, and the config file in use.

## Undo it

```
bentham down
```

stops the server and removes exactly what `enable` added, restoring any value it replaced. Restart Claude Code afterwards. Your data stays in the data directory until you delete it.

## Other agents

```
bentham enable --kiro --ollama --lmstudio --gpt
```

See the command-line section for what each one watches.
