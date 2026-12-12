/**
 * @file Helpers shared by the panels: escaping, timestamps, tags and the row writer.
 *
 * @typedef {object} Panel
 * @property {string} title - Tile heading; also the key its layout is saved under, so renaming a panel forgets its saved size and place.
 * @property {string} [group] - Tab the tile belongs to (`Tokens`, `Security`, `Activity`, or your own). Default `Other`.
 * @property {number} [order] - Sort key for the default order; lower comes first. Default 50.
 * @property {'s'|'m'|'l'} [size] - Default width: one column, two columns, or the full row. Default `s`.
 * @property {function(HTMLElement): void} [render] - Called once with the tile body, to build static content (charts, gauges).
 * @property {function(object, HTMLElement, HTMLElement): void} [onEvent] - Called for every event with `(event, body, section)`. Write rows with {@link addRow}.
 */
/**
 * Escape `&`, `<` and `>` for safe insertion into HTML. `null` and `undefined` become the empty string.
 * @param {*} s
 * @returns {string}
 */
export const esc = (s) => String(s ?? '').replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
/**
 * Format an epoch-millisecond time as `HH:MM:SS` in the local zone, 24-hour.
 * @param {number} t
 * @returns {string}
 */
export const clock = (t) => new Date(t).toLocaleTimeString([], { hour12: false });
/**
 * A coloured source label, such as `hook` or `net`. The CSS class `tag <src>` sets the colour.
 * @param {string} src
 * @returns {string} HTML
 */
export const tag = (src) => `<span class="tag ${esc(src)}">${esc(src)}</span>`;
/**
 * A dimmed timestamp span for the start of a row.
 * @param {number} t - Epoch milliseconds.
 * @returns {string} HTML
 */
export const time = (t) => `<span class=t>${clock(t)}</span>`;
/**
 * Add one row to a tile body, newest first, and trim the tile to `max` rows.
 * The row carries the current event's id in `data-n` (so clicking it opens the report drawer) and its agent in `data-agent`, and is hidden at once if it does not match the active filter.
 * @param {HTMLElement} body - The tile body passed to `onEvent`.
 * @param {string} html - Row content; escape every value with {@link esc}.
 * @param {string} [cls=''] - Extra CSS classes, for example `bg`, `dim` or `sev-high`.
 * @param {number} [max=400] - Most rows to keep.
 */
export function addRow(body, html, cls = '', max = 400) {
  body.querySelector('.empty')?.remove();
  const d = document.createElement('div'); d.className = 'row ' + cls; d.innerHTML = html;
  const q = document.body.dataset.filter; if (window.__cur?._n) d.dataset.n = window.__cur._n; d.dataset.agent = window.__cur?.agent || 'claude'; if (q && !d.textContent.toLowerCase().includes(q)) d.classList.add('hide');
  body.dataset.count = (+body.dataset.count || 0) + 1;
  const chart = body.querySelector(':scope > .chart'); chart ? chart.after(d) : body.prepend(d);
  while (body.children.length > max) body.lastChild.remove();
}
/**
 * A tag naming the agent, shown only for agents other than Claude.
 * @param {object} ev - An event.
 * @returns {string} HTML, or the empty string
 */
export const agentTag = (ev) => (ev?.agent && ev.agent !== 'claude' ? `<span class="tag agent">${esc(ev.agent)}</span>` : '');
