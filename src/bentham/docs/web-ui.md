---
type: Guide
title: web ui
description: 'The dashboard: tabs, tiles, resizing, theme, the service menu, export and the event drawer.'
tags:
- bentham
status: draft
generated:
  by: claude-code/claude-sonnet-5-5
  at: 2026-12-12T19:36:43Z
---

# The web UI

Open `http://127.0.0.1:7777` (or the port you chose).

## Header

| Control | Does |
|---|---|
| agent menu | show one agent's rows only |
| filter box (`/`) | hide rows that do not contain the text, in every tile |
| Pause / Resume | hold the live stream; events queue and show when you resume |
| Clear view | empty every tile on screen (the database is untouched) |
| Collapse all / Expand all | fold or unfold every tile |
| Reset layout | forget every saved order, size and fold |
| Help | this documentation |
| theme | Dark, Bright or System |
| Service | status, Restart, Stop |
| Export | download events |

## Tabs and tiles

**Overview** shows every tile. Each other tab (`Tokens`, `Security`, `Activity`) shows the tiles of one topic. Keys `1` to `9` switch tabs.

A tile has a header (click to fold, drag to reorder) and a body of rows, newest first. Click a row to open the **event drawer**: facts, redacted input, related events, nearby events and the raw JSON. `j`/`k` or the arrow keys step through rows; `Esc` closes.

## Resizing and layout

Each tile has a handle in its bottom-right corner. Drag it: the width snaps to whole grid columns, the height is free (60 to 4000 px). Double-click the handle to return that tile to its default size.

Order (drag a header), size and folded state are saved in the **database**, one row per tile, so they survive a browser change and a restart. A tile is saved under its title. The first time you open the page after upgrading from the browser-only layout, the old layout is imported once.

## Theme

The Theme menu offers Dark, Bright and System (follow the operating system). The choice is stored in the database and cached in the browser so a page never flashes the wrong colours.

## Service menu

Shows the server's pid, version, uptime, event count and database path and size.

- **Restart** asks for confirmation, then restarts the server in the same process (same pid, same port). The page waits for it to come back and reloads.
- **Stop** asks for confirmation, then ends the server. The page cannot start it again: run `bentham start` from a terminal.

These controls only work from the dashboard on this machine: the server refuses state-changing requests that do not carry the `X-Bentham` header from its own pages (see the security section).

## Help

`/help` shows this documentation, one section per page, with a contents list. The text is the same as `bentham --docs`. It is generated when the server starts, rebuilt if the sources change, and cached, so it stays fast.

## Export

The Export menu downloads events as JSON Lines, a JSON array or CSV, optionally limited to one source or to rows matching the filter text.

## Search and charts

The magnifier icon opens `/explore`. Type a query (the same syntax as the filter box: `tool:Bash severity:high rm -rf`), pick a time range, and the page shows matching events, two charts (events by source, tokens in and out) and facet chips. Click a chip to add that value to the query. Click a row to see the full stored event. The query and range live in the page address, so a search can be bookmarked.

## Rules

The shield icon opens `/rules`. It lists the built-in alert rules with the patterns they use and how often each fired in the last 7 days. Below that you can add your own: watch for **a command being run** or **a file being edited**, matching by `contains`, `glob` (files) or `regex`, at a level you choose. Try runs the rule against your recent tool calls before you save it. Custom rules are stored in the database, take effect on the next tool call, and raise alerts named `custom:<name>`. Regular expressions run on the server for every tool call, so keep them simple.
