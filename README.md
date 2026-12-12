Status: DRAFT (AI-generated, unreviewed). Written by Claude Sonnet 5.5 (`claude-sonnet-5-5`), 2026-12-11.

# bentham

A local, read-only dashboard for watching an AI coding agent from outside it: the tool calls it makes, the files it touches, the processes it starts, the connections it opens, its token use, and a set of alert rules that flag anything you would want to look at twice.

It is a tool for you, not for the agent. It is not an MCP server and the agent never calls it. Claude Code pushes events to it through hooks and telemetry; Kiro is read from its session files; Ollama, LM Studio and OpenAI-style APIs go through a logging proxy; every agent's processes and connections are read from `/proc`.

## What it can and cannot promise

It records what its sources saw, on your machine, outside the agent. It cannot prove nothing else happened: anything running as your user can stop or edit it, including the agent. For a stronger guarantee run it as another user or watch the kernel with `auditd` or `strace`. See [security.md](docs/security.md).

## Quick start

```
bentham up            # enable the Claude hooks and start the monitor
bentham enable --kiro --ollama     # also watch Kiro and Ollama
bentham status
```

Open `http://127.0.0.1:7777`. Restart Claude Code after the first `enable`. `bentham down` undoes it. Run `bentham --help` for every command. Without the wrapper, `node monitor.js` starts the server alone.

Requirements: Node 18 or later, Python 3 for the wrapper, Linux (the process and network collectors read `/proc`), a browser.

## What is where

```
bentham/
  bentham        wrapper: enable, disable, start, stop, status, logs, clear, up, down
  monitor.js            server: tails events.jsonl, runs collectors and rules, serves the page, receives OTLP
  rules.js              alert rules (edit to add your own)
  agents.js             which agents are watched; agents.json overrides the defaults
  hook.js               Claude Code hook command
  redact.js             strips secrets before anything is logged
  report.js             the expanded report for one event
  index.html style.css inspect.html    the dashboard and the standalone event page
  collectors/           procs.js net.js transcript.js kiro.js proxy.js strace.sh
  panels/               one file per tile (or group of tiles)
  docs/                 the pages below
  events.jsonl          the log (created on first run, mode 0600, never served)
```

## Documentation

| Page | Covers |
|---|---|
| [setup.md](docs/setup.md) | the wrapper, each agent, manual hooks and telemetry |
| [panels-and-extending.md](docs/panels-and-extending.md) | using the page, and adding a tile, a source or a rule |
| [events.md](docs/events.md) | the `events.jsonl` format |
| [security.md](docs/security.md) | the alert rules, redaction, and the limits of the guarantee |
| [troubleshooting.md](docs/troubleshooting.md) | limits and symptom-by-symptom checks |
| [status.md](docs/status.md) | what was verified, and what was not |
