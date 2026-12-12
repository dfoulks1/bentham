Status: DRAFT (AI-generated, unreviewed). Written by Claude Sonnet 5.5 (`claude-sonnet-5-5`), 2026-12-12.

# bentham

A local, read-only dashboard for watching an AI coding agent from outside it: tool calls, files, processes, connections, token use, and alert rules. Events live in SQLite; the server is async Python (Quart).

```
uv sync
uv run bentham up        # enable the Claude hook and start the server
```

Open `http://127.0.0.1:7777`, then restart Claude Code. `bentham down` undoes it. (`uvx bentham up` will work once the package is on PyPI; it is not published yet.)

## Documentation

The documentation is one source with two renderings:

- `bentham --docs` prints it (`--docs list` shows the sections; `--docs configuration` prints one);
- the dashboard's Help button shows it at `/help`.

It is built from the hand-written pages in `src/bentham/docs/` (an OKF bundle managed with `uvx bowerbird-mcp`), the Python docstrings and the JavaScript JSDoc comments, built at start-up and cached.

## Configuration in one breath

Flag, then environment variable, then optional TOML config file, then default. `bentham setup` prints the values in effect as a template. `--db PATH` chooses the database. See `bentham --docs configuration`.

## Layout

```
src/bentham/
  cli.py config.py app.py store.py search.py rules.py redact.py agents.py paths.py docs.py
  collectors/    procs net transcript kiro proxy (+ strace.sh)
  hook/hook.py   the Claude Code hook (standard library only)
  sql/           schema.sql and queries.sql (aiosql)
  static/        the dashboard: index.html, app.js, theme.js, icons.js, panels/
  docs/          the documentation bundle
tests/
```

Requirements: Python 3.10 or later, Linux, a browser. Tests: `uv run pytest`.
