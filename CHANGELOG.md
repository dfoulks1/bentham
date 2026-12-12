# Changelog

## 0.1.0

First release. AI-generated, unreviewed (Claude Sonnet 5.5).

- A local, read-only dashboard for watching AI coding agents: tool calls, files, processes, connections, tokens, alerts.
- Events in SQLite (WAL, FTS5 search). Queries live in `sql/queries.sql` (aiosql). Async server (Quart).
- Claude Code hook in standard-library Python; no Node needed.
- Configuration: flag, environment variable, optional TOML file, default. `bentham setup` prints the template. `--db`, `--config`.
- Documentation from one source for `bentham --docs` and the `/help` pages (pages, Python docstrings, JSDoc), cached.
- Dashboard: icon controls, dark/bright/system theme, resizable tiles saved in the database, service stop and restart.
- `bentham check` tests the whole chain (hook, spool, server, database) with a test event, and says what to run when a link is broken.
- A busy port now fails plainly; `start` waits until the server answers as the process it started.
- The dashboard shows a welcome note until the first Claude Code event arrives.
- Search and charts page (`/explore`); security rules page (`/rules`) with your own command and file rules.
