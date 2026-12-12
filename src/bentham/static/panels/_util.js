export const esc = (s) => String(s ?? '').replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
export const clock = (t) => new Date(t).toLocaleTimeString([], { hour12: false });
export const tag = (src) => `<span class="tag ${esc(src)}">${esc(src)}</span>`;
export const time = (t) => `<span class=t>${clock(t)}</span>`;
export function addRow(body, html, cls = '', max = 400) {
  body.querySelector('.empty')?.remove();
  const d = document.createElement('div'); d.className = 'row ' + cls; d.innerHTML = html;
  const q = document.body.dataset.filter; if (window.__cur?._n) d.dataset.n = window.__cur._n; d.dataset.agent = window.__cur?.agent || 'claude'; if (q && !d.textContent.toLowerCase().includes(q)) d.classList.add('hide');
  body.dataset.count = (+body.dataset.count || 0) + 1;
  const chart = body.querySelector(':scope > .chart'); chart ? chart.after(d) : body.prepend(d);
  while (body.children.length > max) body.lastChild.remove();
}
export const agentTag = (ev) => (ev?.agent && ev.agent !== 'claude' ? `<span class="tag agent">${esc(ev.agent)}</span>` : '');
