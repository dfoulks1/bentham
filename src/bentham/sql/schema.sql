-- One row per event. `n` is the stable event id (it was the events.jsonl line number before the database).
-- Hot fields are columns so queries can use indexes; the whole event is kept as JSON in `data`.
CREATE TABLE IF NOT EXISTS events (
  n           INTEGER PRIMARY KEY AUTOINCREMENT,
  t           INTEGER NOT NULL,            -- epoch milliseconds
  src         TEXT    NOT NULL,            -- hook | transcript | proc | net | alert | llm | otlp | strace
  kind        TEXT,
  agent       TEXT,
  tool        TEXT,
  session     TEXT,
  tool_use_id TEXT,
  pid         INTEGER,
  ok          INTEGER,                     -- 1 / 0 / NULL
  ref         INTEGER,                     -- alerts: the event n that triggered it
  rule        TEXT,
  severity    TEXT,
  summary     TEXT    NOT NULL DEFAULT '', -- command, path or message: what a human searches for
  data        TEXT    NOT NULL             -- full event, JSON
);
CREATE INDEX IF NOT EXISTS events_t        ON events (t);
CREATE INDEX IF NOT EXISTS events_src_t    ON events (src, t);
CREATE INDEX IF NOT EXISTS events_tool_t   ON events (tool, t);
CREATE INDEX IF NOT EXISTS events_tuid     ON events (tool_use_id);
CREATE INDEX IF NOT EXISTS events_rule_t   ON events (rule, t);

-- Full-text search over the human-readable columns.
CREATE VIRTUAL TABLE IF NOT EXISTS events_fts USING fts5(
  summary, tool, kind, rule,
  content = 'events', content_rowid = 'n', tokenize = 'unicode61 remove_diacritics 2'
);
CREATE TRIGGER IF NOT EXISTS events_ai AFTER INSERT ON events BEGIN
  INSERT INTO events_fts (rowid, summary, tool, kind, rule) VALUES (new.n, new.summary, new.tool, new.kind, new.rule);
END;
CREATE TRIGGER IF NOT EXISTS events_ad AFTER DELETE ON events BEGIN
  INSERT INTO events_fts (events_fts, rowid, summary, tool, kind, rule) VALUES ('delete', old.n, old.summary, old.tool, old.kind, old.rule);
END;

-- Dashboard layout: one row per widget. w = grid columns spanned, h = body height in px (NULL = default).
CREATE TABLE IF NOT EXISTS widget_layout (
  widget    TEXT PRIMARY KEY,
  w         INTEGER,
  h         INTEGER,
  pos       INTEGER,
  collapsed INTEGER NOT NULL DEFAULT 0,
  updated   INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);

-- Alert rules the user defines: "tell me when an AI runs this command or edits that file".
CREATE TABLE IF NOT EXISTS custom_rules (
  id       INTEGER PRIMARY KEY AUTOINCREMENT,
  name     TEXT    NOT NULL UNIQUE,
  kind     TEXT    NOT NULL CHECK (kind IN ('command', 'file')),
  match    TEXT    NOT NULL DEFAULT 'contains' CHECK (match IN ('contains', 'glob', 'regex')),
  pattern  TEXT    NOT NULL,
  scope    TEXT    NOT NULL DEFAULT 'edit' CHECK (scope IN ('edit', 'any')),  -- file rules: edit tools only, or any tool and shell mention
  severity TEXT    NOT NULL DEFAULT 'high' CHECK (severity IN ('high', 'medium', 'low', 'info')),
  message  TEXT,
  enabled  INTEGER NOT NULL DEFAULT 1,
  created  INTEGER NOT NULL,
  updated  INTEGER NOT NULL
);
