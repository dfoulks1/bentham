---
type: Reference
title: status
description: What was verified, how, and what was not.
tags:
- bentham
status: draft
generated:
  by: claude-code/claude-sonnet-5-5
  at: 2026-12-12T19:42:04Z
---

# Verification status

What was checked, how, and what was not. Checked on 2026-12-12 by the author (an AI model, `claude-sonnet-5-5`); no human has reviewed this yet.

## Checked

- **A first-run walk-through (2026-12-12):** the built wheel installed into a clean environment with an empty home, then `status`, `enable --dry-run`, `up`, `status`, `logs`, a second `start` on a busy port, `up` twice, a `settings.json` that is not plain JSON, an unknown command, no command, and the empty dashboard in a browser. It found and fixed: a busy port reported "started" while nothing served (the process stayed alive after the crash); `up` made a new settings backup every time even when nothing changed; `status` gave a new user no next step; the empty dashboard gave no hint. `bentham check` and the welcome note were added from it.

- **Automated tests (22, `uv run pytest`):** event storage, search and alerts; layout round trip and clamping; the hook script end to end (install, run, spool, database, redaction, garbage input exits 0); spool drain with a half-written line; the HTTP API; configuration precedence (flag, environment, file, default), a saved `setup` template reproducing its config, bad config files giving a plain error; the `--db` flag before and after a command; the request guard (foreign Host, missing header, foreign Origin); preferences; stop and restart flags; the documentation cache (same object on repeat, rebuild when a source file changes), `ETag` and `304`; `--docs` printing the same text as the server; every public Python name having a docstring.
- **Live, against the running server:** a hook event through the installed `hook.py`, the spool, the database and search; a restart from the API with an event stream held open (same pid, back in about a second); a stop signal ending the server with a dashboard connected.
- **In a real browser (headless Chrome, screenshots):** the dashboard with the icon header and theme switch; the Security tab; a tile saved at 140 px high shrinking far below its content and scrolling inside; the Help page in the bright theme with its contents list.

## Not checked

- Dragging a resize handle with a pointer, and double-click to reset. The saved size is applied correctly; the drag gesture itself was not driven.
- Clicking the theme switch, Restart and Stop in a browser. The server side of each is tested; the page code is not.
- Drag-and-drop reordering, the agent menu and the Export menu.
- The dark theme in a screenshot, and System following an operating-system change.
- The API requests tile against a real OTLP payload. Attribute names come from the documentation.
- The proxies against a real Ollama, LM Studio or OpenAI server; the Kiro collector against a live session (process names for Kiro, ChatGPT and LM Studio are guesses); `collectors/strace.sh`; the network collector against a controlled outbound connection.
- Python 3.10 (the code uses 3.10 features and the `tomli` fallback, but the suite ran on 3.12 only).
- Publishing to PyPI: the name `bentham` was unregistered when checked; nothing has been uploaded.

Hook and telemetry field names are from the Claude Code documentation fetched 2026-12-11 (hooks, monitoring-usage, statusline). If a version renames fields, `hook/hook.py` and `panels/otel.js` are the places to adjust.
