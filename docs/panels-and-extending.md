Status: DRAFT (AI-generated, unreviewed). Written by Claude Sonnet 5.5 (`claude-sonnet-5-5`), 2026-12-11.

# Using the page, and extending it

Back to the [overview](../README.md). Event fields are in [events.md](events.md).

## Using the page

- **Tabs** group the tiles by topic: Overview (everything), Tokens, Security, Activity. Keys `1` to `4` switch.
- **Tiles** collapse when you click the header. **Collapse all** and **Expand all** act on every tile. Drag a tile by its header to move it; the layout is remembered in the browser. **Reset layout** restores the default.
- **Top tiles** show events per second, tool calls, background calls, live processes, alerts (high / medium), coverage gaps, file touches and output tokens, with sparklines where they make sense. Red means look.
- **Select a row** in any log tile. The page jumps to that tile's tab, highlights the row, and opens a report: all fields, the redacted input, the related events (the trigger of an alert, or the same call matched by `tool_use_id`), the events around it, and the raw JSON. `Up` and `Down` (or `j` and `k`) step through rows, `Esc` closes. **Open page** gives a permalink to `inspect.html#<n>`.
- **Filter** (`/`) hides rows that do not contain the text. The agent menu shows one agent only. **Pause** queues events until you resume.
- **Export** downloads the log as JSON Lines, a JSON array or CSV, for all events or one source, optionally only rows matching the filter.

Tiles:

| Group | Tile | Source |
|---|---|---|
| Security | Session audit | tool counts, files read and written, hosts contacted, alert counts, source heartbeat |
| Security | Alerts | [security.md](security.md) |
| Security | Network | `net` events |
| Tokens | Tokens per message, Cache size, Throughput, two gauges | transcript usage and proxy requests |
| Tokens | Token log, API requests | transcript, proxy, and OTLP `api_request` logs |
| Activity | Events per second, Tool calls and processes, Tool calls, Files, Processes, Raw | hooks, transcript, `/proc`, strace |

Cache size is `cache_read + cache_creation` tokens for a message. Tokens per second for Claude is output tokens over the gap since the previous message, so it includes tool time.

## Add a tile

Drop a file in `panels/`. The page loads it on the next refresh, with no restart. A file may export one tile or an array of tiles:

```js
// panels/slow-tools.js
import { esc, clock, addRow } from './_util.js';

export default {
  title: 'Slow tool calls',   // required
  group: 'Activity',          // which tab; default 'Other'
  order: 55,                  // default position, lower first
  size: 's',                  // 's' one column, 'm' two, 'l' full width
  render(body) {},           // optional, once, to build static UI
  onEvent(ev, body) {         // every event, live and replayed
    if (ev.src === 'hook' && ev.kind === 'PostToolUse' && ev.duration_ms > 5000)
      addRow(body, `${clock(ev.t)} <b>${esc(ev.tool)}</b> ${ev.duration_ms} ms`);
  },
};
```

- `addRow(body, html, cssClass, max)` prepends a selectable row. Selecting it opens the report for the event being handled.
- `esc()` any text from an event before it goes into HTML.
- Charts: `lineChart({ series: [...] })` takes several lines on one chart, each `{ name, color, values }` with an optional `dash`. `gauge()` and `spark()` are in `_chart.js`; shared time series are in `_series.js`.
- A tile that throws is logged to the browser console and does not stop the others. Files starting with `_` are helpers, not tiles.

## Add a source

Drop a file in `collectors/` that exports a function. The monitor loads every `.js` there at start and calls it with `emit`:

```js
// collectors/loadavg.js
module.exports = (emit) => setInterval(
  () => emit({ src: 'load', one: require('os').loadavg()[0] }), 5000).unref();
```

`emit(ev)` stamps `t` unless you supply one and appends to the log. Any program that appends a JSON line to `events.jsonl` works too, which is how `hook.js` and `strace.sh` work. Pass anything from a command line or tool input through `redact()` first.

## Add a rule

Add a function to `RULES` in `rules.js`. It receives each event and returns `[{ rule, severity, msg }]` or nothing. A hit becomes an `alert` event pointing back at its trigger. Restart the monitor to load it.

## Add an agent

Add an entry to `agents.json` (see [setup.md](setup.md#agentsjson)): a name, `match` process names, and optionally a `proxy`. Anything that appends events with an `agent` field gets its own filter entry in the page.

## Add a hook event

`hook.js` handles any hook event whose stdin is JSON, so add `Stop`, `SessionStart` or others to `settings.json` pointing at it. It records `tool`, `input`, `ok` and timing; extend it to capture other fields.
