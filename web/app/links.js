// Client-side link classification, only for the chips under the links box.
// The engine does the real work (engine/links.py); this mirrors its rules.

const ID = /^[A-Za-z0-9_-]{11}$/;
const HOSTS = ['youtube.com', 'youtu.be', 'youtube-nocookie.com'];

function isYouTube(host) {
  host = host.toLowerCase().replace(/\.$/, '');
  return HOSTS.some((h) => host === h || host.endsWith('.' + h));
}

export function classify(raw) {
  let s = raw.trim().replace(/^[<"'([]+|[>"')\]]+$/g, '');
  if (!/^https?:\/\//i.test(s)) {
    if (/^(www\.|m\.|music\.)?(youtube\.com|youtu\.be)\//i.test(s)) s = 'https://' + s;
    else return { raw, type: 'bad' };
  }
  let u;
  try { u = new URL(s); } catch { return { raw, type: 'bad' }; }
  if (!isYouTube(u.hostname)) return { raw, type: 'bad' };
  const v = u.searchParams.get('v');
  const list = u.searchParams.get('list');
  const path = u.pathname.replace(/\/{2,}/g, '/');
  if (u.hostname.toLowerCase().endsWith('youtu.be')) {
    const id = path.split('/')[1] || '';
    return ID.test(id) ? { raw, type: list ? 'mixed' : 'video' } : { raw, type: 'bad' };
  }
  if (/^\/shorts\/[A-Za-z0-9_-]{11}/.test(path)) return { raw, type: 'short' };
  if (/^\/live\/[A-Za-z0-9_-]{11}/.test(path)) return { raw, type: 'live' };
  if (/^\/(embed|v|e)\/[A-Za-z0-9_-]{11}/.test(path)) return { raw, type: 'video' };
  if (path.replace(/\/$/, '') === '/watch' && v && ID.test(v)) return { raw, type: list ? 'mixed' : 'video' };
  if (path.replace(/\/$/, '') === '/playlist' && list) return { raw, type: 'playlist' };
  const m = path.match(/^\/(@[^/]+|channel\/UC[\w-]{22}|c\/[^/]+|user\/[^/]+)(?:\/([a-z]+))?\/?$/i);
  if (m) {
    const t = { videos: 'videos', shorts: 'shorts', streams: 'live', live: 'live' }[(m[2] || '').toLowerCase()];
    return { raw, type: 'channel', tab: t || null };
  }
  return { raw, type: 'bad' };
}

export function splitLinks(text) {
  const seen = new Set();
  const out = [];
  for (const token of String(text || '').split(/[\s,]+/)) {
    if (!token || seen.has(token)) continue;
    seen.add(token);
    out.push(classify(token));
  }
  return out;
}

export const LINK_LABEL = {
  playlist: 'Playlist', mixed: 'Video in a playlist', video: 'Video', short: 'Short',
  channel: 'Channel', live: 'Live stream', bad: 'Not a YouTube link',
};
