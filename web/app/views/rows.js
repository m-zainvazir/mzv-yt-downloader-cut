// Per-video view logic shared by both layouts (row text, switches, job state).
import { state, patchOne } from '../store.js';
import { choiceLabel, itemSize } from '../quality.js';
import { fmtDate, fmtSize, hms } from '../format.js';

export const isChecking = (it) => it.status === 'listed' || it.status === 'checking';

export function jobFor(id) {
  let found = null;
  for (const j of state.jobs) if (j.item_id === id && j.kind !== 'subtitles' && (!found || j.created > found.created)) found = j;
  return found;
}

const SHORT_STAGE = { Downloading: '', Starting: 'Starting…', Cutting: 'Cutting…' };

export function jobState(id) {
  const j = jobFor(id);
  if (!j) return { st: 'idle', pct: 0, job: null, label: '' };
  const st = { queued: 'queued', active: 'active', done: 'done', skipped: 'done', failed: 'failed' }[j.status] || 'idle';
  const pct = Math.round(j.progress || 0);
  let label = `${pct}%`;
  const wait = st === 'active' && /trying again in (\d+) s/.exec(j.stage || '');  // YouTube "not a bot" pause
  if (wait) label = `Retry in ${wait[1]}s`;
  else if (st === 'active' && j.stage && j.stage !== 'Downloading') label = SHORT_STAGE[j.stage] || 'Finishing…';
  const indeterminate = !!wait || (st === 'active' && (j.stage === 'Cutting' || j.stage === 'Starting') && pct < 2);
  return { st, pct, job: j, label, indeterminate, skipped: j.status === 'skipped' };
}

/** Downloaded in an earlier session (this session's downloads show "Saved" on the row instead). */
export const downloadedBefore = (id) => !jobFor(id) && state.history.some((h) => h.video_id === id);

export function rowModel(it) {
  const ck = !isChecking(it);
  const has = (it.tracks || []).length > 0;
  const isMp4 = it.choice.kind === 'mp4';
  const lyr = it.lyrics;
  const wAvail = ck && (isMp4 ? has : !!lyr);
  const wOn = wAvail && (isMp4 ? it.choice.subs.with_video !== 'off' : it.choice.lyrics_on);
  const wText = !ck ? 'Checking…' : (isMp4 ? (has ? (it.choice.subs.with_video === 'burn' ? 'Burn in' : 'Embed') : 'No subtitles')
    : (lyr ? (lyr.source === 'auto' ? 'Lyrics · auto' : 'Lyrics') : 'No lyrics found'));
  const size = itemSize(it);
  const t = it.choice.trim;
  return {
    ck, has, isMp4, wAvail, wOn, wText,
    meta: [it.channel, fmtDate(it.upload_date)].filter(Boolean).join(' · ') || (ck ? '' : 'Reading details…'),
    qText: choiceLabel(it.choice),
    sizeText: size ? '≈ ' + fmtSize(size) + (t ? ' (clip)' : '') : (ck ? '' : 'checking…'),
    subsBtn: has || !!lyr,
    subsText: has ? (it.choice.subs.langs.length ? it.choice.subs.langs.map((c) => c.toUpperCase()).join(', ') + ' · ' + it.choice.subs.fmt.toUpperCase() : 'Pick a language') : 'Lyrics only',
    trimText: t ? `${hms(t.start)} – ${hms(t.end)}` + (isMp4 ? ' · ' + (t.mode === 'precise' ? 'Precise' : 'Fast') : '') : '',
    hasSubs: (isMp4 && it.choice.subs.with_video !== 'off' && has) || (!isMp4 && it.choice.lyrics_on && !!lyr),
  };
}

export function toggleQuick(it) {
  if (isChecking(it)) return;
  if (it.choice.kind === 'mp4') {
    if (!(it.tracks || []).length) return;
    const on = it.choice.subs.with_video !== 'off';
    const subs = on ? { with_video: 'off' } : { with_video: 'embed' };
    if (!on && !it.choice.subs.langs.length) subs.langs = [it.tracks[0].lang];
    patchOne(it.id, { subs });
  } else if (it.lyrics) {
    patchOne(it.id, { lyrics_on: !it.choice.lyrics_on });
  }
}
