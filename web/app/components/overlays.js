// Popover (Table layout), Downloads drawer, Settings dialog.
import { computed, nextTick, ref, watch } from '../../vendor/vue.esm-browser.prod.js';
import { Icon } from './icon.js';
import { QualityPanel, SubsPanel, TrimPanel } from './panels.js';
import { PALETTES, Thumb } from './shell.js';
import { state, view, closePop, setSetting, toast, cancelJob, saveJob, saveAllWaiting } from '../store.js';
import { api } from '../api.js';
import { fileBase, fmtSize } from '../format.js';

// ---------------------------------------------------------------- popover

export const Popover = {
  components: { Icon, QualityPanel, SubsPanel, TrimPanel },
  setup() {
    const pop = computed(() => state.ui.pop);
    const item = computed(() => (pop.value && pop.value.id !== 'bulk' ? state.items[pop.value.id] : null));
    const bulkItems = computed(() => (view.selected.value.length ? view.selected.value : view.available.value));
    const open = computed(() => pop.value && (pop.value.id === 'bulk' || item.value));
    const title = computed(() => {
      const p = pop.value;
      if (!p) return '';
      if (p.type === 'quality') return p.id === 'bulk' ? `Quality for ${view.selected.value.length ? 'the ticked videos' : 'all videos'}` : 'Quality';
      return p.type === 'subs' ? 'Subtitles' : 'Trim';
    });
    const sub = computed(() => (item.value ? item.value.title : (pop.value && pop.value.id === 'bulk' ? 'Press Apply on the bar to use it' : '')));
    // Keep the panel on screen: open below its button, flip above if there's no room, else shift up.
    const card = ref(null);
    const top = ref(0);
    async function place() {
      if (!pop.value) return;
      top.value = pop.value.y;
      await nextTick();
      const el = card.value;
      if (!el) return;
      const h = el.offsetHeight;
      const viewTop = window.scrollY + 8;
      const viewBottom = window.scrollY + window.innerHeight - 8;
      if (pop.value.y + h <= viewBottom) return;
      if (pop.value.above - h >= viewTop) top.value = pop.value.above - h;
      else top.value = Math.max(viewTop, viewBottom - h);
    }
    watch(() => state.ui.pop && [state.ui.pop.type, state.ui.pop.id, state.ui.pop.y], place, { immediate: true });
    return { pop, item, bulkItems, open, title, sub, closePop, card, top };
  },
  template: `
<template v-if="open">
  <button class="overlay" style="z-index:40" aria-label="Close panel" @click="closePop"></button>
  <div ref="card" class="card pop" role="dialog" :aria-label="title" :style="{left: pop.x + 'px', top: top + 'px', width: pop.w + 'px'}">
    <div style="display:flex;align-items:flex-start;justify-content:space-between;gap:10px">
      <div style="min-width:0"><div style="font-weight:700;font-size:1rem">{{ title }}</div><div class="note ellipsis" style="max-width:360px">{{ sub }}</div></div>
      <button class="icon-btn sm" @click="closePop" aria-label="Close"><Icon name="x" :size="14" sw="2.4"/></button>
    </div>
    <QualityPanel v-if="pop.type==='quality'" :items="item ? [item] : bulkItems" :mode="item ? 'row' : 'defaults'"/>
    <SubsPanel v-else-if="pop.type==='subs' && item" :items="[item]" variant="pop"/>
    <TrimPanel v-else-if="pop.type==='trim' && item" :item="item" variant="pop"/>
  </div>
</template>`,
};

// ---------------------------------------------------------------- downloads drawer

export const DownloadsDrawer = {
  components: { Icon, Thumb },
  setup() {
    const busy = computed(() => state.jobs.filter((j) => j.status === 'queued' || j.status === 'active'));
    const failed = computed(() => state.jobs.filter((j) => j.status === 'failed'));
    const isHist = computed(() => state.ui.drawerTab === 'hist');
    // Server (C4, option A): finished files that still wait on the server, with Save / Save again.
    const server = view.server;
    const ready = computed(() => (server.value ? state.jobs.filter((j) => j.via_browser && j.status === 'done' && !j.expired
      && (!j.expires || j.expires * 1000 > state.ui.now)) : []));
    const waiting = computed(() => ready.value.filter((j) => j.waiting));
    const keepHours = computed(() => (state.deploy && state.deploy.keep_hours) || 24);
    const readyText = (j) => {
      if (!j.waiting) return 'Saved by this browser';
      const h = j.expires ? Math.max(1, Math.ceil((j.expires * 1000 - state.ui.now) / 3.6e6)) : keepHours.value;
      return `Waiting for you · deleted in ${h} h`;
    };
    const hist = computed(() => {
      const q = state.ui.histQuery.trim().toLowerCase();
      return state.history.filter((h) => !q || (h.title || '').toLowerCase().includes(q));
    });
    const line = (j) => {
      if (j.status === 'queued') return j.stage || 'Waiting for a free slot';
      if (j.status === 'failed' && view.server.value && /not a bot/i.test(j.error || '')) return 'Blocked by YouTube. See the message above the list.';
      if (j.status === 'failed') return j.error || 'Failed';
      if (j.status === 'active' && j.stage && j.stage !== 'Downloading') return j.stage + '…';
      const parts = [`${Math.round(j.progress || 0)}%`];
      if (j.speed) parts.push(`${(j.speed / 1e6).toFixed(1)} MB/s`);
      if (j.eta) parts.push(`${Math.ceil(j.eta)} s left`);
      return parts.join(' · ');
    };
    async function call(path, opts) { try { await api(path, opts); } catch (e) { toast(e.message, 'error'); } }
    return {
      state, busy, failed, isHist, hist, line, fmtSize, server, ready, waiting, keepHours, readyText, saveJob, saveAllWaiting,
      close: () => { state.ui.drawerOpen = false; },
      cancel: (j) => cancelJob(j.id),
      dismiss: (j) => call(`/jobs/${encodeURIComponent(j.id)}`, { method: 'DELETE' }),
      retry: (j) => call(`/jobs/${encodeURIComponent(j.id)}/retry`, { method: 'POST' }),
      openFolder: (h) => call('/open-folder', { method: 'POST', body: { path: h.path } }),
      again: (h) => call(`/history/${encodeURIComponent(h.id)}/again`, { method: 'POST' }),
      remove: (h) => call(`/history/${encodeURIComponent(h.id)}`, { method: 'DELETE' }),
      clearAll: () => { if (confirm('Clear the whole download history? Your files stay where they are.')) call('/history', { method: 'DELETE' }); },
    };
  },
  template: `
<div v-if="state.ui.drawerOpen" style="position:fixed;inset:0;z-index:55">
  <button class="overlay" style="position:absolute;background:rgba(8,8,14,.45)" aria-label="Close downloads" @click="close"></button>
  <aside role="dialog" aria-label="Downloads" style="position:absolute;top:0;right:0;bottom:0;width:100%;max-width:440px;background:var(--surface);border-left:1px solid var(--border);box-shadow:var(--shadow-lg);display:flex;flex-direction:column">
    <div style="padding:16px;display:flex;flex-direction:column;gap:12px;border-bottom:1px solid var(--border)">
      <div class="srow"><span style="font-weight:700;font-size:1.143rem">Downloads</span>
        <button class="icon-btn sm" @click="close" aria-label="Close downloads"><Icon name="x" :size="14" sw="2.4"/></button></div>
      <div class="segbar" style="grid-template-columns:repeat(2,minmax(0,1fr))">
        <button class="seg" :class="{on: !isHist}" @click="state.ui.drawerTab='active'">In progress ({{ busy.length + failed.length + ready.length }})</button>
        <button class="seg" :class="{on: isHist}" @click="state.ui.drawerTab='hist'">History ({{ state.history.length }})</button>
      </div>
      <input v-if="isHist" class="field" v-model="state.ui.histQuery" placeholder="Search past downloads" aria-label="Search past downloads">
    </div>
    <div style="flex:1;overflow-y:auto;padding:12px 16px;display:flex;flex-direction:column;gap:8px">
      <template v-if="!isHist">
        <div v-if="waiting.length" class="box" style="display:flex;align-items:center;gap:10px;background:var(--accent-soft)">
          <span style="flex:1;font-size:.929rem;color:var(--accent-text);font-weight:600">{{ waiting.length }} {{ waiting.length === 1 ? 'file' : 'files' }} finished while this tab was closed.</span>
          <button class="btn sm btn-primary" @click="saveAllWaiting">Save {{ waiting.length === 1 ? 'it' : 'them' }}</button></div>
        <div v-if="!busy.length && !failed.length && !ready.length" class="note" style="padding:24px;text-align:center">Nothing is downloading right now.</div>
        <div v-for="j in busy.concat(failed)" :key="j.id" style="display:grid;grid-template-columns:64px minmax(0,1fr) auto;gap:10px;align-items:center;padding:8px;border:1px solid var(--border);border-radius:10px">
          <Thumb :item="{id: j.item_id, thumbnail: j.thumbnail}" :w="64" :h="36"/>
          <div style="min-width:0;display:flex;flex-direction:column;gap:3px">
            <div class="ellipsis" style="font-size:.929rem;font-weight:600">{{ j.title }}</div>
            <div class="note" style="font-size:.821rem">{{ j.desc }}</div>
            <div v-if="j.status==='active'" class="progress" style="height:5px"><div :style="{width: (j.progress || 0) + '%'}"></div></div>
            <div class="note mono" :style="{fontSize:'.786rem', color: j.status==='failed' ? 'var(--danger)' : ''}">{{ line(j) }}</div>
          </div>
          <button v-if="j.status!=='failed'" class="btn sm" @click="cancel(j)">Cancel</button>
          <span v-else style="display:flex;gap:4px">
            <button class="btn sm" @click="retry(j)" :aria-label="'Try ' + j.title + ' again'">Try again</button>
            <button class="btn sm" @click="dismiss(j)">Dismiss</button></span>
        </div>
        <div v-for="j in ready" :key="j.id" style="display:grid;grid-template-columns:64px minmax(0,1fr) auto;gap:10px;align-items:center;padding:8px;border:1px solid var(--border);border-radius:10px">
          <Thumb :item="{id: j.item_id, thumbnail: j.thumbnail}" :w="64" :h="36"/>
          <div style="min-width:0;display:flex;flex-direction:column;gap:3px">
            <div class="ellipsis" style="font-size:.929rem;font-weight:600">{{ j.title }}</div>
            <div class="note" style="font-size:.821rem">{{ j.desc }}</div>
            <span class="tag" :class="j.waiting ? 'warn' : 'ok'" style="align-self:flex-start">{{ readyText(j) }}</span>
          </div>
          <span style="display:flex;gap:4px">
            <button class="btn sm" @click="saveJob(j)">{{ j.waiting ? 'Save' : 'Save again' }}</button>
            <button class="icon-btn sm" @click="dismiss(j)" :aria-label="'Remove ' + j.title + ' from this list'" title="Remove from this list"><Icon name="x" :size="12" sw="2.4"/></button></span>
        </div>
      </template>
      <template v-else>
        <div v-if="!hist.length" class="note" style="padding:24px;text-align:center">{{ state.history.length ? 'No downloads match.' : 'Nothing downloaded yet.' }}</div>
        <div v-for="h in hist" :key="h.id" style="display:grid;grid-template-columns:64px minmax(0,1fr) auto;gap:10px;align-items:center;padding:8px;border:1px solid var(--border);border-radius:10px">
          <Thumb :item="{id: h.video_id, thumbnail: h.thumbnail}" :w="64" :h="36"/>
          <div style="min-width:0;display:flex;flex-direction:column;gap:3px">
            <div class="ellipsis" style="font-size:.929rem;font-weight:600" :title="h.path">{{ h.title }}</div>
            <div class="note" style="font-size:.821rem">{{ h.desc }}</div>
            <div class="note mono" style="font-size:.786rem">{{ h.when }}</div>
          </div>
          <div style="display:flex;gap:4px">
            <button v-if="!server" class="icon-btn sm" @click="openFolder(h)" :aria-label="'Show ' + h.title + ' in its folder'" title="Show in folder"><Icon name="folder" :size="14"/></button>
            <button class="btn sm" @click="again(h)">Again</button>
            <button class="icon-btn sm" @click="remove(h)" :aria-label="'Remove ' + h.title + ' from history'"><Icon name="trash" :size="14"/></button>
          </div>
        </div>
      </template>
    </div>
    <div class="srow" style="padding:12px 16px;border-top:1px solid var(--border)">
      <span class="note">{{ server ? 'Finished files stay on the server for ' + keepHours + ' hours, then they’re deleted.' : 'History is kept on this PC until you clear it.' }}</span>
      <button class="btn sm" @click="clearAll" :disabled="!state.history.length">Clear history</button>
    </div>
  </aside>
</div>`,
};

// ---------------------------------------------------------------- settings

const BUNDLED = ['Inter', 'Segoe UI', 'Roboto', 'Open Sans', 'Nunito', 'Source Sans 3'];

export const SettingsDialog = {
  components: { Icon },
  setup() {
    const s = computed(() => state.settings || {});
    const engine = ref(null);
    const fonts = ref([]);
    const fontMode = ref('bundled');
    watch(() => state.ui.settingsOpen, async (open) => {
      if (!open) return;
      fontMode.value = BUNDLED.includes(s.value.font) ? 'bundled' : 'other';
      try { engine.value = await api('/engine'); } catch { engine.value = null; }
      loadBrowsers();
      if (fontMode.value === 'other') loadFonts();
    });
    async function loadFonts() {
      if (fonts.value.length) return;
      try { fonts.value = (await api('/fonts')).fonts; } catch (e) { toast(e.message, 'error'); }
    }
    const fontSel = computed(() => (fontMode.value === 'other' ? '__other' : s.value.font));
    function onFont(e) {
      const v = e.target.value;
      if (v === '__other') { fontMode.value = 'other'; loadFonts(); return; }
      fontMode.value = 'bundled';
      setSetting({ font: v });
    }
    // "Open the app in": "" = Chrome if installed (else Windows default), "default", or a browser .exe path
    const browsers = ref(null);
    async function loadBrowsers() {
      try { browsers.value = await api('/browsers'); } catch { browsers.value = { browsers: [], chrome: null }; }
    }
    const samePath = (a, b) => !!a && !!b && a.toLowerCase() === b.toLowerCase();
    const browserList = computed(() => (browsers.value ? browsers.value.browsers : []));
    const browserSel = computed(() => {
      const v = s.value.browser || '';
      if (v === 'default') return 'default';
      if (!v) return (browsers.value && browsers.value.chrome) || 'default';
      return (browserList.value.find((b) => samePath(b.path, v)) || { path: v }).path;
    });
    const browserOther = computed(() => {
      const v = s.value.browser || '';
      return v && v !== 'default' && browsers.value && !browserList.value.some((b) => samePath(b.path, v)) ? v : '';
    });
    const exeName = (p) => p.split(/[\\/]/).pop();
    async function onBrowser(e) {
      const v = e.target.value;
      if (v !== '__other') { setSetting({ browser: v }); return; }
      e.target.value = browserSel.value;
      try {
        const res = await api('/pick-file', { method: 'POST', body: { what: 'browser', initial: browserOther.value || null } });
        if (res.path) setSetting({ browser: res.path });
      } catch (err) { toast(err.message, 'error'); }
    }
    async function pick(kind) {
      try {
        const res = await api(kind === 'folder' ? '/pick-folder' : '/pick-file', { method: 'POST', body: { initial: kind === 'folder' ? s.value.folder : s.value.cookies_file } });
        if (!res.path) return;
        setSetting(kind === 'folder' ? { folder: res.path } : { cookies_file: res.path });
      } catch (e) { toast(e.message, 'error'); }
    }
    async function updateNow(pre = false) {
      toast(pre ? 'Getting the newest nightly yt-dlp…' : 'Checking for a newer yt-dlp…');
      try {
        const r = await api('/engine/update', { method: 'POST', body: { pre } });
        toast(r.message);
        if (r.can_try_nightly && confirm(`${r.message}\n\nIf a YouTube fix hasn’t reached the stable version yet, the nightly build may already have it. Install the nightly build?`)) {
          updateNow(true);
        }
      } catch (e) { toast(e.message, 'error'); }
    }
    const listName = computed(() => (state.list.sources.find((x) => x.folder) || {}).folder || 'Study Mix');
    const where = computed(() => (s.value.save === 'folder' ? s.value.folder : '(the folder you pick)'));
    const example = { title: 'Paper Planes — Acoustic Session (Live)', channel: 'Room 7 Sessions - Topic' };
    const existsNote = computed(() => ({
      number: fileBase(example) + ' (2).mp3',
      replace: 'The old file is replaced by the new one.',
      skip: 'The new download is skipped and marked “Already saved”.',
    })[s.value.if_exists]);
    const lyrAsNote = computed(() => ({
      lrc: `${fileBase(example)}.lrc, next to the MP3. Music players load it by matching the name.`,
      mp3: 'The words are stored in the MP3’s lyrics tag, so phone players show them. No extra file.',
      both: 'A .lrc file next to the MP3, and the words inside the MP3 too.',
    })[s.value.lyrics_as]);
    return {
      state, s, PALETTES, BUNDLED, engine, fonts, fontMode, fontSel, onFont, pick, updateNow, setSetting,
      browsers, browserList, browserSel, browserOther, exeName, onBrowser, samePath,
      listName, where, example, existsNote, lyrAsNote, fileBase, view,
      close: () => { state.ui.settingsOpen = false; },
    };
  },
  template: `
<div v-if="state.ui.settingsOpen && state.settings" style="position:fixed;inset:0;z-index:60;display:flex;align-items:flex-start;justify-content:center;padding:40px 16px;overflow-y:auto">
  <button class="overlay" style="background:rgba(8,8,14,.5)" aria-label="Close settings" @click="close"></button>
  <div class="card" role="dialog" aria-modal="true" aria-label="Settings" style="position:relative;width:100%;max-width:620px;padding:20px;display:flex;flex-direction:column;gap:18px;box-shadow:var(--shadow-lg)">
    <div class="srow"><span style="font-weight:700;font-size:1.214rem">Settings</span>
      <button class="icon-btn sm" @click="close" aria-label="Close settings"><Icon name="x" :size="14" sw="2.4"/></button></div>

    <div style="display:flex;flex-direction:column;gap:10px">
      <span class="h">Look</span>
      <div class="srow"><span class="note" style="color:var(--text)">Layout</span>
        <div class="segbar" style="grid-template-columns:repeat(2,minmax(0,1fr));width:260px">
          <button class="seg" :class="{on: s.layout==='table'}" @click="setSetting({layout:'table'})">Table</button>
          <button class="seg" :class="{on: s.layout==='studio'}" @click="setSetting({layout:'studio'})">Studio</button></div></div>
      <div class="srow"><span class="note" style="color:var(--text)">Colour</span>
        <div class="segbar" style="grid-template-columns:repeat(3,minmax(0,1fr));width:260px">
          <button v-for="p in PALETTES" :key="p.id" class="seg" :class="{on: s.palette===p.id}" @click="setSetting({palette:p.id})"><span :style="{width:'10px',height:'10px',borderRadius:'50%',background:p.sw}"></span>{{ p.label }}</button></div></div>
      <div class="srow"><span class="note" style="color:var(--text)">Theme</span>
        <div class="segbar" style="grid-template-columns:repeat(3,minmax(0,1fr));width:260px">
          <button class="seg" :class="{on: s.theme==='light'}" @click="setSetting({theme:'light'})">Light</button>
          <button class="seg" :class="{on: s.theme==='dark'}" @click="setSetting({theme:'dark'})">Dark</button>
          <button class="seg" :class="{on: s.theme==='system'}" @click="setSetting({theme:'system'})">Windows</button></div></div>
      <div class="srow"><label for="mzv-font" class="note" style="color:var(--text)">Font</label>
        <select id="mzv-font" class="field" :value="fontSel" @change="onFont" style="height:34px;width:260px">
          <option v-for="f in BUNDLED" :key="f" :value="f">{{ f }}{{ f==='Inter' ? ' (default)' : (f==='Segoe UI' ? ' (Windows)' : '') }}</option>
          <option value="__other">Other installed font…</option>
        </select></div>
      <div v-if="fontMode==='other'" class="srow"><span class="note">Fonts installed on Windows</span>
        <select class="field" :value="s.font" @change="setSetting({font: $event.target.value})" style="height:34px;width:260px">
          <option v-if="!fonts.length" :value="s.font">{{ s.font }} (loading list…)</option>
          <option v-for="f in fonts" :key="f" :value="f">{{ f }}</option>
        </select></div>
      <div class="srow"><span class="note" style="color:var(--text)">Text size</span>
        <div class="segbar" style="grid-template-columns:repeat(3,minmax(0,1fr));width:260px">
          <button class="seg" :class="{on: s.text_size==='small'}" @click="setSetting({text_size:'small'})">Small</button>
          <button class="seg" :class="{on: s.text_size==='normal'}" @click="setSetting({text_size:'normal'})">Normal</button>
          <button class="seg" :class="{on: s.text_size==='large'}" @click="setSetting({text_size:'large'})">Large</button></div></div>
      <div class="note">Font and size apply to both layouts and all three colours.</div>
    </div>

    <div style="display:flex;flex-direction:column;gap:8px;padding-top:16px;border-top:1px solid var(--border)">
      <span class="h">Where finished files go</span>
      <button class="choice" :class="{on: s.save==='chrome'}" @click="setSetting({save:'chrome'})" :aria-pressed="s.save==='chrome'"><span class="radio"></span>
        <span style="display:flex;flex-direction:column;gap:2px"><span style="font-weight:600">A · Through Chrome</span><span class="note">Files show in Chrome’s download bubble and land in Chrome’s download folder. This tab must be open: files that finish while it’s closed wait until you open it again. Can’t make playlist folders.</span></span></button>
      <button class="choice" :class="{on: s.save==='folder'}" @click="setSetting({save:'folder'})" :aria-pressed="s.save==='folder'"><span class="radio"></span>
        <span style="display:flex;flex-direction:column;gap:2px"><span style="font-weight:600">B · My folder (default)</span><span class="note">Everything goes straight into one folder you pick once. No pop-ups, and it works with this tab closed.</span></span></button>
      <div v-if="s.save==='folder'" style="display:flex;gap:8px;align-items:center;padding-left:38px">
        <div class="field mono ellipsis" style="flex:1;min-width:0;display:flex;align-items:center;font-size:.857rem">{{ s.folder }}</div>
        <button class="btn" @click="pick('folder')">Change…</button></div>
      <button class="choice" :class="{on: s.save==='ask'}" @click="setSetting({save:'ask'})" :aria-pressed="s.save==='ask'"><span class="radio"></span>
        <span style="display:flex;flex-direction:column;gap:2px"><span style="font-weight:600">C · Ask each time</span><span class="note">Clicking Download opens one Windows “Select folder” window, and everything from that click goes there (one window for a whole playlist).</span></span></button>
      <div class="srow" style="margin-top:4px">
        <span style="display:flex;flex-direction:column"><span style="font-weight:600;font-size:.929rem">New playlists get their own folder</span>
          <span class="note">Off by default. Switch it for one playlist with “Own folder” above the list.</span>
          <span class="note mono" style="font-size:.821rem">{{ s.save==='chrome' ? 'Not with A: Chrome can only save single files, not make folders.' : 'On: ' + where + '\\\\' + listName + '\\\\Song.mp3 · Off: ' + where + '\\\\Song.mp3' }}</span></span>
        <button class="switch" :class="{on: s.new_playlist_folder && s.save!=='chrome'}" role="switch" :aria-checked="s.new_playlist_folder" aria-label="New playlists get their own folder" :disabled="s.save==='chrome'" @click="setSetting({new_playlist_folder: !s.new_playlist_folder})"><span class="knob"></span></button>
      </div>
    </div>

    <div style="display:flex;flex-direction:column;gap:8px;padding-top:16px;border-top:1px solid var(--border)">
      <span class="h">File names</span>
      <div class="field mono ellipsis" style="display:flex;align-items:center;font-size:.857rem">{{ fileBase(example) }}.mp3</div>
      <div class="note">Trimmed clips keep the same name (no times added); if the name is taken, the rule below applies.</div>
      <div class="note">“ - Topic” is dropped from music channel names. Characters Windows doesn’t allow, like : ? /, are swapped for safe look-alikes.</div>
      <div class="srow" style="margin-top:4px"><span class="note" style="color:var(--text)">If a file with that name already exists</span>
        <div class="segbar" style="grid-template-columns:repeat(3,minmax(0,1fr));width:260px">
          <button class="seg" :class="{on: s.if_exists==='number'}" @click="setSetting({if_exists:'number'})">Add (2)</button>
          <button class="seg" :class="{on: s.if_exists==='replace'}" @click="setSetting({if_exists:'replace'})">Replace</button>
          <button class="seg" :class="{on: s.if_exists==='skip'}" @click="setSetting({if_exists:'skip'})">Skip</button></div></div>
      <div class="note mono" style="font-size:.821rem">{{ existsNote }}</div>
    </div>

    <div style="display:flex;flex-direction:column;gap:12px;padding-top:16px;border-top:1px solid var(--border)">
      <div class="srow">
        <span style="display:flex;flex-direction:column"><span style="font-weight:600;font-size:.929rem">Save lyrics as</span><span class="note">For MP3s whose Lyrics switch is on. Lyrics come from the video’s own YouTube subtitles, uploaded or auto-generated.</span></span>
        <div class="segbar" style="grid-template-columns:repeat(3,minmax(0,1fr));width:290px;flex:0 0 auto">
          <button class="seg" :class="{on: s.lyrics_as==='lrc'}" @click="setSetting({lyrics_as:'lrc'})">.lrc file</button>
          <button class="seg" :class="{on: s.lyrics_as==='mp3'}" @click="setSetting({lyrics_as:'mp3'})">Inside MP3</button>
          <button class="seg" :class="{on: s.lyrics_as==='both'}" @click="setSetting({lyrics_as:'both'})">Both</button></div>
      </div>
      <div class="note" style="margin-top:-6px">{{ lyrAsNote }}</div>
      <div class="srow"><span class="note" style="color:var(--text);font-weight:600;font-size:.929rem">Downloads at once</span>
        <div class="segbar" style="grid-template-columns:repeat(4,minmax(0,1fr));width:200px">
          <button v-for="n in [1,2,3,4]" :key="n" class="seg" :class="{on: s.parallel===n}" @click="setSetting({parallel:n})">{{ n }}</button></div></div>
      <div class="srow">
        <span style="display:flex;flex-direction:column"><span style="font-weight:600;font-size:.929rem">Windows notification when a batch finishes</span><span class="note">Downloads keep going if you close the tab.</span></span>
        <button class="switch" :class="{on: s.notify}" role="switch" :aria-checked="s.notify" aria-label="Windows notification when a batch finishes" @click="setSetting({notify: !s.notify})"><span class="knob"></span></button></div>
      <div class="srow">
        <span style="display:flex;flex-direction:column"><span style="font-weight:600;font-size:.929rem">Update the engine automatically</span><span class="note">Gets the newest yt-dlp each time the app starts.</span></span>
        <span style="display:flex;align-items:center;gap:10px"><button class="btn sm" @click="updateNow">Update now</button>
          <button class="switch" :class="{on: s.auto_update}" role="switch" :aria-checked="s.auto_update" aria-label="Update the engine automatically" @click="setSetting({auto_update: !s.auto_update})"><span class="knob"></span></button></span></div>
      <div class="srow">
        <span style="display:flex;flex-direction:column;min-width:0"><span style="font-weight:600;font-size:.929rem">YouTube cookies (optional)</span>
          <span class="note">Only needed for age-restricted videos or if YouTube asks you to sign in.</span>
          <span v-if="s.cookies_file" class="note mono ellipsis" style="font-size:.786rem">{{ s.cookies_file }}</span></span>
        <span style="display:flex;gap:6px"><button class="btn sm" @click="pick('file')">Choose cookies.txt…</button>
          <button v-if="s.cookies_file" class="btn sm" @click="setSetting({cookies_file: null})">Remove</button></span></div>
      <div class="srow">
        <span style="display:flex;flex-direction:column;min-width:0"><span style="font-weight:600;font-size:.929rem">Open the app in</span>
          <span class="note">Takes effect the next time you use the desktop shortcut.</span>
          <span v-if="browserOther" class="note mono ellipsis" style="font-size:.786rem">{{ browserOther }}</span></span>
        <select id="mzv-browser" class="field" aria-label="Open the app in" @change="onBrowser" style="height:34px;width:260px;flex:0 0 auto">
          <option v-if="!browsers" :value="browserSel" selected>Loading…</option>
          <template v-else>
            <option v-for="b in browserList" :key="b.path" :value="b.path" :selected="samePath(b.path, browserSel)">{{ b.name }}</option>
            <option value="default" :selected="browserSel==='default'">Windows default browser</option>
            <option v-if="browserOther" :value="browserOther" selected>{{ exeName(browserOther) }}</option>
          </template>
          <option value="__other">Other… (choose a .exe)</option>
        </select></div>
      <div class="srow"><span class="note" style="color:var(--text);font-weight:600;font-size:.929rem">When the app opens</span>
        <div class="segbar" style="grid-template-columns:repeat(2,minmax(0,1fr));width:240px">
          <button class="seg" :class="{on: s.on_open==='last'}" @click="setSetting({on_open:'last'})">Last list</button>
          <button class="seg" :class="{on: s.on_open==='blank'}" @click="setSetting({on_open:'blank'})">Blank</button></div></div>
      <div class="note" style="margin-top:-6px">{{ s.on_open==='last' ? 'Reopening the app brings back the list you had, with all your picks.' : 'The app starts with an empty list each time. Downloads and history are kept either way.' }}</div>
      <div class="srow">
        <span style="display:flex;flex-direction:column"><span style="font-weight:600;font-size:.929rem">App data</span><span class="note">Settings, history, logs and unfinished downloads, kept inside the app’s own folder.</span></span>
        <span class="note mono" style="font-size:.786rem;text-align:right">{{ engine ? engine.data_dir : '' }}</span></div>
      <div v-if="engine" class="note mono" style="font-size:.786rem">yt-dlp {{ engine.yt_dlp }} · FFmpeg {{ engine.ffmpeg || 'not found' }} · Node {{ engine.node || 'not found' }}</div>
    </div>

    <div style="display:flex;justify-content:flex-end"><button class="btn btn-primary" @click="close">Done</button></div>
  </div>
</div>`,
};
