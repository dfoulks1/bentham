/**
 * @file The dashboard: loads the panels, receives the live event stream, and manages the
 * layout (order, size, collapsed state), the theme, the export menu, the event drawer and
 * the service menu.
 *
 * Layout and theme are stored in the database through `/api/layout` and `/api/prefs`;
 * the old browser-only (localStorage) layout is imported once, then ignored.
 * State-changing requests all go through {@link api}, which adds the `X-Bentham: 1`
 * header the server requires (it blocks other web pages from driving the monitor).
 */
import { series } from '/panels/_series.js';
import { spark } from '/panels/_chart.js';
import { esc } from '/panels/_util.js';
import { loadEvent, loadRelated, reportHtml } from '/report.js';
/**
 * Shorthand for `document.getElementById`.
 * @param {string} id
 * @returns {HTMLElement}
 */
const $ = (id) => document.getElementById(id);

/**
 * Call the server API. Adds the `X-Bentham: 1` header on every request and JSON-encodes `body`.
 * @param {string} path - URL path, e.g. `/api/layout`.
 * @param {string} [method='GET']
 * @param {object} [body] - Sent as JSON.
 * @returns {Promise<Response>} The raw response; the caller checks `ok`.
 * @example
 * await api('/api/service', 'POST', { action: 'restart' });
 */
const api = (path, method = 'GET', body) => fetch(path, { method, headers: { 'X-Bentham': '1', ...(body ? { 'content-type': 'application/json' } : {}) }, body: body ? JSON.stringify(body) : undefined });
/**
 * Compact number: 1234 becomes `1.2k`, 2500000 becomes `2.5M`.
 * @param {number} n
 * @returns {string}
 */
const fmt = (n) => n >= 1e6 ? (n / 1e6).toFixed(1) + 'M' : n >= 1e3 ? (n / 1e3).toFixed(1) + 'k' : String(n);

// ---- tiles
const stats = { tools: 0, bg: 0, files: 0, out: 0, alerts: { high: 0, medium: 0 }, gaps: 0 };
const TILES = [['rate', 'Events / s'], ['tools', 'Tool calls'], ['bg', 'Background'], ['procs', 'Processes'], ['alerts', 'Alerts (high / med)'], ['gaps', 'Coverage gaps'], ['files', 'File touches'], ['out', 'Output tokens']];
$('stats').innerHTML = TILES.map(([k, l]) => `<div class=tile id=t-${k}><div class=k>${l}</div><div class=v>–</div><div class=sp></div></div>`).join('');
const setTile = (k, v, warn, sp = '') => { const t = $('t-' + k); t.children[1].textContent = v; t.children[2].innerHTML = sp; t.classList.toggle('warn', !!warn); };

// ---- layout: order, size and collapsed state live in the database (/api/layout)
/**
 * One saved widget, as stored by the server.
 * @typedef {object} LayoutItem
 * @property {string} widget - The panel title.
 * @property {?number} w - Grid columns spanned, or null for the panel's default width.
 * @property {?number} h - Body height in pixels, or null for the default.
 * @property {number} pos - Position in the grid.
 * @property {number} collapsed - 1 if the tile is folded.
 */

/**
 * Load the saved layout. If the database has none but this browser has the old
 * localStorage layout, import it once (and delete the old keys).
 * @returns {Promise<LayoutItem[]>}
 */
async function loadLayout() {
  let items = await (await api('/api/layout')).json();
  const oldOrder = JSON.parse(localStorage.getItem('cm.order') || '[]'), oldFold = JSON.parse(localStorage.getItem('cm.collapsed') || '[]');
  if (!items.length && (oldOrder.length || oldFold.length)) {
    const names = [...new Set([...oldOrder, ...oldFold])];
    items = names.map((widget, pos) => ({ widget, w: null, h: null, pos: oldOrder.includes(widget) ? oldOrder.indexOf(widget) : 1000 + pos, collapsed: +oldFold.includes(widget) }));
    await api('/api/layout', 'PUT', items);
    localStorage.removeItem('cm.order'); localStorage.removeItem('cm.collapsed');
  }
  return items;
}
const savedLayout = new Map((await loadLayout()).map((i) => [i.widget, i]));

// ---- panels (a panel file may export one panel or an array of them)
const panels = [], collapsed = new Set([...savedLayout.values()].filter((i) => i.collapsed).map((i) => i.widget));
const loaded = [];
for (const f of await (await fetch('/panels.json')).json()) {
  try { const m = (await import('/panels/' + f)).default; loaded.push(...(Array.isArray(m) ? m : [m])); } catch (e) { console.error('panel', f, e); }
}
loaded.sort((a, b) => (a.order ?? 50) - (b.order ?? 50));

let saveTimer = null;
/**
 * Save the whole layout (order from the DOM, sizes, collapsed state), debounced by 400 ms so a
 * drag that fires many updates makes one request.
 */
function saveLayout() {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => {
    const items = [...$('grid').children].map((s) => panels.find((p) => p.sec === s)).filter(Boolean)
      .map((p, pos) => ({ widget: p.m.title, w: p.w, h: p.h, pos, collapsed: +collapsed.has(p.m.title) }));
    api('/api/layout', 'PUT', items).catch((e) => console.error('layout not saved', e));
  }, 400);
}

/**
 * Apply a panel's saved or dragged size to its elements: `p.w` as a grid-column span on the
 * tile, `p.h` as the height of its body. `null` clears the override and the stylesheet default returns.
 * @param {{sec: HTMLElement, body: HTMLElement, w: ?number, h: ?number}} p
 */
function applySize(p) {
  p.sec.style.gridColumn = p.w ? `span ${p.w}` : '';
  // .body is `flex: 1` (flex-basis 0), which ignores `height`; a resized body must be a fixed-size
  // item that scrolls, or the tile grows to fit all its content and can never shrink below it.
  p.body.style.flex = p.h ? 'none' : '';
  p.body.style.maxHeight = p.h ? 'none' : '';
  p.body.style.minHeight = p.h ? '0' : '';
  p.body.style.height = p.h ? `${p.h}px` : '';
  p.body.style.overflow = p.h ? 'auto' : '';
}

/**
 * Add the corner handle that resizes a tile. Width snaps to whole grid columns, height is
 * free (60 to 4000 px). The result is saved when the pointer is released. Double-click the
 * handle to return the tile to its default size.
 * @param {object} p - A panel record from the `panels` list.
 */
function addResizer(p) {
  const h = document.createElement('div'); h.className = 'rz'; h.title = 'Drag to resize. Double-click to reset.'; p.sec.append(h);
  h.addEventListener('pointerdown', (e) => {
    e.preventDefault(); h.setPointerCapture(e.pointerId);
    const grid = $('grid'), cs = getComputedStyle(grid), cols = cs.gridTemplateColumns.split(' ').length, gap = parseFloat(cs.columnGap) || 14;
    const colW = (grid.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight) - gap * (cols - 1)) / cols;
    const w0 = p.sec.getBoundingClientRect().width, h0 = p.body.getBoundingClientRect().height, x0 = e.clientX, y0 = e.clientY;
    p.sec.classList.add('resizing');
    const move = (ev) => {
      p.w = Math.max(1, Math.min(cols, Math.round((w0 + ev.clientX - x0 + gap) / (colW + gap))));
      p.h = Math.max(60, Math.min(4000, Math.round(h0 + ev.clientY - y0)));
      applySize(p);
    };
    const up = () => { h.removeEventListener('pointermove', move); h.removeEventListener('pointerup', up); h.removeEventListener('pointercancel', up); p.sec.classList.remove('resizing'); saveLayout(); };
    h.addEventListener('pointermove', move); h.addEventListener('pointerup', up); h.addEventListener('pointercancel', up);
  });
  h.addEventListener('dblclick', () => { p.w = p.h = null; applySize(p); saveLayout(); });
}

for (const m of loaded) {
  const sec = document.createElement('section'); sec.dataset.size = m.size || 's';
  sec.innerHTML = `<h2><span class=t1>${m.title}</span><span class=n>0</span></h2><div class=body><div class=empty>waiting for events…</div></div>`;
  if (collapsed.has(m.title)) sec.classList.add('collapsed');
  sec.querySelector('h2').onclick = () => { sec.classList.toggle('collapsed'); sec.classList.contains('collapsed') ? collapsed.add(m.title) : collapsed.delete(m.title); saveLayout(); };
  $('grid').append(sec);
  const body = sec.querySelector('.body'); try { m.render?.(body); } catch (e) { console.error(m.title, e); }
  const s = savedLayout.get(m.title), p = { m, body, sec, n: sec.querySelector('.n'), w: s?.w ?? null, h: s?.h ?? null };
  panels.push(p); applySize(p); addResizer(p);
}
// a saved layout wins; tiles it has never seen keep their default place at the end
[...savedLayout.values()].sort((a, b) => a.pos - b.pos).map((i) => panels.find((p) => p.m.title === i.widget)).filter(Boolean).forEach((p) => $('grid').append(p.sec));
$('fold').onclick = () => { panels.forEach((p) => { p.sec.classList.add('collapsed'); collapsed.add(p.m.title); }); saveLayout(); };
$('unfold').onclick = () => { panels.forEach((p) => p.sec.classList.remove('collapsed')); collapsed.clear(); saveLayout(); };

// ---- tabs: Overview shows every tile; a group tab shows the tiles of one topic together
const GROUP_ORDER = ['Tokens', 'Security', 'Activity'];
const groups = [...new Set(panels.map((p) => p.m.group || 'Other'))].sort((x, y) => (GROUP_ORDER.indexOf(x) + 1 || 99) - (GROUP_ORDER.indexOf(y) + 1 || 99));
const views = [['all', 'Overview'], ...groups.map((g) => ['g:' + g, g])];
$('tabs').innerHTML = views.map(([k, l], i) => `<button data-k="${k}" title="key ${i + 1}">${l}</button>`).join('');
const groupOf = (p) => 'g:' + (p.m.group || 'Other');
function show(k) {
  if (!views.some(([v]) => v === k)) k = 'all';
  $('grid').dataset.view = k; history.replaceState(null, '', k === 'all' ? location.pathname + location.search : `#${k.replace(':', '-')}`);
  panels.forEach((p) => p.sec.classList.toggle('active', k === 'all' || groupOf(p) === k));
  $('tabs').querySelectorAll('button').forEach((b) => b.classList.toggle('active', b.dataset.k === k));
}
$('tabs').onclick = (e) => { const b = e.target.closest('button'); if (b) show(b.dataset.k); };
show(location.hash.startsWith('#g-') ? 'g:' + decodeURIComponent(location.hash.slice(3)) : 'all');

// ---- drag a tile by its header to reorder; the order is saved in the database
let dragging = null;
for (const p of panels) {
  const h2 = p.sec.querySelector('h2'); h2.draggable = true;
  h2.addEventListener('dragstart', (e) => { dragging = p.sec; p.sec.classList.add('dragging'); e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', p.m.title); });
  h2.addEventListener('dragend', () => { p.sec.classList.remove('dragging'); document.querySelectorAll('.dropbefore,.dropafter').forEach((x) => x.classList.remove('dropbefore', 'dropafter')); dragging = null; });
  p.sec.addEventListener('dragover', (e) => { if (!dragging || dragging === p.sec) return; e.preventDefault(); const r = p.sec.getBoundingClientRect(), after = e.clientX > r.left + r.width / 2 && e.clientY > r.top || e.clientY > r.top + r.height * 0.7; p.sec.classList.toggle('dropafter', after); p.sec.classList.toggle('dropbefore', !after); });
  p.sec.addEventListener('dragleave', () => p.sec.classList.remove('dropbefore', 'dropafter'));
  p.sec.addEventListener('drop', (e) => { if (!dragging) return; e.preventDefault(); const after = p.sec.classList.contains('dropafter'); p.sec.classList.remove('dropbefore', 'dropafter'); after ? p.sec.after(dragging) : p.sec.before(dragging); saveLayout(); });
}
$('resetlayout').onclick = async () => { // forget every saved order, size and fold, in the database too
  await api('/api/layout', 'DELETE'); collapsed.clear();
  [...panels].sort((a, b) => (a.m.order ?? 50) - (b.m.order ?? 50)).forEach((p) => { p.w = p.h = null; applySize(p); p.sec.classList.remove('collapsed'); $('grid').append(p.sec); });
};

// ---- agent filter: options appear as agents show up in the log
const seenAgents = new Set(['claude']); const sel0 = $('agentsel');
const addAgent = (a) => { if (a && !seenAgents.has(a)) seenAgents.add(a); sel0.innerHTML = '<option value="">all agents</option>' + [...seenAgents].map((x) => `<option>${x}</option>`).join(''); sel0.value = document.body.dataset.agent || ''; };
const agentCss = document.head.appendChild(document.createElement('style'));
addAgent();
sel0.onchange = () => { document.body.dataset.agent = sel0.value; agentCss.textContent = sel0.value ? `.row:not([data-agent="${CSS.escape(sel0.value)}"]){display:none}` : ''; };
// ---- filter, pause, clear
document.body.dataset.filter = '';
const applyFilter = () => { const q = document.body.dataset.filter; for (const r of document.querySelectorAll('.row')) r.classList.toggle('hide', !!q && !r.textContent.toLowerCase().includes(q)); };
$('filter').oninput = (e) => { document.body.dataset.filter = e.target.value.toLowerCase(); applyFilter(); };
let paused = false; const queue = [];
/**
 * Show the pause button's state: a play icon with the number of held events while paused, a pause icon otherwise.
 * @param {boolean} on - Whether the stream is paused.
 */
function showPause(on) {
  const b = $('pause'); b.classList.toggle('on', on); b.dataset.icon = on ? 'play' : 'pause';
  b.title = on ? 'Resume the live stream' : 'Pause the live stream'; b.setAttribute('aria-label', on ? 'Resume' : 'Pause');
  BenthamIcons.hydrate(b.parentElement); if (on && queue.length) b.insertAdjacentHTML('beforeend', `<span class=iw>${queue.length}</span>`);
}
$('pause').onclick = () => { paused = !paused; showPause(paused); if (!paused) queue.splice(0).forEach(dispatch); };
$('clear').onclick = () => panels.forEach((p) => { if (p.body.querySelector('.row')) { p.body.querySelectorAll('.row').forEach((r) => r.remove()); p.body.dataset.count = 0; p.n.textContent = 0; } });

// ---- export
$('expbtn').onclick = () => $('expmenu').classList.toggle('open');
$('xgo').onclick = () => { const q = new URLSearchParams({ format: $('xf').value }); if ($('xs').value) q.set('src', $('xs').value); if ($('xq').checked && $('filter').value) q.set('q', $('filter').value); location.href = '/export?' + q; $('expmenu').classList.remove('open'); };
document.addEventListener('click', (e) => { if (!e.target.closest('#exp')) $('expmenu').classList.remove('open'); });

// ---- drawer: select a row for the expanded report
let sel = null, curEv = null;
async function openEvent(n, row) {
  sel?.classList.remove('sel'); sel = row || document.querySelector(`.row[data-n="${n}"]`);
  if (sel) { // go to the page (tile) the row lives on, highlight it, then open the modal
    const pn = panels.find((p) => p.body.contains(sel)); if (pn && $('grid').dataset.view !== 'all' && $('grid').dataset.view !== groupOf(pn)) show(groupOf(pn)); else if (pn && $('grid').dataset.view === 'all') show(groupOf(pn));
    sel.classList.add('sel'); sel.scrollIntoView({ block: 'center', behavior: 'smooth' });
  }
  $('modal').classList.add('open'); $('dtitle').textContent = `Event #${n}`; $('dperm').href = `/inspect.html#${n}`;
  try { curEv = await loadEvent(n); $('dbody').innerHTML = reportHtml(curEv); $('dtitle').textContent = `#${n} · ${curEv.tool ?? curEv.kind ?? curEv.src}`; $('dbody').innerHTML = reportHtml(curEv, await loadRelated(curEv)); }
  catch (e) { $('dbody').textContent = String(e.message); }
}
const closeDrawer = () => { $('modal').classList.remove('open'); };  // the row stays highlighted on its page
$('modal').addEventListener('mousedown', (e) => { if (e.target === $('modal')) closeDrawer(); });
const step = (dir) => { if (!sel) return; sel.classList.remove('sel'); let r = sel; do { r = dir > 0 ? r.nextElementSibling : r.previousElementSibling; } while (r && (!r.dataset.n || r.classList.contains('hide'))); if (r) openEvent(r.dataset.n, r); else sel.classList.add('sel'); };
$('grid').addEventListener('click', (e) => { const r = e.target.closest('.row[data-n]'); if (r) openEvent(r.dataset.n, r); });
$('dbody').addEventListener('click', (e) => { const a = e.target.closest('a.rel'); if (a) { e.preventDefault(); openEvent(a.dataset.n); } });
$('dclose').onclick = closeDrawer; $('dprev').onclick = () => step(1); $('dnext').onclick = () => step(-1);
$('dcopy').onclick = () => navigator.clipboard.writeText(JSON.stringify(curEv, null, 2));

addEventListener('keydown', (e) => {
  const typing = document.activeElement.tagName === 'INPUT';
  if (e.key === 'Escape') { if ($('modal').classList.contains('open')) closeDrawer(); else { $('filter').value = ''; $('filter').oninput({ target: $('filter') }); $('filter').blur(); } return; }
  if ($('modal').classList.contains('open') && (e.key === 'ArrowDown' || e.key === 'ArrowUp' || e.key === 'j' || e.key === 'k')) { e.preventDefault(); step(e.key === 'ArrowDown' || e.key === 'j' ? 1 : -1); return; }
  if (typing || e.metaKey || e.ctrlKey || e.altKey) return;
  if (e.key === '/') { e.preventDefault(); $('filter').focus(); }
  else if (e.key === 'ArrowDown' || e.key === 'j') { e.preventDefault(); step(1); } else if (e.key === 'ArrowUp' || e.key === 'k') { e.preventDefault(); step(-1); }
  else { const i = Number(e.key) - 1; if (i >= 0 && i < views.length) show(views[i][0]); }
});

// ---- theme and service controls
BenthamTheme.bind($('theme'));
BenthamIcons.hydrate();

/**
 * Format a duration in seconds as `1h 02m`, `5m 03s` or `42s`.
 * @param {number} s
 * @returns {string}
 */
const dur = (s) => (s >= 3600 ? `${Math.floor(s / 3600)}h ${String(Math.floor(s / 60) % 60).padStart(2, '0')}m` : s >= 60 ? `${Math.floor(s / 60)}m ${String(s % 60).padStart(2, '0')}s` : `${s}s`);

/** Fill the service menu with the server's pid, version, uptime, event count and database size (from `/api/service`). */
async function refreshService() {
  try {
    const s = await (await fetch('/api/service')).json();
    $('svcinfo').innerHTML = `<b>pid</b> ${s.pid} · <b>version</b> ${esc(s.version)}<br><b>up</b> ${dur(s.uptime_s)} · <b>events</b> ${fmt(s.events)}<br><b>db</b> ${esc(s.db)} (${(s.db_bytes / 1048576).toFixed(1)} MB)`;
    return s;
  } catch (e) { $('svcinfo').textContent = 'server not answering'; }
}
$('svcbtn').onclick = () => { $('svcmenu').classList.toggle('open'); refreshService(); };
document.addEventListener('click', (e) => { if (!e.target.closest('#svc')) $('svcmenu').classList.remove('open'); });

/**
 * Ask the server to stop or restart, after a confirmation.
 * A stop is final: the page shows how to start it again. A restart waits for the server to come back, then reloads.
 * @param {'stop'|'restart'} action
 */
async function control(action) {
  if (!confirm(action === 'stop' ? 'Stop bentham? Monitoring ends until you start it again from a terminal.' : 'Restart bentham? The page reconnects when it is back.')) return;
  const before = await refreshService(), r = await api('/api/service', 'POST', { action });
  if (!r.ok) { alert(await r.text()); return; }
  $('svcmenu').classList.remove('open');
  if (action === 'stop') { $('conn').className = 'off'; $('state').textContent = 'stopped'; $('stopped').classList.add('open'); return; }
  $('state').textContent = 'restarting…';
  let down = false;
  for (let i = 0; i < 60; i++) {
    await new Promise((res) => setTimeout(res, 500));
    try { const s = await (await fetch('/api/service')).json(); if (down || (before && s.uptime_s < before.uptime_s)) return location.reload(); } catch (e) { down = true; }
  }
  $('state').textContent = 'did not come back: run `bentham status`';
}
$('svcrestart').onclick = () => control('restart');
$('svcstop').onclick = () => control('stop');

// ---- events
let sawAgent = false; // has a hook or transcript event ever arrived? Until then the page shows the welcome note.
setTimeout(() => { if (!sawAgent) $('welcome').hidden = false; }, 2500); // after the stored events have replayed

/**
 * Take one event into every counter and panel.
 * @param {object} ev The event, as stored (see the events documentation).
 */
function dispatch(ev) {
  if (!sawAgent && (ev.src === 'hook' || ev.src === 'transcript') && ev.session !== 'bentham-check') { sawAgent = true; $('welcome').hidden = true; }
  if (ev.agent && !seenAgents.has(ev.agent)) addAgent(ev.agent);
  series.add(ev); window.__cur = ev;
  if (ev.src === 'hook' && ev.kind === 'PreToolUse') { stats.tools++; if (ev.input?.run_in_background) stats.bg++; if (['Read', 'Edit', 'Write', 'NotebookEdit', 'MultiEdit'].includes(ev.tool)) stats.files++; }
  if (ev.src === 'transcript' && ev.kind === 'usage') stats.out += ev.out || 0;
  if (ev.src === 'alert') { if (ev.severity === 'high') stats.alerts.high++; if (ev.severity === 'medium') stats.alerts.medium++; if (ev.rule === 'coverage-gap') stats.gaps++; }
  for (const p of panels) {
    try { p.m.onEvent?.(ev, p.body, p.sec); } catch (err) { console.error(p.m.title, err); }
    const n = p.body.dataset.count || 0; if (p.n.textContent != n) p.n.textContent = n;
  }
  window.__cur = null;
  if (document.body.dataset.filter) applyFilter();
}
setInterval(() => {
  const s = series, ev = s.rate(s.events).map((c) => c / 5), now5 = ev.slice(-2).reduce((a, b) => a + b, 0) / 2;
  setTile('rate', now5.toFixed(1), false, spark(ev, 'var(--blue)')); setTile('tools', fmt(stats.tools), false, spark(s.rate(s.tools), 'var(--purple)'));
  setTile('bg', stats.bg, stats.bg > 0); setTile('procs', s.alive.size, false, spark(s.aliveOverTime(), 'var(--green)'));
  setTile('alerts', `${stats.alerts.high} / ${stats.alerts.medium}`, stats.alerts.high > 0); setTile('gaps', stats.gaps, stats.gaps > 0);
  setTile('files', fmt(stats.files)); setTile('out', fmt(stats.out), false, spark(s.usage.slice(-30).map((p) => p.out), 'var(--cyan)'));
}, 1000);

if (location.search.includes('once')) { // snapshot mode (tests, screenshots): replay the log and stop
  $('state').textContent = 'snapshot';
  for (const block of (await (await fetch('/events?once=1')).text()).split('\n\n')) if (block.startsWith('data: ')) dispatch(JSON.parse(block.slice(6)));
  const o = new URLSearchParams(location.search).get('open'); if (o) await openEvent(o); // deep link: /?once&open=<n>
} else {
  const es = new EventSource('/events');
  es.onopen = () => { $('conn').className = 'live'; $('state').textContent = 'live'; };
  es.onerror = () => { $('conn').className = 'off'; $('state').textContent = 'disconnected, retrying…'; };
  es.onmessage = (e) => { const ev = JSON.parse(e.data); if (paused) { queue.push(ev); showPause(true); } else dispatch(ev); };
}