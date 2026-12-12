---
type: Guide
title: overview
description: What bentham is, what it records, and what it cannot promise.
tags:
- bentham
status: draft
generated:
  by: claude-code/claude-sonnet-5-5
  at: 2026-12-12T19:36:40Z
---

# Overview

bentham is a local, read-only dashboard for watching an AI coding agent from outside it: the tool calls it makes, the files it touches, the processes it starts, the connections it opens, its token use, and a set of alert rules that flag anything you would want to look at twice.

It is a tool for you, not for the agent. It is not an MCP server and the agent never calls it. Claude Code pushes events through hooks and telemetry; Kiro is read from its session files; Ollama, LM Studio and OpenAI-style APIs go through a logging proxy; every watched agent's processes and connections are read from `/proc`.

## What it can and cannot promise

It records what its sources saw, on your machine, outside the agent. It cannot prove nothing else happened: anything running as your user can stop or edit it, including the agent. For a stronger guarantee run it as another user, or watch the kernel with `auditd` or `strace`. See the security section.

## How it fits together

```
Claude hook (hook.py) --> spool file --\
transcripts, Kiro files ---------------+--> server (Quart) --> SQLite database --> dashboard, search, charts, export
/proc: processes, sockets -------------+        |
LLM proxies, OTLP receiver ------------/        +--> alert rules --> alert events (same database)
```

- **Every source** ends at one function, which stores the event, publishes it to open dashboards and runs the alert rules.
- **The database** (SQLite, file `monitor.db`) is the only store. There is no log file to rotate.
- **The hook** is a small Python script. It appends one redacted line to a spool file and exits; the server drains the spool into the database. If the server is down, events wait in the spool and load when it starts.
- **The documentation** you are reading is generated from one source: the hand-written pages, the Python docstrings and the JavaScript JSDoc comments. `bentham --docs` prints it and the Help page shows it.

## Requirements

Python 3.10 or later and Linux (the process and network collectors read `/proc`). A browser for the dashboard. No Node.

## Where things are

Everything lives in one data directory (mode 0700), by default `~/.local/share/bentham`:

| File | Holds |
|---|---|
| `monitor.db` (+ `-wal`, `-shm`) | the database: events, search index, layout, preferences |
| `spool.jsonl` | events the hook has written and the server has not loaded yet |
| `hook/` | the installed copy of the hook, so settings never point into a pruned `uvx` cache |
| `agents.json` | per-agent overrides, read live |
| `enabled.json`, `monitor.pid`, `monitor.out` | what `enable` changed, the background server's pid and port, its output |
