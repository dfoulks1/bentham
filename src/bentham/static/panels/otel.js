import { tag, time, addRow } from './_util.js';
// OTLP/JSON log records. Field names follow the monitoring docs (api_request: output_tokens, duration_ms, ttft_ms, cost_usd).
// UNTESTED against a real payload: attribute shape and the event.name key are assumed. Check Raw if nothing shows.
const val = (v) => v && (v.stringValue ?? v.intValue ?? v.doubleValue ?? v.boolValue);
const attrs = (a = []) => Object.fromEntries(a.map((x) => [x.key, val(x.value)]));
export default {
  title: 'API requests', group: 'Tokens',
  onEvent(ev, body) {
    if (ev.src !== 'otlp' || !ev.path?.endsWith('/logs')) return;
    for (const rl of ev.body?.resourceLogs || []) for (const sl of rl.scopeLogs || []) for (const r of sl.logRecords || []) {
      const a = attrs(r.attributes), name = a['event.name'] || val(r.body) || '';
      if (!String(name).includes('api_request')) continue;
      const out = Number(a.output_tokens), s = Number(a.duration_ms) / 1000;
      addRow(body, `${time(ev.t)}${tag('otlp')}${a.model} in <span class=num>${a.input_tokens}</span> out <span class=num>${a.output_tokens}</span> ttft ${a.ttft_ms}ms ${s ? `<b>${(out / s).toFixed(1)} tok/s</b>` : ''} <span class=dimtxt>$${a.cost_usd}</span>`);
    }
  },
};
