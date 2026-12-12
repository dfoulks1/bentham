// Dependency-free SVG line charts. Colors are CSS variables, so they follow the theme.
const W = 600;
/**
 * @file Small SVG chart helpers: line chart, legend, sparkline and gauge. No dependencies; colours come from CSS variables so the charts follow the theme.
 *
 * Compact number for axis labels: 1500 becomes `1.5k`.
 * @param {number} n
 * @returns {string}
 */
const nice = (n) => n >= 1e6 ? (n / 1e6).toFixed(1) + 'M' : n >= 1e3 ? (n / 1e3).toFixed(n >= 1e4 ? 0 : 1) + 'k' : String(Math.round(n * 10) / 10);
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

// series: [{name, color, values:[number|null], dash?, label?:[string per point]}]
/**
 * Draw a multi-line chart as an SVG string.
 * @param {object} opts
 * @param {Array<{name: string, color: string, values: number[], label?: string[]}>} opts.series - One entry per line; `label[i]` is the tooltip for `values[i]`.
 * @param {number} [opts.height=120] - Chart height in pixels.
 * @param {string} [opts.unit=''] - Appended to tooltip values.
 * @returns {string} HTML containing the SVG.
 */
export function lineChart({ series, height = 120, unit = '' }) {
  const n = Math.max(...series.map((s) => s.values.length), 2);
  const vals = series.flatMap((s) => s.values).filter((v) => v != null);
  if (!vals.length) return `<div class=empty style="padding:18px">no data yet</div>`;
  const max = Math.max(...vals, 1), pad = { l: 44, r: 8, t: 8, b: 16 }, w = W - pad.l - pad.r, h = height - pad.t - pad.b;
  const x = (i) => pad.l + (n === 1 ? 0 : (i / (n - 1)) * w), y = (v) => pad.t + h - (v / max) * h;
  const grid = [0, .5, 1].map((f) => `<line x1="${pad.l}" x2="${W - pad.r}" y1="${y(max * f)}" y2="${y(max * f)}" stroke="var(--line)" stroke-dasharray="2 3"/><text x="${pad.l - 6}" y="${y(max * f) + 3}" text-anchor="end" fill="var(--dim)" font-size="10">${nice(max * f)}</text>`).join('');
  const lines = series.map((s) => {
    const pts = s.values.map((v, i) => (v == null ? null : [x(i), y(v), v, i])).filter(Boolean); if (!pts.length) return '';
    const d = pts.map((p, i) => `${i ? 'L' : 'M'}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join('');
    const last = pts[pts.length - 1];
    const dots = pts.length <= 60 ? pts.map((p) => `<circle cx="${p[0].toFixed(1)}" cy="${p[1].toFixed(1)}" r="6" fill="transparent"><title>${esc(s.name)}: ${nice(p[2])}${unit}${s.label?.[p[3]] ? ' · ' + esc(s.label[p[3]]) : ''}</title></circle>`).join('') : '';
    return `<path d="${d}L${last[0]},${pad.t + h}L${pts[0][0]},${pad.t + h}Z" fill="${s.color}" opacity=".08"/><path d="${d}" fill="none" stroke="${s.color}" stroke-width="1.6" ${s.dash ? 'stroke-dasharray="4 3"' : ''} stroke-linejoin="round"/><circle cx="${last[0]}" cy="${last[1]}" r="3" fill="${s.color}"/>${dots}`;
  }).join('');
  return `<svg viewBox="0 0 ${W} ${height}" width="100%" preserveAspectRatio="none" style="display:block;height:${height}px">${grid}${lines}</svg>`;
}

/**
 * Draw the colour key for a chart.
 * @param {Array<{name: string, color: string}>} series
 * @returns {string} HTML
 */
export function legend(series) {
  return `<div class=legend>${series.map((s) => `<span><i style="background:${s.color}"></i>${esc(s.name)}</span>`).join('')}</div>`;
}

/**
 * Draw a tiny sparkline for a stat tile.
 * @param {number[]} values
 * @param {string} [color='var(--blue)']
 * @returns {string} HTML containing the SVG.
 */
export function spark(values, color = 'var(--blue)') {
  const v = values.filter((x) => x != null); if (v.length < 2) return '';
  const max = Math.max(...v, 1), w = 120, h = 26, pts = values.map((x, i) => `${(i / (values.length - 1)) * w},${h - 2 - ((x ?? 0) / max) * (h - 4)}`).join(' ');
  return `<svg viewBox="0 0 ${w} ${h}" width="100%" height="${h}" preserveAspectRatio="none"><polyline points="${pts}" fill="none" stroke="${color}" stroke-width="1.5" stroke-linejoin="round"/></svg>`;
}

// Half-circle gauge. value/max set the arc; sub is the small line under the number.
/**
 * Draw a half-circle gauge.
 * @param {object} opts
 * @param {number} opts.value - Current value.
 * @param {number} opts.max - Value at which the arc is full.
 * @param {string} opts.label - Caption above the dial.
 * @param {string} [opts.sub=''] - Small text below.
 * @param {string} [opts.color='var(--green)']
 * @returns {string} HTML containing the SVG.
 */
export function gauge({ value, max, label, sub = '', color = 'var(--green)' }) {
  const r = 54, cx = 70, cy = 66, f = Math.max(0, Math.min(1, value / (max || 1))), ex = cx - r * Math.cos(Math.PI * f), ey = cy - r * Math.sin(Math.PI * f);
  return `<div class=gauge><div class=k>${esc(label)}</div><svg viewBox="0 0 140 76" width="100%" style="max-width:220px"><path d="M${cx - r},${cy} A${r},${r} 0 0 1 ${cx + r},${cy}" fill="none" stroke="var(--line)" stroke-width="10" stroke-linecap="round"/>${f > 0 ? `<path d="M${cx - r},${cy} A${r},${r} 0 0 1 ${ex.toFixed(1)},${ey.toFixed(1)}" fill="none" stroke="${color}" stroke-width="10" stroke-linecap="round"/>` : ''}<text x="${cx}" y="${cy - 8}" text-anchor="middle" fill="var(--text)" font-size="22" font-weight="600">${nice(value)}</text></svg><div class=sub>${esc(sub)}</div></div>`;
}
