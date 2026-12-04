// Shared pieces used by both layouts: header, links box, list-header bits, thumbnails, toast.
import { computed } from '../../vendor/vue.esm-browser.prod.js';
import { Icon } from './icon.js';
import { AccountMenu } from './server.js';
import { state, view, setSetting, fetchLinks, pasteFromClipboard, removeLink, loadMore, setOwnFolder, drawerStartTab } from '../store.js';
import { splitLinks, LINK_LABEL } from '../links.js';
import { shortDur } from '../format.js';

export const APP_NAME = 'MZV YT Downloader';
export const PALETTES = [
  { id: 'blue', label: 'Blue', sw: '#2563eb' },
  { id: 'violet', label: 'Violet', sw: '#5746d6' },
  { id: 'teal', label: 'Teal', sw: '#0f766e' },
];

export const AppHeader = {
  components: { Icon, AccountMenu },
  setup() {
    const busy = computed(() => state.jobs.filter((j) => j.status === 'queued' || j.status === 'active').length);
    const isLight = computed(() => view.theme.value === 'light');
    return {
      state, view, PALETTES, APP_NAME, busy, isLight,
      setLayout: (l) => { state.ui.pop = null; setSetting({ layout: l }); },
      setPalette: (p) => setSetting({ palette: p }),
      toggleTheme: () => setSetting({ theme: isLight.value ? 'dark' : 'light' }),
      openDrawer: () => { state.ui.drawerOpen = true; state.ui.pop = null; state.ui.drawerTab = drawerStartTab(); },
      openSettings: () => { state.ui.settingsOpen = true; state.ui.pop = null; },
    };
  },
  template: `
<header class="topbar">
  <div class="topbar-in">
    <div style="display:flex;align-items:center;gap:10px">
      <span class="monogram" aria-hidden="true">MZV</span>
      <span style="font-weight:700;font-size:1.143rem;white-space:nowrap">{{ APP_NAME }}</span>
    </div>
    <div role="group" aria-label="Layout" class="segbar" style="grid-template-columns:repeat(2,auto)">
      <button class="seg big" :class="{on: view.layout.value==='table'}" @click="setLayout('table')" :aria-pressed="view.layout.value==='table'"><Icon name="table" :size="15"/><span>Table</span></button>
      <button class="seg big" :class="{on: view.layout.value==='studio'}" @click="setLayout('studio')" :aria-pressed="view.layout.value==='studio'"><Icon name="studio" :size="15"/><span>Studio</span></button>
    </div>
    <span class="note" style="max-width:280px">Try both. Your list, ticks and settings stay put when you switch.</span>
    <span v-if="state.demo" class="tag warn" title="The engine was started with MZV_DEMO=1">Demo data</span>
    <div style="margin-left:auto;display:flex;align-items:center;gap:8px;flex-wrap:wrap">
      <div role="group" aria-label="Colour" style="display:flex;align-items:center;gap:8px;height:36px;padding:0 10px;border:1px solid var(--border);border-radius:9px">
        <button v-for="p in PALETTES" :key="p.id" class="sw" :class="{on: state.settings && state.settings.palette===p.id}" @click="setPalette(p.id)"
          :aria-pressed="state.settings && state.settings.palette===p.id" :aria-label="p.label + ' colours'" :title="p.label" :style="{background: p.sw}"></button>
      </div>
      <button class="btn" @click="openDrawer"><Icon name="download"/><span>Downloads</span><span v-if="busy" class="count">{{ busy }}</span></button>
      <button class="icon-btn" @click="toggleTheme" :aria-label="'Switch to ' + (isLight ? 'dark' : 'light') + ' theme'"><Icon :name="isLight ? 'moon' : 'sun'"/></button>
      <button class="icon-btn" @click="openSettings" aria-label="Settings"><Icon name="gear"/></button>
      <AccountMenu/>
    </div>
  </div>
</header>`,
};

export const LinkBar = {
  components: { Icon },
  setup() {
    const busy = computed(() => state.ui.fetching || state.list.resolving);
    const chips = computed(() => splitLinks(state.ui.input).map((l) => {
      const tab = state.ui.tabs[l.raw] || l.tab || 'videos';
      return {
        ...l, label: LINK_LABEL[l.type], short: l.raw.replace(/^https?:\/\/(www\.)?/, ''),
        cls: l.type === 'bad' ? 'bad' : (l.type === 'live' ? 'warn' : ''),
        choice: state.ui.mix[l.raw] === 'playlist' ? 'playlist' : 'video', tab,
        note: { channel: 'Newest 15 first, then 50 more at a time', live: 'Works once the stream has ended' }[l.type] || '',
      };
    }));
    const rows = computed(() => Math.min(5, Math.max(2, String(state.ui.input).split('\n').length)));
    function onPaste() { setTimeout(() => fetchLinks(), 60); }
    function setMix(raw, v) { state.ui.mix[raw] = v; }
    function setTab(raw, t) {
      state.ui.tabs[raw] = t;
      if (state.list.sources.some((s) => s.kind === 'channel')) fetchLinks();
    }
    function clearBox() { state.ui.input = ''; state.ui.mix = {}; state.ui.tabs = {}; }
    return { state, busy, chips, rows, onPaste, setMix, setTab, clearBox, removeLink, fetchLinks, pasteFromClipboard };
  },
  template: `
<section class="card" style="padding:14px 16px;display:flex;flex-direction:column;gap:10px">
  <div style="display:flex;gap:10px;align-items:flex-start;flex-wrap:wrap">
    <label for="mzv-links" class="sr">Video, playlist, Shorts or channel links</label>
    <textarea id="mzv-links" class="field mono" :rows="rows" v-model="state.ui.input" @paste="onPaste"
      @keydown.ctrl.enter.prevent="fetchLinks()" spellcheck="false"
      placeholder="Paste a video, playlist, Shorts or channel link, or many links, one per line"
      style="flex:1 1 560px;min-width:0;font-size:.893rem"></textarea>
    <div style="display:flex;gap:8px">
      <button class="btn" style="height:40px" @click="pasteFromClipboard"><Icon name="paste"/><span>Paste</span></button>
      <button class="btn" style="height:40px" @click="clearBox" :disabled="!state.ui.input.trim()" title="Empty the links box">Clear</button>
      <button class="btn btn-primary" style="height:40px" @click="fetchLinks()" :disabled="busy"><Icon name="search"/><span>{{ busy ? 'Fetching…' : 'Fetch' }}</span></button>
    </div>
  </div>
  <div v-if="chips.length" style="display:flex;flex-wrap:wrap;gap:8px">
    <div v-for="c in chips" :key="c.raw" class="chip" :class="c.cls">
      <span style="font-weight:600;white-space:nowrap">{{ c.label }}</span>
      <span class="mono ellipsis" style="color:var(--muted);font-size:.786rem;max-width:240px">{{ c.short }}</span>
      <span v-if="c.type==='mixed'" class="mini-seg">
        <button class="seg" :class="{on: c.choice==='video'}" @click="setMix(c.raw,'video')" :aria-pressed="c.choice==='video'">This video</button>
        <button class="seg" :class="{on: c.choice==='playlist'}" @click="setMix(c.raw,'playlist')" :aria-pressed="c.choice==='playlist'">Whole playlist</button>
      </span>
      <span v-if="c.type==='channel'" class="mini-seg">
        <button class="seg" :class="{on: c.tab==='videos'}" @click="setTab(c.raw,'videos')" :aria-pressed="c.tab==='videos'">Videos</button>
        <button class="seg" :class="{on: c.tab==='shorts'}" @click="setTab(c.raw,'shorts')" :aria-pressed="c.tab==='shorts'">Shorts</button>
        <button class="seg" :class="{on: c.tab==='live'}" @click="setTab(c.raw,'live')" :aria-pressed="c.tab==='live'">Live</button>
      </span>
      <span v-if="c.note" style="font-size:.821rem;color:var(--muted)">{{ c.note }}</span>
      <button class="chip-x" @click="removeLink(c.raw)" :aria-label="'Remove ' + c.short"><Icon name="x" :size="12" sw="2.6"/></button>
    </div>
  </div>
</section>`,
};

/** "Own folder" switch above the list (same spot idea in both layouts). */
export const OwnFolder = {
  props: { block: Boolean },
  setup() {
    const viaChrome = computed(() => state.settings && state.settings.save === 'chrome');
    const names = computed(() => state.list.sources.filter((s) => s.kind !== 'video').map((s) => s.folder).filter(Boolean));
    const text = computed(() => {
      if (viaChrome.value) return 'Own folder (not with A · Through Chrome)';
      if (!state.list.own_folder) return 'Own folder';
      return names.value.length === 1 ? `Own folder: “${names.value[0]}”` : 'Own folder for each playlist and channel';
    });
    const tip = computed(() => {
      const where = state.settings && state.settings.save === 'folder' ? state.settings.folder : 'the folder you pick';
      return names.value.length === 1 ? `Save these files in a “${names.value[0]}” folder inside ${where}` : `Save each playlist’s or channel’s files in a folder named after it, inside ${where}`;
    });
    return { state, view, viaChrome, text, tip, toggle: () => setOwnFolder(!state.list.own_folder) };
  },
  template: `
<span v-if="view.isPlaylistList.value && !view.server.value" :title="tip" :style="block ? 'display:flex;align-items:center;gap:8px;padding:8px 14px;border-bottom:1px solid var(--border)' : 'display:inline-flex;align-items:center;gap:8px;margin-right:10px'">
  <button class="switch sm" :class="{on: state.list.own_folder && !viaChrome}" role="switch" :aria-checked="state.list.own_folder && !viaChrome"
    aria-label="Save this playlist in its own folder" :disabled="viaChrome" @click="toggle"><span class="knob"></span></button>
  <span class="note" :style="{color: viaChrome ? 'var(--muted)' : 'var(--text)'}">{{ text }}</span>
</span>`,
};

export const SortSelect = {
  props: { id: String, width: String },
  setup() { return { state }; },
  template: `
<select :id="id" class="field" v-model="state.ui.order" :style="{height:'32px', width: width || 'auto'}" aria-label="Sort videos">
  <option value="playlist">Playlist order</option>
  <option value="date">Newest first</option>
  <option value="title">Title (A–Z)</option>
  <option value="duration">Shortest first</option>
</select>`,
};

export const LoadMore = {
  props: { compact: Boolean },
  setup() {
    const src = view.moreSource;
    const text = computed(() => {
      const s = src.value;
      if (!s) return '';
      const noun = { videos: 'videos', shorts: 'Shorts', live: 'past live streams' }[s.tab] || 'videos';
      return `Showing the newest ${s.shown}${s.total ? ' of ' + s.total.toLocaleString('en-US') : ''} ${noun} from ${s.folder}`;
    });
    return { src, text, more: () => loadMore(src.value && src.value.sid) };
  },
  template: `
<div v-if="src" :style="{display:'flex',alignItems:'center',justifyContent:'center',gap: compact ? '10px' : '12px',padding: compact ? '10px 14px' : '12px 16px',borderTop:'1px solid var(--border)',flexWrap:'wrap'}">
  <span class="note">{{ text }}</span>
  <button class="btn sm" @click="more" :disabled="src.loading">{{ src.loading ? 'Loading…' : 'Load 50 more' }}</button>
</div>`,
};

const SWATCHES = [['#34426a', '#e0a46c'], ['#1f3b3a', '#7fc8a9'], ['#2b2d42', '#ef8354'], ['#3d1f4f', '#ff6fa3'], ['#12355b', '#ffd166'],
  ['#0b3c49', '#9ad1d4'], ['#4a2c1d', '#f2b134'], ['#5c3d2e', '#e8c39e'], ['#2f3e46', '#cad2c5'], ['#22223b', '#9a8c98']];
export function swatchFor(id) {
  let h = 0;
  for (const ch of String(id)) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  const [a, b] = SWATCHES[h % SWATCHES.length];
  return `linear-gradient(135deg, ${a} 0 58%, ${b} 58% 100%)`;
}

export const Thumb = {
  props: { item: Object, w: { type: Number, default: 96 }, h: { type: Number, default: 54 }, pct: { type: Number, default: -1 } },
  setup() { return { shortDur, swatchFor }; },
  data() { return { broken: false }; },
  watch: { 'item.thumbnail'() { this.broken = false; } },
  template: `
<span class="thumb" :style="{width: w + 'px', height: h + 'px', display: 'block', background: swatchFor(item.id)}">
  <img v-if="item.thumbnail && !broken" :src="item.thumbnail" alt="" loading="lazy" referrerpolicy="no-referrer" @error="broken = true">
  <span v-if="item.duration" class="dur mono">{{ shortDur(item.duration) }}</span>
  <span v-if="pct >= 0" :style="{position:'absolute',left:0,bottom:0,height:'3px',width: pct + '%',background:'var(--accent)'}"></span>
</span>`,
};

export const Toast = {
  setup() {
    const act = () => { const a = state.ui.toast && state.ui.toast.action; state.ui.toast = null; if (a) a.run(); };
    return { state, act };
  },
  template: `<div v-if="state.ui.toast" class="toast" :class="{error: state.ui.toast.level==='error'}" role="status">{{ state.ui.toast.text }}<button v-if="state.ui.toast.action" class="toast-act" @click="act">{{ state.ui.toast.action.label }}</button></div>`,
};

export const Banner = {
  setup() { return { state }; },
  template: `<div v-if="state.everConnected && !state.connected" class="banner" role="alert">Lost contact with the engine. Trying again… If this stays, start the app from its desktop shortcut.</div>`,
};
