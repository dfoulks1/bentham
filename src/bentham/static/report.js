// The expanded report for one event. Used by the dashboard drawer and by inspect.html.
/**
 * @file The expanded report for one event: used by the dashboard drawer and by `inspect.html`.
 *
 * Escape `&`, `<`, `>` and `"` for HTML.
 * @param {*} s
 * @returns {string}
 */
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const SKIP = new Set(['input', 'body', '_n']);
/**
 * A `<pre>` block for a string or, JSON-formatted, for an object.
 * @param {string|object} v
 * @returns {string} HTML
 */
const pre = (v) => `<pre>${esc(typeof v === 'string' ? v : JSON.stringify(v, null, 2))}</pre>`;

/**
 * Fetch one event by id.
 * @param {number|string} n - Event id.
 * @returns {Promise<object>} The event, with `_n`.
 * @throws {Error} If the server answers with an error status (for example 404).
 */
export const loadEvent = async (n) => { const r = await fetch(`/event/${n}`); if (!r.ok) throw new Error(`event ${n}: ${r.status}`); return r.json(); };
/**
 * Fetch the events related to one: its trigger (for an alert), others with the same `tool_use_id`, and the four before and after it.
 * @param {object} ev - The event.
 * @returns {Promise<{same: object[], near: object[]}>}
 */
export async function loadRelated(ev) {
  const get = async (qs) => { try { return await (await fetch(`/export?format=json&${qs}`)).json(); } catch { return []; } };
  const trig = ev.ref ? await get(`from=${ev.ref}&to=${ev.ref}`) : [];
  const same = ev.tool_use_id ? (await get(`tool_use_id=${encodeURIComponent(ev.tool_use_id)}`)).filter((e) => e._n !== ev._n) : [];
  const near = await get(`from=${Math.max(1, ev._n - 4)}&to=${ev._n + 4}`);
  return { same: [...trig, ...same], near };
}

/**
 * One-line summary of an event for the related list: command, path, process command, strace line or token usage.
 * @param {object} e
 * @returns {string}
 */
const summary = (e) => e.input?.command ?? e.input?.file_path ?? e.cmd ?? e.line ?? (e.kind === 'usage' ? `${e.model}: in ${e.in}, out ${e.out}` : '') ?? '';
/**
 * One row of the related-events list, linking to that event.
 * @param {object} e - The event to show.
 * @param {number} cur - The id of the event being reported; its row is highlighted.
 * @returns {string} HTML
 */
const line = (e, cur) => `<a class="rel${e._n === cur ? ' cur' : ''}" href="#${e._n}" data-n="${e._n}"><span class=t>#${e._n} ${new Date(e.t).toLocaleTimeString([], { hour12: false })}</span><span class="tag ${esc(e.src)}">${esc(e.src)}</span><b>${esc(e.tool ?? e.kind ?? '')}</b> <span class=dimtxt>${esc(String(summary(e)).slice(0, 110))}</span></a>`;

/**
 * Build the report for one event: a facts table (including derived facts such as cache size), the redacted input, any command line, strace line or OTLP body, the related events and the raw JSON.
 * @param {object} ev - The event.
 * @param {{same: object[], near: object[]}} [rel] - From {@link loadRelated}.
 * @returns {string} HTML
 */
export function reportHtml(ev, rel = { same: [], near: [] }) {
  const facts = Object.entries(ev).filter(([k, v]) => !SKIP.has(k) && v != null && typeof v !== 'object');
  const derived = [];
  if (ev.src === 'transcript' && ev.kind === 'usage') {
    const cache = (ev.cache_read || 0) + (ev.cache_write || 0), total = (ev.in || 0) + cache;
    derived.push(['cache size', `${cache.toLocaleString()} tokens`], ['cache hit share', total ? `${((100 * (ev.cache_read || 0)) / total).toFixed(1)}% of input`: 'n/a'], ['total input incl. cache', total.toLocaleString()]);
  }
  if (ev.src === 'hook' && ev.kind === 'PostToolUse') derived.push(['outcome', ev.ok === false ? 'failed' : 'succeeded'], ['took', ev.duration_ms != null ? `${ev.duration_ms} ms` : 'n/a']);
  if (ev.input?.run_in_background) derived.push(['background', 'yes: this call detached from the session']);
  const rows = [['id', `#${ev._n}`], ['time', `${new Date(ev.t).toISOString()} (${new Date(ev.t).toLocaleString()})`], ...facts.filter(([k]) => k !== 't'), ...derived];
  return `<div class=rhead><span class="tag ${esc(ev.src)}">${esc(ev.src)}</span><b>${esc(ev.tool ?? ev.kind ?? '')}</b></div>
<table class=facts>${rows.map(([k, v]) => `<tr><th>${esc(k)}</th><td>${esc(v)}</td></tr>`).join('')}</table>
${ev.input && Object.keys(ev.input).length ? `<h3>Input <small>(redacted: bodies are dropped)</small></h3>${pre(ev.input.command ?? ev.input)}${ev.input.command && Object.keys(ev.input).length > 1 ? pre(ev.input) : ''}` : ''}
${ev.cmd ? `<h3>Command line</h3>${pre(ev.cmd)}` : ''}${ev.line ? `<h3>strace</h3>${pre(ev.line)}` : ''}${ev.body ? `<h3>OTLP body</h3>${pre(ev.body)}` : ''}
${rel.same.length ? `<h3>Related <small>(the trigger, or the same call by tool_use_id)</small></h3>${rel.same.map((e) => line(e, ev._n)).join('')}` : ''}
<h3>Nearby events</h3>${rel.near.map((e) => line(e, ev._n)).join('') || '<span class=dimtxt>none</span>'}
<h3>Raw</h3>${pre(ev)}`;
}
