import { esc, tag, time, addRow } from './_util.js';
/**
 * Raw: every event, truncated to 300 characters.
 * @type {Panel}
 */
export default { title: 'Raw', group: 'Activity', onEvent(ev, body) { addRow(body, `${time(ev.t)}${tag(ev.src)}<span class=dimtxt>${esc(JSON.stringify(ev).slice(0, 300))}</span>`, '', 150); } };
