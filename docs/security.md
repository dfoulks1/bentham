Status: DRAFT (AI-generated, unreviewed). Written by Claude Sonnet 5.5 (`claude-sonnet-5-5`), 2026-12-11.

# Alerts, redaction, and what the guarantee is

Back to the [overview](../README.md).

## The limit

The monitor watches from outside the agent, so the agent cannot quietly edit what it records. But it runs as your user, and so does the agent. A process with your permissions could stop the monitor, edit its files, or edit the settings that feed it. Three things help:

- the rule `self-tamper` alerts when a tool call touches the monitor's folder or Claude's own settings;
- the `coverage-gap` rule alerts when the transcript shows a tool call that never reached the hooks (hooks off, failing or bypassed);
- the source heartbeat in the audit tile shows when a source goes quiet.

None of these can stop a determined process. For a stronger guarantee, run the monitor as a different user, or record from the kernel with `auditd` or `strace` (`collectors/strace.sh`). A monitor shows what its sources saw; it does not prove nothing else happened.

## Alert rules

Defined in `rules.js`, checked as each event is logged. Severities: high, medium, low, info.

| Rule | Fires when |
|---|---|
| `sensitive-path` | a tool call or command names an Ansible Vault file, eyaml file, `.env`, SSH keys, a GPG keyring, AWS credentials, or a token or credential file |
| `self-tamper` | a tool call touches the monitor folder, `~/.claude/settings*.json`, `~/.claude/hooks` or `CLAUDE.md` |
| `write-outside-project` | Edit or Write targets a path outside the hook's working directory (scratch under `/tmp/claude-*` is allowed) |
| `risky-command` | a shell command matches: git push, commit or destructive git; `sudo`; recursive or forced delete; a pipe into a shell; decrypting secrets; network tools; chmod or chown; encoded or inline code; environment dumps; persistence or detaching; kill; docker, terraform apply or ansible-playbook |
| `background` | a tool call is detached into the background |
| `tool-failed` | a PostToolUse says the call failed |
| `outbound-connection` | a network tool (`curl`, `ssh`, `git` and similar) under an agent opens a non-loopback connection |
| `coverage-gap` | the transcript saw tool calls the hooks never reported |
| `permission-rejected` | an OTLP record contains a rejected permission decision |

Rules are pattern matching and will miss things and flag harmless ones. Kiro's tool names (`shell`, `read`, `write`) are mapped to the Claude names the rules use.

## What gets redacted

`redact.js` runs before anything is written:

- command arguments after `--token`, tokens that start `s.` (20 or more characters), `ENC[...]` blobs, and `password=`, `secret=`, `api_key=`, `token=` values become `[REDACTED]`;
- strings are cut to 400 characters;
- tool inputs lose their bodies (`content`, `new_string`, `old_string`, `newStr`, `oldStr`, `edits` and similar), so a file the agent writes shows its path, not its text;
- tool responses are never logged, only whether the call succeeded.

The LLM proxy reads only the request's `model` and `stream` fields and the token counts in the reply. Prompts, replies and `Authorization` headers are not logged. It does forward everything to the upstream unchanged.

This is pattern matching: a secret in an unusual form will get through. Treat `events.jsonl` as sensitive. The monitor creates it mode 0600 and never serves it, except through the export and event endpoints on `127.0.0.1`, so do not expose the port. OTLP payloads are stored as received; by default Claude Code does not put prompts or tool arguments in telemetry.
