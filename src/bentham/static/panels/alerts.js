import { esc, tag, time, addRow } from './_util.js';
// Rule hits from rules.js. Select a row for the trigger and its neighbours.
/**
 * Alerts: each rule hit stored by the server (`src: alert`). Select a row to open the triggering event and its neighbours.
 * @type {Panel}
 */
export default {
  title: 'Alerts', group: 'Security', order: 20, size: 'm',
  /**
   * Add a row if the event belongs to this tile.
   * @param {object} ev - An event.
   * @param {HTMLElement} body - The tile body.
   */
  onEvent(ev, body) {
    if (ev.src !== 'alert') return;
    addRow(body, `${time(ev.t)}<span class="tag sev-${esc(ev.severity)}">${esc(ev.severity)}</span><b>${esc(ev.rule)}</b> <span class=dimtxt>${esc(ev.msg)}</span>`, `sev-${ev.severity}`);
  },
};
