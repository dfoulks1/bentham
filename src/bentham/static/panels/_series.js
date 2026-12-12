// Shared time series, fed by every event. Charts and tile sparklines read from here.
const CAP = 20000;
const cap = (a) => { if (a.length > CAP) a.splice(0, a.length - CAP); };
export const series = {
  events: [], tools: [], usage: [], procs: [], alive: new Set(),
  add(ev) {
    this.events.push(ev.t); cap(this.events);
    if (ev.src === 'hook' && ev.kind === 'PreToolUse') { this.tools.push(ev.t); cap(this.tools); }
    if (ev.src === 'transcript' && ev.kind === 'usage') {
      const prev = this.usage[this.usage.length - 1], dt = prev ? (ev.t - prev.t) / 1000 : 0;
      this.usage.push({ t: ev.t, in: ev.in || 0, out: ev.out || 0, cr: ev.cache_read || 0, cw: ev.cache_write || 0, cache: (ev.cache_read || 0) + (ev.cache_write || 0), toks: dt > 0 ? (ev.out || 0) / dt : 0 }); cap(this.usage);
    }
    if (ev.src === 'llm' && ev.kind === 'request' && ev.out != null) { // Ollama / LM Studio / OpenAI-compatible, via the proxy
      this.usage.push({ t: ev.t, in: ev.in || 0, out: ev.out || 0, cr: 0, cw: 0, cache: 0, toks: ev.tok_s || 0, agent: ev.agent }); cap(this.usage);
    }
    if (ev.src === 'proc') { ev.kind === 'start' ? this.alive.add(ev.pid) : this.alive.delete(ev.pid); this.procs.push([ev.t, this.alive.size]); cap(this.procs); }
  },
  // counts per bucket for the last `n` buckets ending now
  rate(times, bucketMs = 5000, n = 60) {
    const end = Math.ceil(Date.now() / bucketMs) * bucketMs, out = new Array(n).fill(0);
    for (let i = times.length - 1; i >= 0; i--) { const k = n - 1 - Math.floor((end - times[i]) / bucketMs); if (k < 0) break; if (k < n) out[k]++; }
    return out;
  },
  aliveOverTime(bucketMs = 5000, n = 60) {
    const end = Math.ceil(Date.now() / bucketMs) * bucketMs, out = new Array(n).fill(null); let j = 0, cur = 0;
    for (let k = 0; k < n; k++) { const edge = end - (n - 1 - k) * bucketMs; while (j < this.procs.length && this.procs[j][0] <= edge) cur = this.procs[j++][1]; out[k] = cur; }
    return out;
  },
};
