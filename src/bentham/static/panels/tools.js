import { esc, tag, time, addRow, agentTag } from './_util.js';
// Tool calls from hooks (Pre) and the transcript. Backgrounded Bash is flagged in red.
/**
 * Tool calls: from hooks (`PreToolUse`) and the transcript. Backgrounded calls are flagged.
 * @type {Panel}
 */
export default {
  title: 'Tool calls', group: 'Activity',
  /**
   * Add a row if the event belongs to this tile.
   * @param {object} ev - An event.
   * @param {HTMLElement} body - The tile body.
   */
  onEvent(ev, body) {
    const hook = ev.src === 'hook' && ev.kind === 'PreToolUse', tr = ev.src === 'transcript' && ev.kind === 'tool_use';
    if (!hook && !tr) return;
    const bg = ev.bg || ev.input?.run_in_background;
    const arg = ev.input?.command ?? ev.input?.file_path ?? ev.input?.pattern ?? JSON.stringify(ev.input ?? {});
    addRow(body, `${time(ev.t)}${agentTag(ev)}${tag(ev.src)}<b>${esc(ev.tool)}</b>${bg ? ' ' + '<span class="tag alert">background</span>' : ''} <span class=dimtxt>${esc(String(arg).slice(0, 300))}</span>`, bg ? 'bg' : '');
  },
};
