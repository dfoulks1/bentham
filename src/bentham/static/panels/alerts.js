import { esc, tag, time, addRow } from './_util.js';
// Rule hits from rules.js. Select a row for the trigger and its neighbours.
export default {
  title: 'Alerts', group: 'Security', order: 20, size: 'm',
  onEvent(ev, body) {
    if (ev.src !== 'alert') return;
    addRow(body, `${time(ev.t)}<span class="tag sev-${esc(ev.severity)}">${esc(ev.severity)}</span><b>${esc(ev.rule)}</b> <span class=dimtxt>${esc(ev.msg)}</span>`, `sev-${ev.severity}`);
  },
};
