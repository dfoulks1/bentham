import { esc, tag, time, addRow } from './_util.js';
// Every process under a claude process, from /proc polling (catches what Bash spawned, backgrounded or not).
/**
 * Processes: every process under a watched agent, from `/proc` polling. Catches what Bash spawned, backgrounded or not.
 * @type {Panel}
 */
export default {
  title: 'Processes', group: 'Activity',
  /**
   * Add a row if the event belongs to this tile.
   * @param {object} ev - An event.
   * @param {HTMLElement} body - The tile body.
   */
  onEvent(ev, body) {
    if (ev.src !== 'proc') return;
    addRow(body, `${time(ev.t)}${tag('proc')}${ev.kind === 'start' ? '▶' : '■'} <b>${ev.pid}</b>${ev.ppid ? ` <span class=dimtxt>← ${ev.ppid}</span>` : ''} ${esc(ev.cmd)}`, ev.kind === 'exit' ? 'dim' : '');
  },
};
