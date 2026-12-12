/**
 * @file The search and charts page (`/explore`).
 *
 * One query string and one time range drive everything on the page: the result table
 * (`/api/search`), the facet chips (`/api/facets`), and two charts (`/api/timeseries`,
 * `/api/tokens`). Clicking a facet chip adds `field:value` to the query. Clicking a result row
 * shows the full stored event (`/event/<n>`). The query and range are kept in the page URL
 * (`?q=...&since=...`) so a search can be bookmarked or shared.
 *
 * Charts are plain inline SVG, so the page needs no chart library.
 */

const $ = (id) => document.getElementById(id);
const SRC_COLOR = { hook: 'var(--blue)', transcript: 'var(--green)', proc: 'var(--purple)', net: 'var(--cyan)', alert: 'var(--red)', otlp: 'var(--amber)', strace: 'var(--dim)' };
const FACETS = ['src', 'tool', 'agent', 'rule', 'severity'];

/**
 * Fetch JSON from the server; throws on a non-2xx answer.
 * @param {string} url
 * @returns {Promise<any>}
 */
async function getJSON(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url}: ${r.status}`);
  return r.json();
}

/**
 * Make a DOM element.
 * @param {string} tag
 * @param {Object<string,string>} [attrs] Attributes; `text` sets textContent (never innerHTML, so event text cannot inject markup).
 * @param {...Node} kids
 * @returns {HTMLElement}
 */
function h(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) k === 'text' ? (e.textContent = v) : e.setAttribute(k, v);
  e.append(...kids);
  return e;
}

/** Format epoch milliseconds as local `HH:MM:SS` (or with the date when older than a day). */
const when = (t) => { const d = new Date(t); return (Date.now() - t > 864e5 ? d.toLocaleDateString() + ' ' : '') + d.toLocaleTimeString([], { hour12: false }); };

/**
 * Draw stacked bars into an SVG.
 * @param {SVGElement} svg Target.
 * @param {Array<{ts:number, parts:Object<string,number>}>} cols One column per time bucket.
 * @param {number} bucket Bucket width in ms.
 * @param {number} since Window start, ms.
 * @param {number} until Window end, ms.
 * @param {Object<string,string>} colors Colour per part name.
 */
function bars(svg, cols, bucket, since, until, colors) {
  const W = 600, H = 150, pad = { l: 40, b: 18, t: 6 };
  const short = (v) => (v >= 1e6 ? `${+(v / 1e6).toFixed(1)}M` : v >= 1e3 ? `${+(v / 1e3).toFixed(1)}k` : String(Math.round(v)));
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`); svg.setAttribute('preserveAspectRatio', 'none');
  svg.replaceChildren();
  const max = Math.max(1, ...cols.map((c) => Object.values(c.parts).reduce((a, b) => a + b, 0)));
  const n = Math.max(1, Math.round((until - since) / bucket) + 1), bw = (W - pad.l) / n;
  const y = (v) => pad.t + (H - pad.t - pad.b) * (1 - v / max);
  const NS = 'http://www.w3.org/2000/svg';
  const mk = (t, a, text) => { const e = document.createElementNS(NS, t); for (const k in a) e.setAttribute(k, a[k]); if (text != null) e.textContent = text; svg.append(e); return e; };
  for (const f of [0, .5, 1]) { mk('line', { x1: pad.l, x2: W, y1: y(max * f), y2: y(max * f), stroke: 'var(--line)', 'stroke-width': 1 }); mk('text', { x: pad.l - 4, y: y(max * f) + 3, 'text-anchor': 'end', fill: 'var(--dim)', 'font-size': 9 }, short(max * f)); }
  for (const c of cols) {
    const x = pad.l + Math.floor((c.ts - Math.floor(since / bucket) * bucket) / bucket) * bw;
    let acc = 0;
    for (const [name, v] of Object.entries(c.parts)) {
      const r = mk('rect', { x: x + 0.5, width: Math.max(1, bw - 1), y: y(acc + v), height: Math.max(0, y(acc) - y(acc + v)), fill: colors[name] || 'var(--dim)' });
      r.append(Object.assign(document.createElementNS(NS, 'title'), { textContent: `${new Date(c.ts).toLocaleTimeString()}  ${name}: ${v}` }));
      acc += v;
    }
  }
  mk('text', { x: pad.l, y: H - 4, fill: 'var(--dim)', 'font-size': 9 }, when(since));
  mk('text', { x: W, y: H - 4, 'text-anchor': 'end', fill: 'var(--dim)', 'font-size': 9 }, when(until));
}

/** Rebuild a legend of `[name, colour]` pairs. */
function legend(el, colors, names) { el.replaceChildren(...names.map((n) => { const s = h('span', { text: n }); s.style.setProperty('--c', colors[n] || 'var(--dim)'); return s; })); }

/** Pull the plain `src:` and `agent:` terms out of a query so the time chart can honour them. */
function chartFilter(q) { const m = (k) => (q.match(new RegExp(`(?:^|\\s)${k}:(\\S+)`)) || [])[1]; return { src: m('src'), agent: m('agent') }; }

/**
 * Run the search and redraw the whole page.
 * @returns {Promise<void>}
 */
async function run() {
  const q = $('q').value.trim(), since = $('since').value;
  history.replaceState(null, '', `?${new URLSearchParams({ q, since })}`);
  const f = chartFilter(q), win = `since=${since}`;
  const err = (e) => { $('more').className = 'err'; $('more').textContent = String(e.message || e); };
  try {
    const [res, fac, ts, tok] = await Promise.all([
      getJSON(`/api/search?${new URLSearchParams({ q, since, limit: 200 })}`),
      getJSON(`/api/facets?${win}`),
      getJSON(`/api/timeseries?${win}${f.src ? '&src=' + encodeURIComponent(f.src) : ''}${f.agent ? '&agent=' + encodeURIComponent(f.agent) : ''}`),
      getJSON(`/api/tokens?${win}`),
    ]);
    results(res.rows, q);
    facets(fac);
    const byTs = new Map();
    for (const r of ts.rows) { const c = byTs.get(r.ts) || { ts: r.ts, parts: {} }; c.parts[r.src] = r.c; byTs.set(r.ts, c); }
    bars($('c1'), [...byTs.values()], ts.bucket, ts.since, ts.until, SRC_COLOR);
    legend($('l1'), SRC_COLOR, [...new Set(ts.rows.map((r) => r.src))]);
    const tc = { 'tokens in': 'var(--blue)', 'tokens out': 'var(--green)' }, byT = new Map();
    for (const r of tok.rows) { const c = byT.get(r.ts) || { ts: r.ts, parts: { 'tokens in': 0, 'tokens out': 0 } }; c.parts['tokens in'] += r.tok_in || 0; c.parts['tokens out'] += r.tok_out || 0; byT.set(r.ts, c); }
    bars($('c2'), [...byT.values()], tok.bucket, tok.since, tok.until, tc);
    legend($('l2'), tc, Object.keys(tc));
  } catch (e) { err(e); }
}

/** Show the facet chips; clicking one adds `field:value` to the query and searches again. */
function facets(fac) {
  const box = $('facets'); box.replaceChildren();
  for (const k of FACETS) {
    if (!fac[k]?.length) continue;
    box.append(h('b', { text: k }));
    for (const v of fac[k].slice(0, 8)) {
      const c = h('button', { type: 'button', class: 'chip', title: `Add ${k}:${v.value} to the query` }, document.createTextNode(v.value), h('i', { text: v.count }));
      c.onclick = () => { const t = `${k}:${/\s/.test(v.value) ? `"${v.value}"` : v.value}`; if (!$('q').value.includes(t)) $('q').value = `${$('q').value} ${t}`.trim(); run(); };
      box.append(c);
    }
  }
}

/** Fill the result table; a click on a row toggles the full event under it. */
function results(rows, q) {
  $('rh').textContent = `Results (${rows.length}${rows.length === 200 ? '+' : ''})`;
  $('more').className = 'note'; $('more').textContent = rows.length === 200 ? 'Showing the newest 200. Narrow the query or the time range to see others.' : rows.length ? '' : `Nothing matched${q ? ` "${q}"` : ''} in this range.`;
  $('rows').replaceChildren(...rows.map((r) => {
    const tr = h('tr', { class: 'row' }, h('td', { text: when(r.t) }), h('td', { text: r.src }), h('td', { text: r.tool || '' }), h('td', { class: r.severity ? `sev-${r.severity}` : '', text: r.severity || '' }), h('td', { class: 'sum', text: r.summary || r.kind || '' }));
    let open = null;
    tr.onclick = async () => {
      if (open) { open.remove(); open = null; return; }
      const ev = await getJSON(`/event/${r.n}`);
      open = h('tr', { class: 'detail' }, h('td', { colspan: 5 }, h('pre', { text: JSON.stringify(ev, null, 2) })));
      tr.after(open);
    };
    return tr;
  }));
}

const params = new URLSearchParams(location.search);
$('q').value = params.get('q') || '';
if (params.get('since')) $('since').value = params.get('since');
$('f').onsubmit = (e) => { e.preventDefault(); run(); };
$('since').onchange = run;
run();
