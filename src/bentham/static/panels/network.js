import { esc, tag, time, addRow } from './_util.js';
// Outbound TCP connections of processes under claude (loopback excluded), polled from /proc.
export default {
  title: 'Network', group: 'Security', order: 70, size: 's',
  onEvent(ev, body) {
    if (ev.src !== 'net') return;
    addRow(body, `${time(ev.t)}${tag('net')}${ev.kind === 'connect' ? '→' : '×'} <b>${esc(ev.remote)}</b> <span class=dimtxt>pid ${ev.pid} ${esc(ev.cmd)}</span>`, ev.kind === 'close' ? 'dim' : '');
  },
};
