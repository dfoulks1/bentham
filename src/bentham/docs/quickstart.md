---
type: Playbook
title: quickstart
description: From nothing to a working dashboard in five minutes, what to expect, and what to do when it does not work.
tags:
- bentham
status: draft
generated:
  by: claude-code/claude-sonnet-5-5
  at: 2026-12-12T19:36:41Z
---

# Quick start

Five minutes from nothing to your first event on screen. You will install Bentham, check that it works without waiting for anything, watch a real Claude Code session, and write your first alert rule.

## Before you start

You need:

- **Linux.** The process and network views read `/proc`. Other systems are untested.
- **Python 3.10 or later** as `python3` on your `PATH`. Claude Code runs Bentham's hook with it.
- **[uv](https://docs.astral.sh/uv/)**, which runs and installs Bentham.
- **Claude Code**, the agent Bentham watches by default (others are optional, see the end).
- A web browser.

Bentham needs no account, no network and no configuration. Everything stays on your machine.

## What it will change

Read this first, because Bentham edits a file you care about. `bentham up` does these things and nothing else:

| What | Where | Undone by |
|---|---|---|
| Adds a hook to `PreToolUse` and `PostToolUse` | `~/.claude/settings.json` | `bentham down` |
| Points Claude Code's telemetry at your own machine (`http://127.0.0.1:7777`) | the `env` block of the same file | `bentham down` |
| Copies the hook script | `~/.local/share/bentham/hook/` | deleting the folder |
| Creates a SQLite database of events | `~/.local/share/bentham/monitor.db` | `bentham clear`, or deleting it |
| Starts a server on `127.0.0.1:7777` (local only) | a background process | `bentham stop` |

Before it edits `settings.json` it saves a copy next to it (`settings.json.bak-bentham-<time>`). If you already export telemetry to somewhere else, Bentham replaces those values while it is on and `bentham down` puts yours back.

To see the exact edit first, run `bentham enable --dry-run`: it prints the difference and changes nothing.

The hook only appends one line to a file and always exits 0. It cannot block a tool call, and it works while the server is stopped (events wait in a spool file and load when the server starts).

## Step 1: install and start

```
uvx bentham up
```

> Bentham is not on PyPI yet. Until its first release, run it from a checkout: `git clone https://github.com/dfoulks1/bentham && cd bentham && uv sync && uv run bentham up`. Every `bentham` command below works the same either way (in a checkout, put `uv run` in front).

You should see:

```
backup: /home/you/.claude/settings.json.bak-bentham-20261212-150559
enabled in /home/you/.claude/settings.json (port 7777). Restart Claude Code to pick it up.
started pid 48213: http://127.0.0.1:7777
```

(There is no `backup:` line if you had no `settings.json`.) If the port is taken you get a plain message instead, and nothing is left running: pick another, for example `bentham up --port 7778`.

## Step 2: check that it works

```
bentham check
```

This sends a test event through the same hook Claude Code will run, and waits for it to arrive. You should see:

```
ok   hook installed (/home/you/.local/share/bentham/hook/hook.py)
ok   Claude Code settings point at it (/home/you/.claude/settings.json)
ok   server answering (http://127.0.0.1:7777)
ok   hook ran
ok   event reached the database in 0.3 s (hook, spool, server, database)
Everything between Claude Code's hook and this dashboard works. Open http://127.0.0.1:7777
```

If a line says `FAIL`, the line under it says what to run. Fix it, then run `bentham check` again.

Now open **http://127.0.0.1:7777**. The page says it is waiting for the first event from Claude Code. That is correct even after `bentham check`: the test event proves the wiring, but it is not Claude Code. `bentham status` agrees (`hooks: no event yet`).

## Step 3: restart Claude Code and use it

Claude Code reads hooks when a session starts, so **quit it and start a new session**. Ask it for something that uses tools, for example "list the files in this folder and tell me what the biggest one is".

Within a second or two the waiting note disappears and the page fills in. In your first minute, look at:

- **The tiles across the top:** tool calls, alerts, files touched, output tokens, and a rate. They count what has happened since the page opened and since the database began.
- **Session audit:** what the agent ran, what it wrote and read, and which hosts its tools contacted, in one place.
- **Alerts:** anything the built-in rules flagged. Reading a file that looks like a secret, a `git push`, or a command that touches Bentham itself will each show here.
- **Click any row** to open the full event.
- **Tabs** (Overview, Tokens, Security, Activity) group the same tiles by what you are asking.
- **The icons** at the top right: search, security rules, theme, help, and the power button for restart and stop. Hover for the name.

## Step 4: search what happened

Click the magnifier. Type `tool:Bash` to see every shell command, `severity:high` for the serious alerts, or any word to search the text of everything recorded. Click a chip under "Narrow by" to add a filter, and use the time range to widen or narrow the window. The charts follow the same search. See [Events, database and search](events-and-search.md) for the query syntax.

## Step 5: write your first alert

Say you never want an agent editing your `.env` files without you knowing.

1. Click the shield icon (Rules).
2. Name it `no env edits`. Watch for **a file being edited**. Match **glob**. Pattern `*.env`. Level **high**.
3. Press the search icon (Try). It runs the rule over your recent tool calls and tells you how many it would have matched, so you know it is not too broad or too narrow. Then press the plus icon to save.
4. Ask Claude Code to create a file called `/tmp/try/prod.env`.

A high alert named `custom:no env edits` appears within a second. The rule is live from the next tool call with no restart, and it fires once even though two sources (the hook and the transcript) both see the call. You can also watch for a command (`git push`, say): choose **a command being run** instead.

## Day to day

- `bentham status` shows what is on, whether the server is answering, and when the hook last reported.
- After a reboot, run `bentham start`. Nothing is lost while it is stopped: the hook keeps spooling and the server loads the backlog.
- Restart or stop it from the web UI (the power icon) or the terminal (`bentham restart`, `bentham stop`).
- The database grows until you run `bentham clear`. There is no retention setting yet.
- To keep the database somewhere else, see [Configuration](configuration.md) (`--db`, and `bentham setup` to print your settings).

## If nothing shows up

Work down this list. It stops at the first thing that is wrong.

1. **Run `bentham check`.** It names the broken link and the fix. If it passes, Bentham works and the problem is Claude Code not calling the hook (steps 2 to 4).
2. **Did you restart Claude Code?** A session that was open when you ran `bentham up` never loaded the hook. Quit it and start a new one. `bentham status` shows `hooks: no event yet` until the first one arrives.
3. **Is it the right Claude Code?** Bentham edits `~/.claude/settings.json`. If you start Claude Code with another settings location, run `bentham enable --settings PATH`.
4. **Is the server up?** `bentham status` should say `running` and `answering`. If not, `bentham start`. If the port is busy it says so: use `bentham up --port 7778`.
5. **Tool calls but no tokens or API requests?** Those come from the transcript and Claude Code's telemetry, which need the same restart. Tool calls come first.
6. **Still stuck?** `bentham logs -f` follows what the database receives, and [Limits and troubleshooting](troubleshooting.md) has a symptom table.

## Undo it

```
bentham down
```

This stops the server and removes exactly what `up` added, restoring any values it replaced. Restart Claude Code afterwards. Your events stay in `~/.local/share/bentham` until you delete that folder.

## What next

- [Configuration](configuration.md): the database path, the port, a config file.
- [Alerts, redaction and the guarantee](security.md): what the built-in rules catch, what is stored, and what Bentham cannot promise. Read this before you rely on it.
- [Command line](cli.md) and [HTTP API](http-api.md): everything else.
- **Other agents:** `bentham enable --kiro --ollama --lmstudio --gpt` also watches those. See the command-line section for what each one records.
