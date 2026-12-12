import { esc } from './_util.js';
// A running tally of what this session did. Counts come from the log, not from anything Claude reports about itself.
const S = { tools: {}, written: new Set(), read: new Set(), hosts: new Set(), alerts: { high: 0, medium: 0, low: 0, info: 0 }, bg: 0, failed: 0, cmds: 0, first: null, lastHook: 0, lastTranscript: 0, gaps: 0 };
const WRITE = new Set(['Edit', 'Write', 'NotebookEdit', 'MultiEdit']);
/**
 * Horizontal bars for the ten largest entries of a count object.
 * @param {Object<string, number>} o
 * @returns {string} HTML
 */
const bars = (o) => { const e = Object.entries(o).sort((a, b) => b[1] - a[1]).slice(0, 10), m = Math.max(1, ...e.map((x) => x[1])); return e.length ? e.map(([k, v]) => `<div class=bar><span>${esc(k)}</span><i style="width:${(100 * v) / m}%"></i><span>${v}</span></div>`).join('') : '<span class=dimtxt>nothing yet</span>'; };
/**
 * The most recent `n` members of a set as a list.
 * @param {Set<string>} set
 * @param {number} [n=12]
 * @returns {string} HTML
 */
const list = (set, n = 12) => set.size ? `<ul>${[...set].slice(-n).reverse().map((x) => `<li>${esc(x)}</li>`).join('')}</ul>` : '<span class=dimtxt>none</span>';
/**
 * Session audit: a running tally of what the session did, built from the event stream (tool counts, alerts, files read and written, hosts contacted, source heartbeat). It reports what the sources saw; it cannot prove nothing else happened.
 * @type {Panel}
 */
export default {
  title: 'Session audit', group: 'Security', order: 10, size: 'l',
  /**
   * Build the tally box and redraw it every 2 seconds.
   * @param {HTMLElement} body
   */
  render(body) {
    body.querySelector('.empty')?.remove();
    const box = document.createElement('div'); box.className = 'audit'; body.append(box);
    const draw = () => {
      const a = S.alerts, now = Date.now(), age = (t) => (t ? `${Math.round((now - t) / 1000)}s ago` : 'never');
      box.innerHTML = `<div><h4>Tool calls (${Object.values(S.tools).reduce((x, y) => x + y, 0)})</h4>${bars(S.tools)}</div>
<div><h4>Alerts</h4>${bars({ high: a.high, medium: a.medium, low: a.low, info: a.info })}<div class=bar><span>background</span><i style="width:0"></i><span>${S.bg}</span></div><div class=bar><span>failed calls</span><i style="width:0"></i><span>${S.failed}</span></div><div class=bar><span>coverage gaps</span><i style="width:0"></i><span>${S.gaps}</span></div></div>
<div><h4>Files written (${S.written.size})</h4>${list(S.written)}</div>
<div><h4>Files read (${S.read.size})</h4>${list(S.read)}</div>
<div><h4>Hosts contacted by tools (${S.hosts.size})</h4>${list(S.hosts)}</div>
<div><h4>Source heartbeat</h4><ul><li>hooks: ${age(S.lastHook)}</li><li>transcript: ${age(S.lastTranscript)}</li></ul></div>
<div class=note>Built from hooks, the transcript, /proc and OTLP, outside Claude. It shows what those sources saw. It cannot prove nothing else happened: a process running as your user can stop or edit this monitor. For a stronger guarantee run it as another user, or watch the kernel with auditd or strace (see docs/security.md).</div>`;
    };
    draw(); setInterval(draw, 2000);
  },
  /**
   * Update the tally for one event.
   * @param {object} ev
   */
  onEvent(ev) {
    if (ev.src === 'hook') { S.lastHook = ev.t; if (ev.kind === 'PreToolUse') { S.tools[ev.tool] = (S.tools[ev.tool] || 0) + 1; const f = ev.input?.file_path || ev.input?.notebook_path; if (f) (WRITE.has(ev.tool) ? S.written : S.read).add(f); if (ev.tool === 'Bash') S.cmds++; if (ev.input?.run_in_background) S.bg++; } if (ev.ok === false) S.failed++; }
    if (ev.src === 'transcript') S.lastTranscript = ev.t;
    if (ev.src === 'net' && ev.kind === 'connect') S.hosts.add(`${ev.remote}  (${(ev.cmd || '').split(' ')[0].split('/').pop()})`);
    if (ev.src === 'alert') { S.alerts[ev.severity] = (S.alerts[ev.severity] || 0) + 1; if (ev.rule === 'coverage-gap') S.gaps++; }
  },
};
