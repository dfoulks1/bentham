---
type: Reference
title: security
description: Alert rules, redaction, and what the guarantee is.
tags:
- bentham
status: draft
generated:
  by: claude-code/claude-sonnet-5-5
  at: 2026-12-12T19:36:45Z
---

# Alerts, redaction and the guarantee

## The limit

bentham watches from outside the agent, so the agent cannot quietly edit what it records. But it runs as your user, and so does the agent. A process with your permissions could stop it, edit its files, or edit the settings that feed it. Three things help:

- the rule `self-tamper` alerts when a tool call touches bentham's own files or Claude's settings;
- the `coverage-gap` rule alerts when the transcript shows a tool call that never reached the hooks (hooks off, failing or bypassed);
- the source heartbeat in the audit tile shows when a source goes quiet.

None of these can stop a determined process. For a stronger guarantee, run bentham as a different user, or record from the kernel with `auditd` or `strace`. A monitor shows what its sources saw; it does not prove nothing else happened.

The Stop button in the UI is as strong as anything else that runs as you: it is guarded against other web pages (see the HTTP API section), not against a process with your permissions.

## Alert rules

Defined in `rules.py`, checked as each event is stored. Severities: high, medium, low, info.

| Rule | Fires when |
|---|---|
| `sensitive-path` | a tool call or command names an Ansible Vault file, eyaml file, `.env`, SSH keys, a GPG keyring, AWS credentials, or a token or credential file |
| `self-tamper` | a tool call touches bentham's package or data directory, `~/.claude/settings*.json`, `~/.claude/hooks` or `CLAUDE.md` |
| `write-outside-project` | Edit or Write targets a path outside the hook's working directory (scratch under `/tmp/claude-*` is allowed) |
| `risky-command` | a shell command matches: git push, commit or destructive git; `sudo`; recursive or forced delete; a pipe into a shell; decrypting secrets; network tools; chmod or chown; encoded or inline code; environment dumps; persistence or detaching; kill; docker, terraform apply or ansible-playbook |
| `background` | a tool call is detached into the background |
| `tool-failed` | a PostToolUse says the call failed |
| `outbound-connection` | a network tool (`curl`, `ssh`, `git` and similar) under an agent opens a non-loopback connection |
| `coverage-gap` | the transcript saw tool calls the hooks never reported |
| `permission-rejected` | an OTLP record contains a rejected permission decision |

Rules are pattern matching and will miss things and flag harmless ones. Kiro's tool names (`shell`, `read`, `write`) are mapped to the Claude names the rules use.

## What gets redacted

`redact.py` runs before anything is stored (the hook uses the same file):

- command arguments after `--token`, tokens that start `s.` (20 or more characters), `ENC[...]` blobs, and `password=`, `secret=`, `api_key=`, `token=` values become `[REDACTED]`;
- strings are cut to 400 characters;
- tool inputs lose their bodies (`content`, `new_string`, `old_string`, `newStr`, `oldStr`, `edits` and similar), so a file the agent writes shows its path, not its text;
- tool responses are never logged, only whether the call succeeded.

The LLM proxy reads only the request's `model` and `stream` fields and the token counts in the reply. Prompts, replies and `Authorization` headers are not stored. It forwards everything to the upstream unchanged.

This is pattern matching: a secret in an unusual form will get through. Treat the database as sensitive. It is created mode 0600 in a 0700 directory and is never served as a file; its contents are reachable only through the API on `127.0.0.1`, so do not expose the port. OTLP payloads are stored as received; by default Claude Code does not put prompts or tool arguments in telemetry.

## Your own rules

Beyond the built-in rules, you can add rules that fire when an agent runs a command or edits a file you care about (see the Rules page in the web UI, or `GET/POST /api/rules`). A file rule watches edit tools only by default (Edit, Write, NotebookEdit, MultiEdit); set it to any tool and it also fires when a shell command names the path. A call seen by both the hook and the transcript alerts once. Custom rules are advisory like the rest: they report what the sources saw and cannot block a call.
