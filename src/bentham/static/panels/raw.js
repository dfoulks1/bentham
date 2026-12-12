import { esc, tag, time, addRow } from './_util.js';
export default { title: 'Raw', group: 'Activity', onEvent(ev, body) { addRow(body, `${time(ev.t)}${tag(ev.src)}<span class=dimtxt>${esc(JSON.stringify(ev).slice(0, 300))}</span>`, '', 150); } };
