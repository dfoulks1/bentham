/**
 * @file The security rules page (`/rules`).
 *
 * Lists the built-in rules (read-only, with the patterns they use), the user's own rules, and a form
 * to add or edit one. Everything comes from `/api/rules`; "Try" posts to `/api/rules/try` to show
 * how many recent tool calls a rule would have matched before it is saved.
 *
 * All text from the server is inserted with `textContent`, never `innerHTML`.
 */

const $ = (id) => document.getElementById(id);
const MATCH = { command: ['contains', 'regex'], file: ['contains', 'glob', 'regex'] };
let editing = null;

/**
 * Call the rules API with the header the server's request guard requires on writes.
 * @param {string} path
 * @param {string} [method='GET']
 * @param {object} [body]
 * @returns {Promise<{ok:boolean, data:any}>}
 */
async function api(path, method = 'GET', body) {
  const r = await fetch(path, { method, headers: { 'X-Bentham': '1', 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined });
  return { ok: r.ok, data: await r.json().catch(() => ({})) };
}

/** Make an element; `text` sets textContent. */
function h(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) k === 'text' ? (e.textContent = v) : e.setAttribute(k, v);
  e.append(...kids);
  return e;
}

/** An icon button. */
function ib(icon, title, fn) { const b = h('button', { type: 'button', class: 'ib', 'data-icon': icon, title, 'aria-label': title }); b.onclick = fn; return b; }

/** Show a status line under the form: `cls` is `ok`, `err` or `note`. */
function say(text, cls = 'note') { $('msg').className = cls; $('msg').textContent = text; }

/** Read the form into a rule object. */
function formRule() {
  return { name: $('name').value, kind: $('kind').value, match: $('match').value, pattern: $('pattern').value, scope: $('scope').value, severity: $('severity').value, message: $('message').value };
}

/** Refill the Match choices for the chosen kind, and show Which tools only for file rules. */
function kindChanged() {
  const cur = $('match').value;
  $('match').replaceChildren(...MATCH[$('kind').value].map((m) => h('option', { text: m })));
  if (MATCH[$('kind').value].includes(cur)) $('match').value = cur;
  $('scopebox').hidden = $('kind').value !== 'file';
}

/** Put a rule into the form for editing (or clear the form when `r` is null). */
function edit(r) {
  editing = r ? r.id : null;
  $('fh').textContent = r ? `Edit rule: ${r.name}` : 'New rule';
  $('cancel').hidden = !r;
  $('name').value = r?.name || ''; $('kind').value = r?.kind || 'command'; kindChanged();
  $('match').value = r?.match || 'contains'; $('scope').value = r?.scope || 'edit'; $('severity').value = r?.severity || 'high';
  $('pattern').value = r?.pattern || ''; $('message').value = r?.message || ''; $('sample').value = '';
  say('');
  if (r) $('name').scrollIntoView({ behavior: 'smooth', block: 'center' });
}

/** Describe what a custom rule watches, in words. */
const watches = (r) => `${r.kind === 'command' ? 'command' : r.scope === 'edit' ? 'edit of' : 'any use of'} ${r.match}: ${r.pattern}`;

/** Fired-count cell. */
function fired(hit) { return hit ? `${hit.count} (last ${new Date(hit.last).toLocaleString()})` : '0'; }

/** Load and draw both tables. */
async function load() {
  const { data } = await api('/api/rules');
  const hits = data.hits || {};
  $('custom').replaceChildren(...data.custom.map((r) => {
    const tog = ib(r.enabled ? 'pause' : 'play', r.enabled ? 'Turn off' : 'Turn on', async () => { await api(`/api/rules/${r.id}`, 'PUT', { ...r, enabled: !r.enabled }); load(); });
    const del = ib('clear', 'Delete the rule (its past alerts stay)', async () => { if (confirm(`Delete rule "${r.name}"? Past alerts stay in the history.`)) { await api(`/api/rules/${r.id}`, 'DELETE'); if (editing === r.id) edit(null); load(); } });
    return h('tr', {}, h('td', {}, h('b', { text: r.name }), document.createTextNode(' '), h('span', { class: `pill${r.enabled ? '' : ' off'}`, text: r.enabled ? 'on' : 'off' })), h('td', {}, h('code', { text: watches(r) })), h('td', { class: `sev-${r.severity}`, text: r.severity }), h('td', { text: fired(hits[`custom:${r.name}`]) }), h('td', { class: 'acts' }, ib('edit', 'Edit', () => edit(r)), tog, del));
  }));
  $('none').textContent = data.custom.length ? '' : 'None yet. Add one above: for example, a file rule with pattern *.env, or a command rule containing git push.';
  $('builtin').replaceChildren(...data.builtin.map((b) => {
    const what = h('td', { text: b.summary });
    if (b.patterns.length) {
      const d = h('details', {}, h('summary', { text: `${b.patterns.length} patterns` }));
      d.append(h('table', { class: 'rtable' }, ...b.patterns.map((p) => h('tr', {}, h('td', {}, h('code', { text: p.pattern })), h('td', { text: p.label }), h('td', { class: p.severity ? `sev-${p.severity}` : '', text: p.severity })))));
      what.append(d);
    }
    return h('tr', {}, h('td', {}, h('code', { text: b.rule })), h('td', { text: b.severity }), h('td', { text: b.applies }), what, h('td', { text: fired(hits[b.rule]) }));
  }));
  BenthamIcons.hydrate();
}

/** Turn the sample box into a request sample: a path if it starts with `/` or `~`, else a shell command. */
function sample() {
  const s = $('sample').value.trim();
  if (!s) return undefined;
  return $('kind').value === 'file' && /^[/~]/.test(s) ? { tool: 'Edit', file_path: s } : { tool: 'Bash', command: s };
}

$('kind').onchange = kindChanged;
$('cancel').onclick = () => edit(null);
$('try').onclick = async () => {
  say('trying…');
  const { ok, data } = await api('/api/rules/try', 'POST', { rule: formRule(), sample: sample() });
  if (!ok) return say(data.error || 'failed', 'err');
  const s = data.sample === null ? '' : data.sample ? 'The sample matches. ' : 'The sample does not match. ';
  say(`${s}Would have matched ${data.matches} of the last ${data.scanned} tool calls.${data.examples.length ? ' e.g. ' + data.examples.map((e) => `${e.tool}: ${e.subject}`).join('  |  ') : ''}`, data.sample === false ? 'err' : 'ok');
};
$('f').onsubmit = async (e) => {
  e.preventDefault();
  const { ok, data } = await api(editing ? `/api/rules/${editing}` : '/api/rules', editing ? 'PUT' : 'POST', { ...formRule(), enabled: true });
  if (!ok) return say(data.error || 'failed', 'err');
  edit(null); say(`Saved "${data.name}". It applies to the next tool call.`, 'ok'); load();
};
kindChanged();
load();
