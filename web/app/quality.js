// The quality list (PLAN §7): one grouped list, MP4 then MP3.
// Standard MP4 entries always show (greyed when a video lacks them); 2K/4K/8K only when a video has them.

export const MP3_RATES = ['320', '256', '192', '160', '128', '96', '64'];
export const MP4_HI = ['4320p60', '4320p', '2160p60', '2160p', '1440p60', '1440p'];
export const MP4_STD = ['1080p60', '1080p', '720p60', '720p', '480p', '360p', '240p', '144p'];

export const keyHeight = (k) => parseInt(k, 10) || 0;
export const keyIs60 = (k) => /p60$/.test(k);

export function qName(key) {
  const h = keyHeight(key);
  const tag = { 4320: ' (8K)', 2160: ' (4K)', 1440: ' (2K)' }[h] || '';
  return `${h}p${keyIs60(key) ? ' 60fps' : ''}${tag}`;
}

export const choiceLabel = (c) => (c.kind === 'mp3' ? `MP3 · ${c.q} kbps` : `MP4 · ${qName(c.q)}`);

export const detailsKnown = (item) => item.status === 'ready';
export const hasQ = (item, key) => (item.qualities || []).some((q) => q.key === key);

/** The key itself if the video has it, else the same height at the other frame rate, else the closest below. */
export function fallbackQ(item, key) {
  if (!detailsKnown(item) || hasQ(item, key)) return key;
  const qs = (item.qualities || []).slice().sort((a, b) => b.height - a.height || Number(b.fps60) - Number(a.fps60));
  if (!qs.length) return key;
  const h = keyHeight(key);
  const same = qs.find((q) => q.height === h);
  if (same) return same.key;
  const below = qs.find((q) => q.height < h);
  return (below || qs[qs.length - 1]).key;
}

export function clipDur(item) {
  const t = item.choice && item.choice.trim;
  if (t) return Math.max(0, t.end - t.start);
  return item.duration || 0;
}

/** Estimated bytes for one video with a given kind/quality (clip-aware). null if unknown. */
export function sizeFor(item, kind, q) {
  const dur = clipDur(item);
  if (!dur) return null;
  if (kind === 'mp3') return Number(q) * dur * 125;
  const found = (item.qualities || []).find((x) => x.key === q);
  if (!found || !found.size || !item.duration) return null;
  return found.size * (dur / item.duration);
}

export const itemSize = (item) => sizeFor(item, item.choice.kind, item.choice.q);

/** View model for the quality list. items: one video (row mode) or several (bulk mode). */
export function qualityOptions(items, current, { bulk = false } = {}) {
  const single = !bulk && items.length === 1 ? items[0] : null;
  const total = (kind, key) => items.reduce((a, it) => a + (sizeFor(it, kind, kind === 'mp4' ? fallbackQ(it, key) : key) || 0), 0);
  const known = single ? detailsKnown(single) : true;
  const hiKeys = single ? MP4_HI.filter((k) => hasQ(single, k)) : MP4_HI.filter((k) => items.some((it) => hasQ(it, k)));
  const mp4 = hiKeys.concat(MP4_STD).map((key) => {
    const ok = !single || !known || hasQ(single, key);
    const size = single ? (ok ? sizeFor(single, 'mp4', key) : null) : total('mp4', key);
    return { key, label: qName(key), size, ok, disabled: !ok, on: current.kind === 'mp4' && current.q === key };
  });
  const mp3 = MP3_RATES.map((r) => ({
    key: r, label: `${r} kbps${r === '128' ? ' · default' : ''}`, ok: true, disabled: false,
    size: single ? sizeFor(single, 'mp3', r) : total('mp3', r), on: current.kind === 'mp3' && current.q === r,
  }));
  return { mp4, mp3 };
}
