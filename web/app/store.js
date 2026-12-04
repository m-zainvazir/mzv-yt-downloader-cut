// The shared "brain" for both layouts (PLAN §3): one state, one set of actions.
// The engine owns the list and each video's choices; this mirrors it and applies changes optimistically.

import { reactive, computed, watch } from '../vendor/vue.esm-browser.prod.js';
import { api, connectEvents } from './api.js';
import { fallbackQ, itemSize } from './quality.js';

const LS = {
  get(k, d) { try { const v = localStorage.getItem('mzv.' + k); return v == null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem('mzv.' + k, JSON.stringify(v)); } catch { /* private window */ } },
};

const darkQuery = window.matchMedia('(prefers-color-scheme: dark)');

export const state = reactive({
  connected: false,
  everConnected: false,
  demo: false,
  engine: null,
  deploy: null, // how the engine runs (desktop or server) and what it can show (PLAN §18)
  me: null, // who is logged in: {id, name, admin, auth}
  youtube: { blocked: false, since: null }, // YouTube refusing the engine right now (server banner)
  settings: null,
  list: { gen: 0, title: '', resolving: false, own_folder: false, sources: [], counts: { total: 0, checked: 0, unavailable: 0 } },
  items: {},
  order: [],
  ui: {
    input: LS.get('input', ''), mix: LS.get('mix', {}), tabs: LS.get('tabs', {}),
    sel: {}, lastSel: null, order: 'playlist', focus: null, pop: null,
    drawerOpen: false, drawerTab: 'active', histQuery: '', settingsOpen: false,
    defaults: { kind: 'mp3', q: '128', lang: 'keep', put: false, art: true },
    fetching: false, toast: null, systemDark: darkQuery.matches,
    settingsTab: 'me', pwOpen: false, now: Date.now(),
  },
  jobs: [],
  history: [],
});

darkQuery.addEventListener('change', (e) => { state.ui.systemDark = e.matches; });

// ---------------------------------------------------------------- derived

export const view = {
  items: computed(() => state.order.map((id) => state.items[id]).filter(Boolean)),
  sorted: computed(() => {
    const a = view.items.value.slice();
    const o = state.ui.order;
    if (o === 'date') a.sort((x, y) => (y.upload_date || 0) - (x.upload_date || 0));
    else if (o === 'title') a.sort((x, y) => (x.title || '').localeCompare(y.title || ''));
    else if (o === 'duration') a.sort((x, y) => (x.duration || 0) - (y.duration || 0));
    return a;
  }),
  available: computed(() => view.items.value.filter((it) => it.status !== 'unavailable')),
  selected: computed(() => view.available.value.filter((it) => state.ui.sel[it.id])),
  theme: computed(() => {
    const t = state.settings ? state.settings.theme : 'system';
    return t === 'system' ? (state.ui.systemDark ? 'dark' : 'light') : t;
  }),
  layout: computed(() => (state.settings ? state.settings.layout : 'table')),
  focusItem: computed(() => (state.ui.focus && state.items[state.ui.focus]) || null),
  isPlaylistList: computed(() => state.list.sources.some((s) => s.kind === 'playlist' || s.kind === 'channel')),
  server: computed(() => !!state.deploy && state.deploy.profile === 'server'),
  moreSource: computed(() => state.list.sources.find((s) => s.kind === 'channel' && (s.has_more || s.loading) && s.shown > 0) || null),
};

// ---------------------------------------------------------------- toasts

let toastTimer = null;
export function toast(text, level = 'info', action = null) {
  state.ui.toast = { text, level, action };
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { state.ui.toast = null; }, level === 'error' || action ? 8000 : 4500);
}

// ---------------------------------------------------------------- live updates

const pending = {}; // id -> number of choice changes not yet confirmed by the engine

function applySnapshot(list) {
  const { items, ...meta } = list;
  state.list = meta;
  const map = {};
  const order = [];
  for (const it of items || []) { map[it.id] = it; order.push(it.id); }
  state.items = map;
  state.order = order;
  for (const id of Object.keys(state.ui.sel)) if (!map[id]) delete state.ui.sel[id];
  if (state.ui.focus && !map[state.ui.focus]) state.ui.focus = null;
  ensureFocus();
}

function ensureFocus() {
  if (state.ui.focus && state.items[state.ui.focus]) return;
  const first = state.order.map((id) => state.items[id]).find((it) => it && it.status !== 'unavailable');
  state.ui.focus = first ? first.id : null;
}

function mergeItem(it) {
  const cur = state.items[it.id];
  if (!cur) return;
  const keep = pending[it.id] > 0 ? cur.choice : null;
  Object.assign(cur, it);
  if (keep) cur.choice = keep;
}

export function connect() {
  return connectEvents({
    hello(d) {
      const first = !state.everConnected;
      state.demo = d.demo;
      state.settings = d.settings;
      state.jobs = d.jobs || [];
      state.history = d.history || [];
      applySnapshot(d.list);
      state.deploy = d.deploy || null;
      state.me = d.me || null;
      state.youtube = d.youtube || { blocked: false, since: null };
      state.connected = true;
      state.everConnected = true;
      // On the desktop (A · Through Chrome) waiting files go to Chrome at once. On a server they wait in
      // Downloads with a Save button: someone coming back may be on another device (C4 mockup, option A).
      if (!view.server.value) for (const del of d.deliveries || []) deliver(del);
      else if (first && (d.deliveries || []).length) {
        const n = d.deliveries.length;
        toast(`${n} ${n === 1 ? 'file' : 'files'} finished while this tab was closed.`, 'info',
          { label: 'Open Downloads', run: () => { state.ui.drawerOpen = true; state.ui.drawerTab = 'active'; } });
      }
    },
    deliver(d) { deliver(d); },
    batch_done(d) {
      if (view.server.value) { serverBatchDone(d); return; }
      toast(d.failed ? `Downloads finished, ${d.failed} failed. See Downloads for details.` : 'All downloads finished. Windows also shows a notification, even if this tab is closed.', d.failed ? 'error' : 'info');
    },
    youtube(d) { state.youtube = d; },
    list(d) {
      state.ui.sel = {};
      state.ui.lastSel = null;
      state.ui.pop = null;
      state.ui.focus = null;
      applySnapshot(d);
    },
    added(d) {
      if (d.gen !== state.list.gen) return;
      for (const it of d.items) {
        if (state.items[it.id]) continue;
        state.items[it.id] = it;
        state.order.push(it.id);
      }
      ensureFocus();
    },
    items(d) {
      if (d.gen !== state.list.gen) return;
      for (const it of d.items) mergeItem(it);
    },
    meta(d) {
      if (d.gen < state.list.gen) return;
      Object.assign(state.list, d);
    },
    settings(d) { state.settings = d; },
    notice(d) { toast(d.text, d.level === 'error' ? 'error' : 'info'); },
    jobs(d) { state.jobs = d.jobs || []; },
    history(d) { state.history = d.items || []; },
    _open() { state.connected = true; },
    _error() { state.connected = false; },
  });
}

/** Save option A: hand finished files to Chrome. Claimed first so two open tabs don't both download it. */
async function deliver(d) {
  let files;
  try { files = (await api(`/deliveries/${encodeURIComponent(d.job_id)}/claim`, { method: 'POST' })).files; } catch { return; }
  await handOver(files);
}

/** Server: a finished file in Downloads. Waiting ones are claimed first; saved ones can be saved again. */
export async function saveJob(job) {
  if (job.waiting) { await deliver({ job_id: job.id }); return; }
  await handOver((job.files || []).map((name, i) => ({ url: `/api/files/${encodeURIComponent(job.id)}/${i}`, name })));
}

export async function saveAllWaiting() {
  for (const j of state.jobs.filter((x) => x.waiting)) await saveJob(j);
}

async function handOver(files) {
  for (const f of files) {
    const a = document.createElement('a');
    a.href = f.url;
    a.download = f.name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    await new Promise((r) => setTimeout(r, 400));
  }
}

// ---------------------------------------------------------------- server: notifications, account

const notifyOk = () => typeof Notification !== 'undefined' && Notification.permission === 'granted';
export const notifyOn = computed(() => !!(state.settings && state.settings.notify) && state.ui.notifyPerm === 'granted');
state.ui.notifyPerm = typeof Notification === 'undefined' ? 'unsupported' : Notification.permission;

function serverBatchDone(d) {
  const text = d.failed ? `Downloads finished, ${d.failed} failed. See Downloads for details.` : 'All downloads finished.';
  if (notifyOn.value && notifyOk() && document.visibilityState !== 'visible') {
    try { new Notification('MZV YT Downloader', { body: d.text || text, icon: '/static/favicon.png' }); } catch { /* not allowed here */ }
  }
  const ask = !notifyOn.value && state.ui.notifyPerm !== 'unsupported' && state.ui.notifyPerm !== 'denied';
  toast(text, d.failed ? 'error' : 'info', ask ? { label: 'Notify me next time', run: () => setNotify(true) } : null);
}

/** Browser notification when a batch finishes (replaces the Windows one on a server). */
export async function setNotify(on) {
  if (!on) { setSetting({ notify: false }); return; }
  if (state.ui.notifyPerm === 'unsupported') { toast('This browser can’t show notifications.', 'error'); return; }
  let perm = Notification.permission;
  if (perm === 'default') { try { perm = await Notification.requestPermission(); } catch { perm = 'denied'; } }
  state.ui.notifyPerm = perm;
  if (perm !== 'granted') {
    toast('Your browser blocks notifications for this site. Allow them in the site settings (the icon left of the address), then try again.', 'error');
    return;
  }
  await setSetting({ notify: true });
  toast('You’ll get a notification when downloads finish, while this tab is open.');
}

export async function logOut() {
  try { await api('/logout', { method: 'POST' }); } catch { /* the session may already be gone */ }
  location.replace('/login');
}

export function openSettings(tab = 'me') {
  state.ui.settingsTab = tab;
  state.ui.settingsOpen = true;
  state.ui.pop = null;
}

setInterval(() => { state.ui.now = Date.now(); }, 60000);

export async function reloadList() {
  try { applySnapshot(await api('/list')); } catch (e) { toast(e.message, 'error'); }
}

// ---------------------------------------------------------------- choices (optimistic, batched)

let queue = [];
let flushTimer = null;

function applyLocal(item, p) {
  const c = { ...item.choice, subs: { ...item.choice.subs } };
  if (p.kind) c.kind = p.kind;
  if ('q' in p) c.q = p.q;
  if ('trim' in p) {
    const t = p.trim;
    const full = t && t.start <= 0 && item.duration && t.end >= item.duration - 0.5;
    c.trim = t && !full ? { start: t.start, end: t.end, mode: t.mode || 'precise' } : null;
  }
  if (p.subs) Object.assign(c.subs, p.subs);
  for (const f of ['lyrics_on', 'lyrics_lang', 'artwork', 'compat_h264']) if (f in p) c[f] = p[f];
  item.choice = c;
}

/** changes: [{id, patch}] — applied on screen now, sent to the engine in one request. */
export function patchItems(changes) {
  for (const ch of changes) {
    const it = state.items[ch.id];
    if (!it) continue;
    applyLocal(it, ch.patch);
    pending[ch.id] = (pending[ch.id] || 0) + 1;
    queue.push(ch);
  }
  if (!flushTimer) flushTimer = setTimeout(flushPatches, 25);
}

async function flushPatches() {
  const batch = queue;
  queue = [];
  flushTimer = null;
  if (!batch.length) return;
  try {
    const res = await api('/items', { method: 'PATCH', body: { changes: batch } });
    for (const ch of batch) pending[ch.id] -= 1;
    for (const it of res.items) if (!(pending[it.id] > 0)) mergeItem(it);
  } catch (e) {
    for (const ch of batch) pending[ch.id] -= 1;
    toast(e.message, 'error');
    reloadList();
  }
}

export const patchOne = (id, patch) => patchItems([{ id, patch }]);

// ---------------------------------------------------------------- settings

export async function setSetting(patch) {
  if (!state.settings) return;
  const before = { ...state.settings };
  Object.assign(state.settings, patch);
  try {
    state.settings = await api('/settings', { method: 'PUT', body: patch });
  } catch (e) {
    state.settings = before;
    toast(e.message, 'error');
  }
}

// ---------------------------------------------------------------- links and fetching

export async function fetchLinks(text) {
  const value = text == null ? state.ui.input : text;
  if (!String(value).trim()) { toast('Paste a YouTube video, playlist, Shorts or channel link first.'); return; }
  state.ui.fetching = true;
  try {
    await api('/resolve', { method: 'POST', body: { text: value, mix: state.ui.mix, tabs: state.ui.tabs } });
  } catch (e) {
    toast(e.message, 'error');
  } finally {
    state.ui.fetching = false;
  }
}

export async function pasteFromClipboard() {
  let clip = '';
  try { clip = await navigator.clipboard.readText(); } catch { /* permission refused */ }
  if (!clip.trim()) { toast('Nothing to paste. Copy a YouTube link first, or press Ctrl+V in the box.'); return; }
  const cur = state.ui.input.replace(/\s+$/, '');
  state.ui.input = (cur ? cur + '\n' : '') + clip.trim();
  fetchLinks();
}

export function removeLink(raw) {
  const parts = state.ui.input.split(/[\s,]+/).filter(Boolean);
  const i = parts.indexOf(raw);
  if (i >= 0) parts.splice(i, 1);
  state.ui.input = parts.join('\n');
}

export async function loadMore(sid) {
  try { await api('/list/more', { method: 'POST', body: { sid } }); } catch (e) { toast(e.message, 'error'); }
}

export async function setOwnFolder(on) {
  state.list.own_folder = on;
  try { await api('/list/own-folder', { method: 'POST', body: { on } }); } catch (e) { toast(e.message, 'error'); }
}

export async function recheck(id) {
  try { await api(`/items/${encodeURIComponent(id)}/recheck`, { method: 'POST' }); } catch (e) { toast(e.message, 'error'); }
}

// ---------------------------------------------------------------- selection and focus

export function toggleSel(id, shiftKey, visibleIds) {
  const target = !state.ui.sel[id];
  const last = state.ui.lastSel;
  if (shiftKey && last && visibleIds) {
    const a = visibleIds.indexOf(last), b = visibleIds.indexOf(id);
    if (a >= 0 && b >= 0) {
      for (let i = Math.min(a, b); i <= Math.max(a, b); i++) {
        const it = state.items[visibleIds[i]];
        if (it && it.status !== 'unavailable') {
          if (target) state.ui.sel[it.id] = true; else delete state.ui.sel[it.id];
        }
      }
      state.ui.lastSel = id;
      return;
    }
  }
  if (target) state.ui.sel[id] = true; else delete state.ui.sel[id];
  state.ui.lastSel = id;
}

export function setAllSel(on) {
  state.ui.sel = {};
  if (on) for (const it of view.available.value) state.ui.sel[it.id] = true;
  state.ui.lastSel = null;
}

export const clearSel = () => setAllSel(false);
export function focusItem(id) { state.ui.focus = id; }

// ---------------------------------------------------------------- popovers (Table layout)

const POP_WIDTH = { quality: 330, subs: 360, trim: 480 };
export function openPop(type, id, event) {
  const el = event && event.currentTarget;
  const w = POP_WIDTH[type] || 330;
  let x = 24, y = 120, above = 120;
  if (el && el.getBoundingClientRect) {
    const r = el.getBoundingClientRect();
    x = Math.max(16, Math.min(r.left + window.scrollX, window.scrollX + document.documentElement.clientWidth - w - 16));
    y = r.bottom + window.scrollY + 6;
    above = r.top + window.scrollY - 6;
  }
  state.ui.pop = { type, id, x, y, w, above };
}
export const closePop = () => { state.ui.pop = null; };

// ---------------------------------------------------------------- "Set for all / ticked" bar

export function applyDefaults() {
  const d = state.ui.defaults;
  const targets = view.selected.value.length ? view.selected.value : view.available.value;
  const changes = targets.map((it) => {
    const patch = { kind: d.kind, q: d.kind === 'mp4' ? fallbackQ(it, d.q) : d.q, artwork: d.art };
    const subs = {};
    if (d.lang !== 'keep' && (it.tracks || []).some((t) => t.lang === d.lang || t.lang.split('-')[0] === d.lang)) {
      const t = it.tracks.find((t) => t.lang === d.lang) || it.tracks.find((t) => t.lang.split('-')[0] === d.lang);
      subs.langs = [t.lang];
    }
    if (d.kind === 'mp4') subs.with_video = d.put && (it.tracks || []).length ? 'embed' : 'off';
    else patch.lyrics_on = !!(d.put && it.lyrics);
    if (Object.keys(subs).length) patch.subs = subs;
    return { id: it.id, patch };
  });
  patchItems(changes);
  const n = changes.length;
  toast(`Applied to ${n} ${n === 1 ? 'video' : 'videos'}.` + (d.kind === 'mp4' ? ' Videos without that quality got the closest one below it.' : ''));
}

// ---------------------------------------------------------------- downloads (engine jobs, M5)

export async function download(ids) {
  ids = ids.filter((id) => state.items[id] && state.items[id].status !== 'unavailable');
  if (!ids.length) return;
  try {
    const res = await api('/jobs', { method: 'POST', body: { ids } });
    toast(res.message || `${ids.length === 1 ? 'Added to downloads.' : ids.length + ' videos added to downloads.'}`);
  } catch (e) {
    toast(e.message, 'error');
  }
}

export async function subsNow(ids) {
  try {
    const res = await api('/jobs/subtitles', { method: 'POST', body: { ids } });
    toast(res.message || 'Saving subtitle files…');
  } catch (e) {
    toast(e.message, 'error');
  }
}

export async function cancelJob(jobId) {
  try { await api(`/jobs/${encodeURIComponent(jobId)}/cancel`, { method: 'POST' }); } catch (e) { toast(e.message, 'error'); }
}

/** Downloads panel opens on "In progress" while anything is running or failed (failed ones have Try again there). */
export const drawerStartTab = () => (state.jobs.some((j) => ['queued', 'active', 'failed'].includes(j.status)) ? 'active' : 'hist');

export function totalSize(items) { return items.reduce((a, it) => a + (itemSize(it) || 0), 0); }

// ---------------------------------------------------------------- persistence of the links box

watch(() => state.ui.input, (v) => LS.set('input', v));
watch(() => state.ui.mix, (v) => LS.set('mix', v), { deep: true });
watch(() => state.ui.tabs, (v) => LS.set('tabs', v), { deep: true });
