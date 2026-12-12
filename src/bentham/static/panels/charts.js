import { series } from './_series.js';
import { lineChart, legend, gauge } from './_chart.js';
// Each chart or gauge is its own collapsible tile. Several lines on one chart = several entries in `series`.
const lab = (n) => Array.from({ length: n }, (_, i) => `${(n - 1 - i) * 5}s ago`);
const msgLab = (u) => u.map((p) => new Date(p.t).toLocaleTimeString([], { hour12: false }));
const U = () => series.usage.slice(-60);
/**
 * Build a chart tile: a panel whose body is redrawn from `html()` on a timer.
 * @param {string} title - Tile heading.
 * @param {number} order - Sort key.
 * @param {function(): string} html - Returns the chart markup; called every `every` ms.
 * @param {number} [every=1500] - Redraw interval in milliseconds.
 * @param {string} [group='Tokens'] - Tab.
 * @returns {Panel}
 */
function tile(title, order, html, every = 1500, group = 'Tokens') {
  return { title, order, group, size: 's', render(body) { body.querySelector('.empty')?.remove(); const box = document.createElement('div'); box.className = 'chart'; body.append(box); const draw = () => { box.innerHTML = html(); }; draw(); setInterval(draw, every); }, onEvent() {} };
}
const block = (s, o = {}) => `<div class=ctitle><span></span>${legend(s)}</div>${lineChart({ series: s, height: 150, ...o })}`;
/**
 * A panel is a tile on the dashboard. The loader (`app.js`) imports every file in `panels/` that does not start
 * with `_`, and takes its default export (one panel, or an array of them). See the Panel type for the fields.
 *
 * The charts: tokens per message, cache size, throughput, two gauges, events per second, and tool calls with processes alive. All read {@link series}.
 */
export default [
  tile('Tokens per message', 30, () => { const u = U(), l = msgLab(u); return block([{ name: 'output', color: 'var(--cyan)', values: u.map((p) => p.out), label: l }, { name: 'input', color: 'var(--blue)', values: u.map((p) => p.in), label: l }]); }),
  tile('Cache size', 31, () => { const u = U(), l = msgLab(u); return block([{ name: 'cache size', color: 'var(--amber)', values: u.map((p) => p.cache), label: l }, { name: 'cache read', color: 'var(--purple)', dash: true, values: u.map((p) => p.cr), label: l }, { name: 'cache write', color: 'var(--red)', values: u.map((p) => p.cw), label: l }]); }),
  tile('Throughput (tok/s, approx)', 32, () => { const u = U(); return block([{ name: 'tok/s', color: 'var(--green)', values: u.map((p) => +p.toks.toFixed(1)), label: msgLab(u) }], { unit: ' tok/s' }); }),
  tile('Gauge: tokens/s', 33, () => { const u = U(), v = u.length ? u[u.length - 1].toks : 0; const sorted = u.map((p) => p.toks).sort((a, b) => a - b), p90 = sorted[Math.floor(sorted.length * 0.9)] || 0, max = Math.min(1000, Math.max(50, p90 * 1.3)); const vv = Math.min(v, max); return gauge({ value: vv, max, label: 'tokens / second', sub: `last message${v > max ? ' (off scale)' : ''} · scale to ${Math.round(max)}`, color: 'var(--green)' }); }),
  tile('Gauge: cache size', 34, () => { const u = U(), v = u.length ? u[u.length - 1].cache : 0, max = Math.max(200000, ...u.map((p) => p.cache)) * 1.1; return gauge({ value: v, max, label: 'cache size (tokens)', sub: `of ${Math.round(max / 1000)}k scale`, color: 'var(--amber)' }); }),
  tile('Events per second', 40, () => block([{ name: 'events/s', color: 'var(--blue)', values: series.rate(series.events).map((c) => c / 5), label: lab(60) }]), 1500, 'Activity'),
  tile('Tool calls and processes', 41, () => block([{ name: 'tool calls / 5 s', color: 'var(--purple)', values: series.rate(series.tools), label: lab(60) }, { name: 'processes alive', color: 'var(--green)', values: series.aliveOverTime(), label: lab(60) }]), 1500, 'Activity'),
];
