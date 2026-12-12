import { esc, tag, time, addRow } from './_util.js';
// Every process under a claude process, from /proc polling (catches what Bash spawned, backgrounded or not).
export default {
  title: 'Processes', group: 'Activity',
  onEvent(ev, body) {
    if (ev.src !== 'proc') return;
    addRow(body, `${time(ev.t)}${tag('proc')}${ev.kind === 'start' ? '▶' : '■'} <b>${ev.pid}</b>${ev.ppid ? ` <span class=dimtxt>← ${ev.ppid}</span>` : ''} ${esc(ev.cmd)}`, ev.kind === 'exit' ? 'dim' : '');
  },
};
