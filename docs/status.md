Status: DRAFT (AI-generated, unreviewed). Written by Claude Sonnet 5.5 (`claude-sonnet-5-5`), 2026-12-11.

# Verification status

Back to the [overview](../README.md). Checked by the author on 2026-12-11, on dummy data and a throwaway log unless noted.

## Checked

- **Server:** page and static files, the panel list, 404 for `events.jsonl` and `../` paths, `/event/<n>`, `/export` in all three formats, the OTLP receiver.
- **Hooks:** redaction of a `--token` value and of a Write body; the `ok` flag for a failed PostToolUse. Live hook events reached the log in a real Claude Code session.
- **Alert rules:** each rule fired on a seeded event (vault read, self-tamper, write outside project, git push, background, failed tool, outbound connection, coverage gap). Two live rules fired on real commands in this session.
- **Page:** screenshots in headless Chrome of the overview, the Tokens and Security tabs, and the report modal.
- **Wrapper:** enable and disable round-tripped a settings file exactly (preserving other hooks and a conflicting env value); start, stop, restart, status; `--kiro`, `--ollama` and `--gpt` wrote `agents.json`.
- **Proxy:** against a mock server: Ollama NDJSON streaming, OpenAI-style JSON and SSE. Prompt text and an API key sent through it did not appear in the log.
- **Kiro:** a synthetic session file in the format read from real sessions on this machine produced tool-call and result events and the right alerts, with no false coverage gaps.

## Not checked

- Drag-and-drop reordering, the agent menu and the Export menu were not exercised in a browser. Collapse state and the layout are stored in the browser.
- The API requests tile against a real OTLP payload. Its attribute names come from the documentation and the `event.name` key is assumed.
- The proxies against a real Ollama, LM Studio or OpenAI server. Ollama is installed here but no request was sent to it.
- The Kiro collector against a live Kiro session. Process names for Kiro, ChatGPT and LM Studio in `agents.json` are guesses.
- `collectors/strace.sh`, never run.
- The network collector against a real outbound connection by a watched process.
- The page was only viewed in the browser's light theme in screenshots; the dark theme is the default.

Hook and telemetry field names are from the Claude Code documentation fetched 2026-12-11 (hooks, monitoring-usage, statusline). If a version renames fields, `hook.js` and `panels/otel.js` are the places to adjust.
