import { esc, tag, time, addRow } from './_util.js';
const FILE_TOOLS = new Set(['Read', 'Edit', 'Write', 'NotebookEdit', 'MultiEdit']);
export default {
  title: 'Files', group: 'Activity',
  onEvent(ev, body) {
    if (ev.src === 'hook' && ev.kind === 'PreToolUse' && FILE_TOOLS.has(ev.tool)) addRow(body, `${time(ev.t)}${tag('hook')}<b>${esc(ev.tool)}</b> ${esc(ev.input?.file_path ?? ev.input?.notebook_path ?? '')}`);
    if (ev.src === 'strace') addRow(body, `${time(ev.t)}${tag('strace')}${esc(ev.line)}`);
  },
};
