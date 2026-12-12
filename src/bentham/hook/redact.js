// Strip anything that could be a secret before it reaches the log or the page.
const PATTERNS = [/(--?token[= ]+)\S+/gi, /\bs\.[A-Za-z0-9]{20,}\b/g, /\bENC\[[^\]]*\]?/g, /(password|secret|api[_-]?key|token)=\S+/gi];
const redact = (s) => PATTERNS.reduce((a, re) => a.replace(re, (m, p1) => (typeof p1 === 'string' ? p1 + '[REDACTED]' : '[REDACTED]')), String(s)).slice(0, 400);
// Tool inputs: keep what says WHAT was touched, drop bodies.
const BODY_KEYS = new Set(['content', 'new_string', 'old_string', 'new_source', 'edits', 'newStr', 'oldStr', 'body', 'contextSummary', 'taskResult']);
const safeInput = (inp) => Object.fromEntries(Object.entries(inp || {}).filter(([k]) => !BODY_KEYS.has(k)).map(([k, v]) => [k, typeof v === 'string' ? redact(v) : v]));
module.exports = { redact, safeInput };
