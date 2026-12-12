#!/usr/bin/env node
// Claude Code hook command: reads the hook JSON on stdin, appends one redacted line to the spool. Never blocks (exit 0).
const fs = require('fs'), path = require('path'), os = require('os');
// Same default as paths.py: the server drains this spool into the database.
const home = process.env.BENTHAM_HOME || path.join(process.env.XDG_DATA_HOME || path.join(os.homedir(), '.local', 'share'), 'bentham');
const SPOOL = process.env.BENTHAM_SPOOL || path.join(home, 'spool.jsonl');
const { redact, safeInput } = require('./redact');
let s = ''; process.stdin.on('data', (c) => (s += c)).on('end', () => {
  try {
    const h = JSON.parse(s);
    const ev = { t: Date.now(), src: 'hook', kind: h.hook_event_name, session: h.session_id, cwd: h.cwd, tool: h.tool_name, tool_use_id: h.tool_use_id, duration_ms: h.duration_ms, input: safeInput(h.tool_input) };
    // Docs: a failed call's tool_response is an error string; success is an object. Never log the body.
    if (h.hook_event_name === 'PostToolUse') ev.ok = typeof h.tool_response === 'object' && !(h.tool_response?.is_error || h.tool_response?.error);
    fs.mkdirSync(path.dirname(SPOOL), { recursive: true, mode: 0o700 });
    fs.appendFileSync(SPOOL, JSON.stringify(ev) + '\n', { mode: 0o600 });
  } catch {}
  process.exit(0);
});
