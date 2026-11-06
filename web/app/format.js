// Small formatting helpers shared by both layouts.

export const pad = (n) => String(n).padStart(2, '0');

export function hms(t) {
  t = Math.max(0, Math.round(Number(t) || 0));
  return `${pad(Math.floor(t / 3600))}:${pad(Math.floor((t % 3600) / 60))}:${pad(t % 60)}`;
}

export function shortDur(t) {
  if (t == null) return '';
  t = Math.round(t);
  const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), s = t % 60;
  return (h ? `${h}:${pad(m)}` : String(m)) + ':' + pad(s);
}

/** "1:12", "01:12", "1:01:12" or "72" -> seconds; null if it isn't a time. */
export function parseHms(str) {
  const t = String(str || '').trim();
  if (!/^\d{1,3}(:\d{1,2}){0,2}$/.test(t)) return null;
  const p = t.split(':').map(Number);
  for (let i = 1; i < p.length; i++) if (p[i] > 59) return null;
  return p.reduce((a, x) => a * 60 + x, 0);
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
export function fmtDate(n) {
  if (!n) return '';
  const y = Math.floor(n / 10000), m = Math.floor(n / 100) % 100, d = n % 100;
  return `${d} ${MONTHS[m - 1] || ''} ${y}`;
}

export function totalText(sec) {
  const h = Math.floor(sec / 3600), m = Math.round((sec % 3600) / 60);
  return h ? `${h} h ${m} min` : `${m} min`;
}

export function fmtSize(bytes) {
  if (!bytes || bytes <= 0) return '—';
  const mb = bytes / 1e6;
  if (mb >= 1000) return (mb / 1000).toFixed(2) + ' GB';
  if (mb >= 10) return Math.round(mb) + ' MB';
  return mb.toFixed(1) + ' MB';
}

export const cleanChannel = (c) => String(c || '').replace(/ - Topic$/, '');
export const fileBase = (item) => `${item.title || item.id} - ${cleanChannel(item.channel)}`;

export function plural(n, one, many) { return `${n} ${n === 1 ? one : (many || one + 's')}`; }
