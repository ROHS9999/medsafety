export const todayISO = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);

export function fmtDate(s) {
  if (!s) return '—';
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s);
  if (!m) return s;
  return new Date(+m[1], +m[2] - 1, +m[3]).toLocaleDateString(undefined, { day: '2-digit', month: 'short', year: 'numeric' });
}

export const show = (v) => (v === null || v === undefined || v === '' ? '—' : v);

// Lower number = shown first. Matches the order the guide asks for (Avoid first).
const RANK = { avoid: 0, major: 1, caution: 2, moderate: 3, minor: 4 };
export const levelRank = (l) => RANK[String(l || '').toLowerCase()] ?? 5;
export const bySeverity = (key) => (a, b) => levelRank(a[key]) - levelRank(b[key]);
