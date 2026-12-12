import { tag, time, addRow, agentTag, esc } from './_util.js';
import { series } from './_series.js';
// One row per assistant message. The graphs and gauges are their own tiles (panels/charts.js).
/**
 * Token log: one row per assistant message (transcript usage) or LLM proxy request. The graphs are separate tiles (`charts.js`).
 * @type {Panel}
 */
export default {
  title: 'Token log', group: 'Tokens', order: 35, size: 's',
  /**
   * Add a row if the event belongs to this tile.
   * @param {object} ev - An event.
   * @param {HTMLElement} body - The tile body.
   */
  onEvent(ev, body) {
    if (ev.src === 'llm' && ev.kind === 'request' && ev.out != null) {
      addRow(body, `${time(ev.t)}${agentTag(ev)}${tag('llm')}${esc(ev.model ?? '')} in <span class=num>${ev.in ?? '–'}</span> out <span class=num>${ev.out}</span>${ev.tok_s ? ` <b>${ev.tok_s} tok/s</b>` : ''} <span class=dimtxt>${ev.dur_ms} ms${ev.ttft_ms != null ? ` · ttft ${ev.ttft_ms} ms` : ''}</span>`); return;
    }
    if (ev.src !== 'transcript' || ev.kind !== 'usage') return;
    const u = series.usage[series.usage.length - 1];
    addRow(body, `${time(ev.t)}${tag('transcript')}in <span class=num>${ev.in}</span> out <span class=num>${ev.out}</span> cache <span class=num>${u?.cache ?? 0}</span> <span class=dimtxt>(r ${ev.cache_read ?? 0} / w ${ev.cache_write ?? 0})</span>${u?.toks ? ` <b>~${u.toks.toFixed(1)} tok/s</b>` : ''}`);
  },
};
