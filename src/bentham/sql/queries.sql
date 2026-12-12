-- Named queries, loaded by aiosql (https://nackjicholson.github.io/aiosql/). Tune them here; no Python changes needed.
-- Filters use the (:x IS NULL OR col = :x) form so one statement serves every combination.

-- name: insert_event<!
INSERT INTO events (t, src, kind, agent, tool, session, tool_use_id, pid, ok, ref, rule, severity, summary, data)
VALUES (:t, :src, :kind, :agent, :tool, :session, :tool_use_id, :pid, :ok, :ref, :rule, :severity, :summary, :data);

-- name: insert_event_at!
INSERT INTO events (n, t, src, kind, agent, tool, session, tool_use_id, pid, ok, ref, rule, severity, summary, data)
VALUES (:n, :t, :src, :kind, :agent, :tool, :session, :tool_use_id, :pid, :ok, :ref, :rule, :severity, :summary, :data);

-- name: get_event^
SELECT n, data FROM events WHERE n = :n;

-- name: count_events$
SELECT count(*) FROM events;

-- name: max_n$
SELECT coalesce(max(n), 0) FROM events;

-- name: recent_events
SELECT n, data FROM events ORDER BY n DESC LIMIT :limit;

-- name: search_events
SELECT n, t, src, kind, agent, tool, session, tool_use_id, pid, ok, ref, rule, severity, summary
FROM events
WHERE (:src IS NULL OR src = :src)
  AND (:kind IS NULL OR kind = :kind)
  AND (:agent IS NULL OR agent = :agent)
  AND (:tool IS NULL OR tool = :tool)
  AND (:rule IS NULL OR rule = :rule)
  AND (:severity IS NULL OR severity = :severity)
  AND (:session IS NULL OR session = :session)
  AND (:tool_use_id IS NULL OR tool_use_id = :tool_use_id)
  AND (:ok IS NULL OR ok = :ok)
  AND t >= :since AND t <= :until
  AND n >= :n_from AND n <= :n_to
  AND (:q IS NULL OR n IN (SELECT rowid FROM events_fts WHERE events_fts MATCH :q))
ORDER BY n DESC
LIMIT :limit OFFSET :offset;

-- name: export_events
-- Same filters as search_events, full JSON, oldest first.
SELECT n, data FROM events
WHERE (:src IS NULL OR src = :src)
  AND (:tool_use_id IS NULL OR tool_use_id = :tool_use_id)
  AND n >= :n_from AND n <= :n_to
  AND (:q IS NULL OR n IN (SELECT rowid FROM events_fts WHERE events_fts MATCH :q))
ORDER BY n;

-- name: timeseries
-- Event counts per bucket and source. bucket is in ms.
SELECT (t / :bucket) * :bucket AS ts, src, count(*) AS c
FROM events
WHERE t >= :since AND t <= :until AND (:src IS NULL OR src = :src) AND (:agent IS NULL OR agent = :agent)
GROUP BY ts, src
ORDER BY ts;

-- name: token_series
-- Output and input tokens per bucket and model, from transcript usage events.
SELECT (t / :bucket) * :bucket AS ts, json_extract(data, '$.model') AS model,
       sum(coalesce(json_extract(data, '$.in'), 0)) AS tok_in,
       sum(coalesce(json_extract(data, '$.out'), 0)) AS tok_out
FROM events
WHERE src = 'transcript' AND kind = 'usage' AND t >= :since AND t <= :until
GROUP BY ts, model
ORDER BY ts;

-- name: facets
-- Top values per field, for the filter sidebar and the bar charts.
SELECT 'src' AS field, src AS value, count(*) AS c FROM events WHERE t >= :since AND t <= :until GROUP BY src
UNION ALL
SELECT 'tool', tool, count(*) FROM events WHERE tool IS NOT NULL AND t >= :since AND t <= :until GROUP BY tool
UNION ALL
SELECT 'agent', coalesce(agent, 'claude'), count(*) FROM events WHERE t >= :since AND t <= :until GROUP BY 2
UNION ALL
SELECT 'rule', rule, count(*) FROM events WHERE rule IS NOT NULL AND t >= :since AND t <= :until GROUP BY rule
UNION ALL
SELECT 'severity', severity, count(*) FROM events WHERE severity IS NOT NULL AND t >= :since AND t <= :until GROUP BY severity
ORDER BY field, c DESC;

-- name: delete_all_events!
DELETE FROM events;

-- name: list_layout
SELECT widget, w, h, pos, collapsed FROM widget_layout ORDER BY pos;

-- name: upsert_layout!
INSERT INTO widget_layout (widget, w, h, pos, collapsed, updated)
VALUES (:widget, :w, :h, :pos, :collapsed, :updated)
ON CONFLICT (widget) DO UPDATE SET
  w = excluded.w, h = excluded.h, pos = excluded.pos, collapsed = excluded.collapsed, updated = excluded.updated;

-- name: clear_layout!
DELETE FROM widget_layout;

-- name: get_meta$
SELECT value FROM meta WHERE key = :key;

-- name: set_meta!
INSERT INTO meta (key, value) VALUES (:key, :value) ON CONFLICT (key) DO UPDATE SET value = excluded.value;

-- name: list_rules
SELECT id, name, kind, match, pattern, scope, severity, message, enabled, created, updated FROM custom_rules ORDER BY id;

-- name: get_rule^
SELECT id, name, kind, match, pattern, scope, severity, message, enabled, created, updated FROM custom_rules WHERE id = :id;

-- name: insert_rule<!
INSERT INTO custom_rules (name, kind, match, pattern, scope, severity, message, enabled, created, updated)
VALUES (:name, :kind, :match, :pattern, :scope, :severity, :message, :enabled, :now, :now);

-- name: update_rule!
UPDATE custom_rules SET name = :name, kind = :kind, match = :match, pattern = :pattern, scope = :scope,
  severity = :severity, message = :message, enabled = :enabled, updated = :now WHERE id = :id;

-- name: delete_rule!
DELETE FROM custom_rules WHERE id = :id;

-- name: rule_hits
-- Alerts per rule since a time: how often each rule has fired, and when last.
SELECT rule, count(*) AS c, max(t) AS last FROM events WHERE src = 'alert' AND t >= :since GROUP BY rule;

-- name: recent_tool_events
-- Tool calls (hook and transcript), newest first: the history a rule is tried against before it is saved.
SELECT n, data FROM events WHERE (src = 'hook' AND kind = 'PreToolUse') OR (src = 'transcript' AND kind = 'tool_use')
ORDER BY n DESC LIMIT :limit;
