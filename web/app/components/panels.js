// The three shared panels (PLAN §3): quality list, subtitles/lyrics, trim editor (+ preview player).
// Table shows them in popovers; Studio shows them inline. Same logic either way.
import { computed, reactive, ref, watch, onBeforeUnmount, onMounted } from '../../vendor/vue.esm-browser.prod.js';
import { Icon } from './icon.js';
import { state, patchOne, patchItems, closePop, subsNow } from '../store.js';
import { api } from '../api.js';
import { swatchFor } from './shell.js';
import { qualityOptions, fallbackQ, keyHeight, detailsKnown, choiceLabel } from '../quality.js';
import { fmtSize, hms, parseHms, plural } from '../format.js';

const checking = (it) => it.status === 'listed' || it.status === 'checking';

// ---------------------------------------------------------------- quality

export const QualityPanel = {
  components: { Icon },
  props: {
    items: { type: Array, required: true },
    mode: { type: String, default: 'row' },       // row | batch | defaults
    columns: { type: Boolean, default: false },   // Studio: MP4 and MP3 side by side
  },
  setup(props) {
    const single = computed(() => (props.mode === 'row' ? props.items[0] : null));
    const current = computed(() => {
      if (props.mode === 'row' && single.value) return single.value.choice;
      if (props.mode === 'defaults') return state.ui.defaults;
      const kinds = new Set(props.items.map((it) => it.choice.kind + ':' + it.choice.q));
      return kinds.size === 1 ? props.items[0].choice : { kind: '', q: '' };
    });
    const opts = computed(() => qualityOptions(props.items, current.value, { bulk: props.mode !== 'row' }));
    const sizeText = (o) => {
      if (o.disabled) return 'not offered';
      if (o.size) return (props.mode === 'row' ? '≈ ' : '≈ ') + fmtSize(o.size);
      return single.value && checking(single.value) ? 'checking…' : '';
    };
    function pick(kind, key) {
      if (props.mode === 'defaults') {
        state.ui.defaults.kind = kind; state.ui.defaults.q = key; closePop(); return;
      }
      if (props.mode === 'row') {
        patchOne(single.value.id, { kind, q: key });
        if (state.ui.pop) closePop();
        return;
      }
      patchItems(props.items.map((it) => ({ id: it.id, patch: { kind, q: kind === 'mp4' ? fallbackQ(it, key) : key } })));
    }
    const showCompat = computed(() => props.mode === 'row' && single.value && current.value.kind === 'mp4' && keyHeight(current.value.q) > 1080);
    const note = computed(() => {
      if (props.mode !== 'row') {
        return `Sizes are the total for ${plural(props.items.length, 'video')}. A video without the chosen quality gets the closest one below it.`;
      }
      if (current.value.kind === 'mp3') return 'YouTube’s own audio is about 130–160 kbps, so 192 kbps and up mostly makes a bigger file. 128 kbps is fine for everyday listening.';
      if (showCompat.value) return 'Above 1080p YouTube only has VP9/AV1 video. VLC and Chrome play it; turn on H.264 for older TVs and editors.';
      if (single.value && checking(single.value)) return 'Checking which qualities this video has…';
      return 'Greyed-out qualities aren’t offered for this video. 2K and 4K show up at the top only when a video has them.';
    });
    const toggleCompat = () => patchOne(single.value.id, { compat_h264: !single.value.choice.compat_h264 });
    return { opts, sizeText, pick, showCompat, note, single, toggleCompat };
  },
  template: `
<div style="display:flex;flex-direction:column;gap:12px">
  <div v-if="columns" style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px">
    <div style="border:1px solid var(--border);border-radius:10px;padding:4px">
      <div class="qhead">MP4 · video</div>
      <button v-for="o in opts.mp4" :key="o.key" class="qrow" :class="{on:o.on}" @click="pick('mp4',o.key)" :disabled="o.disabled" :aria-pressed="o.on"><span>{{ o.label }}</span><span class="qsize mono">{{ sizeText(o) }}</span></button>
    </div>
    <div style="border:1px solid var(--border);border-radius:10px;padding:4px;align-self:start">
      <div class="qhead">MP3 · audio</div>
      <button v-for="o in opts.mp3" :key="o.key" class="qrow" :class="{on:o.on}" @click="pick('mp3',o.key)" :aria-pressed="o.on"><span>{{ o.label }}</span><span class="qsize mono">{{ sizeText(o) }}</span></button>
    </div>
  </div>
  <div v-else style="display:flex;flex-direction:column;max-height:440px;overflow-y:auto;margin:0 -6px">
    <div class="qhead">MP4 · video</div>
    <button v-for="o in opts.mp4" :key="o.key" class="qrow" :class="{on:o.on}" @click="pick('mp4',o.key)" :disabled="o.disabled" :aria-pressed="o.on"><span>{{ o.label }}</span><span class="qsize mono">{{ sizeText(o) }}</span></button>
    <div class="qhead" style="margin-top:6px">MP3 · audio</div>
    <button v-for="o in opts.mp3" :key="o.key" class="qrow" :class="{on:o.on}" @click="pick('mp3',o.key)" :aria-pressed="o.on"><span>{{ o.label }}</span><span class="qsize mono">{{ sizeText(o) }}</span></button>
  </div>
  <div v-if="showCompat" class="box srow">
    <span style="display:flex;flex-direction:column"><span style="font-weight:600;font-size:.929rem">Convert to H.264 so it plays everywhere</span><span class="note">Re-encodes on your graphics card. Slower, but works in every editor and TV.</span></span>
    <button class="switch" :class="{on: single.choice.compat_h264}" role="switch" :aria-checked="single.choice.compat_h264" aria-label="Convert to H.264" @click="toggleCompat"><span class="knob"></span></button>
  </div>
  <div class="note">{{ note }}</div>
</div>`,
};

// ---------------------------------------------------------------- subtitles and lyrics

const PUTS = [['off', 'Off'], ['embed', 'Embed'], ['burn', 'Burn in']];
const PUT_NOTE = {
  off: 'The video downloads without subtitles inside. Use Download now if you want the files.',
  embed: 'Added inside the MP4 as tracks you switch on and off in your player. All ticked languages go in.',
  burn: 'Drawn onto the picture for good, so it shows on any player, phone or TV, but can’t be turned off. Uses the first ticked language. Re-encodes on your graphics card: roughly 1 extra minute per 10 minutes of 1080p.',
};
const KIND_LABEL = { uploaded: 'Uploaded', auto: 'Auto-generated', translated: 'Auto-translated' };
const FORMATS = ['srt', 'vtt', 'ass', 'lrc'];

function lyricsAsText() {
  const a = state.settings ? state.settings.lyrics_as : 'lrc';
  return a === 'mp3' ? 'the words go inside the MP3' : (a === 'both' ? 'saved as a .lrc file and inside the MP3' : 'saved as a .lrc file next to the MP3');
}

export const SubsPanel = {
  components: { Icon },
  props: {
    items: { type: Array, required: true },
    variant: { type: String, default: 'pop' }, // pop | inline
  },
  setup(props) {
    const showAll = ref(false);
    const one = computed(() => (props.items.length === 1 ? props.items[0] : null));
    const isMp4 = computed(() => (one.value ? one.value.choice.kind === 'mp4' : true));
    const isMp3 = computed(() => (one.value ? one.value.choice.kind === 'mp3' : true));

    const langs = computed(() => {
      if (one.value) {
        const it = one.value;
        const all = (it.tracks || []).map((t) => {
          const on = it.choice.subs.langs.includes(t.lang);
          return { lang: t.lang, name: t.name, meta: t.kinds.map((k) => KIND_LABEL[k]).join(' · '), on, main: !t.kinds.includes('translated') };
        });
        const main = all.filter((l) => l.main || l.on);
        return { list: showAll.value ? all : main, hidden: all.length - main.length };
      }
      const codes = new Map();
      for (const it of props.items) for (const t of it.tracks || []) {
        if (t.kinds.includes('translated')) continue;
        if (!codes.has(t.lang)) codes.set(t.lang, { lang: t.lang, name: t.name, with: [] });
        codes.get(t.lang).with.push(it);
      }
      const list = [...codes.values()].map((c) => ({ ...c, meta: `${c.with.length} of ${props.items.length}`, on: c.with.every((it) => it.choice.subs.langs.includes(c.lang)) }));
      return { list, hidden: 0 };
    });

    function toggleLang(l) {
      if (one.value) {
        const cur = one.value.choice.subs.langs;
        patchOne(one.value.id, { subs: { langs: l.on ? cur.filter((c) => c !== l.lang) : cur.concat([l.lang]) } });
        return;
      }
      patchItems(l.with.map((it) => {
        const cur = it.choice.subs.langs;
        return { id: it.id, patch: { subs: { langs: l.on ? cur.filter((c) => c !== l.lang) : (cur.includes(l.lang) ? cur : cur.concat([l.lang])) } } };
      }));
    }

    const fmt = computed(() => (props.items[0] ? props.items[0].choice.subs.fmt : 'srt'));
    const setFmt = (f) => patchItems(props.items.map((it) => ({ id: it.id, patch: { subs: { fmt: f } } })));

    const mp4s = computed(() => props.items.filter((it) => it.choice.kind === 'mp4' && (it.tracks || []).length));
    const put = computed(() => {
      const list = mp4s.value;
      if (!list.length) return one.value ? 'off' : '';
      const p = list[0].choice.subs.with_video;
      return list.every((it) => it.choice.subs.with_video === p) ? p : '';
    });
    function setPut(p) {
      patchItems(mp4s.value.map((it) => {
        const subs = { with_video: p };
        if (p !== 'off' && !it.choice.subs.langs.length && it.tracks.length) subs.langs = [it.tracks[0].lang];
        return { id: it.id, patch: { subs } };
      }));
    }
    const putNote = computed(() => {
      if (one.value) return (one.value.tracks || []).length ? PUT_NOTE[one.value.choice.subs.with_video] : 'No subtitles to put in this video.';
      return mp4s.value.length ? `Applies to the ${plural(mp4s.value.length, 'ticked MP4')} that have subtitles.` : 'None of the ticked videos is an MP4 with subtitles.';
    });

    const mp3s = computed(() => props.items.filter((it) => it.choice.kind === 'mp3' && it.lyrics && !checking(it)));
    const lyrOn = computed(() => mp3s.value.length > 0 && mp3s.value.every((it) => it.choice.lyrics_on));
    const lyrDisabled = computed(() => !mp3s.value.length);
    const toggleLyrics = () => { const on = !lyrOn.value; patchItems(mp3s.value.map((it) => ({ id: it.id, patch: { lyrics_on: on } }))); };
    const lyrNote = computed(() => {
      if (!one.value) {
        const all = props.items.filter((it) => it.choice.kind === 'mp3');
        const auto = mp3s.value.filter((it) => it.lyrics.source === 'auto').length;
        return mp3s.value.length ? `Lyrics were found for ${mp3s.value.length} of the ${all.length} ticked MP3s${auto ? ` (${auto} auto-generated)` : ''}. The others are skipped.` : 'No lyrics found for the ticked MP3s, so it’s greyed out.';
      }
      const it = one.value;
      if (checking(it)) return 'Checking for lyrics…';
      if (!it.lyrics) return it.music_only ? 'Its auto-generated captions only say “[Music]”, so there are no lyrics. Greyed out.' : 'No lyrics found for this one, so it’s greyed out.';
      const src = it.lyrics.source === 'auto' ? 'Auto-generated: made from YouTube’s automatic captions, so some words may be wrong. ' : 'From the creator’s own subtitles. ';
      return src + (it.choice.lyrics_on ? `On: ${lyricsAsText()} (change this in Settings).` : 'Off until you turn it on.');
    });

    // When a song has subtitles in several languages, pick which one becomes the lyrics (PLAN §8).
    const lyricChoices = computed(() => {
      const it = one.value;
      if (!it || !it.lyrics || it.choice.kind !== 'mp3') return [];
      return (it.tracks || []).filter((t) => !t.kinds.includes('translated'))
        .map((t) => ({ lang: t.lang, label: `${t.name} · ${t.kinds.map((k) => KIND_LABEL[k]).join(' · ')}` }));
    });
    const lyricLang = computed(() => (one.value && one.value.lyrics ? (one.value.choice.lyrics_lang || one.value.lyrics.lang) : ''));
    const setLyricLang = (e) => {
      const it = one.value;
      patchOne(it.id, { lyrics_lang: e.target.value === it.lyrics.lang ? null : e.target.value });
    };
    const hasTracks = computed(() => props.items.some((it) => (it.tracks || []).length));
    const dlNowDisabled = computed(() => {
      if (one.value) return hasTracks.value ? !one.value.choice.subs.langs.length : !one.value.lyrics;
      return !hasTracks.value;
    });
    const dlNowLabel = computed(() => (one.value ? (hasTracks.value || !one.value.lyrics ? 'Download now' : 'Download lyrics now') : 'Download subtitles now'));
    const dlNowNote = computed(() => {
      if (!one.value) return 'Saves just the subtitle files for every ticked video that has them. No videos are downloaded.';
      const it = one.value;
      if (hasTracks.value) return `Download now saves just the ticked subtitle files (${it.choice.trim ? 'only the trimmed part, re-timed' : 'whole video'}). The video isn’t downloaded.`;
      return it.lyrics ? 'Download now saves just the .lrc lyrics file.' : 'Nothing to download for this video.';
    });
    const headNote = computed(() => {
      if (!one.value) return 'Videos without a ticked language just skip it.';
      const n = (one.value.tracks || []).length;
      return n ? `${plural(n, 'language')} on YouTube` : '';
    });
    const noneText = computed(() => {
      if (one.value && checking(one.value)) return 'Checking for subtitles…';
      return one.value ? 'This video has no subtitles.' : 'None of these videos has subtitles.';
    });
    return {
      one, isMp4, isMp3, langs, toggleLang, showAll, fmt, setFmt, FORMATS, PUTS, put, setPut, putNote,
      lyrOn, lyrDisabled, toggleLyrics, lyrNote, hasTracks, lyricChoices, lyricLang, setLyricLang, dlNowDisabled, dlNowLabel, dlNowNote, headNote, noneText,
      dlNow: () => subsNow(props.items.map((it) => it.id)), closePop, mp4s,
    };
  },
  template: `
<div style="display:flex;flex-direction:column;gap:12px">
  <div v-if="variant==='inline'" style="display:flex;align-items:baseline;justify-content:space-between;gap:12px;flex-wrap:wrap"><span class="h">Subtitles</span><span class="note">{{ headNote }}</span></div>
  <div v-if="!hasTracks" class="note">{{ noneText }}</div>
  <template v-else>
    <div v-if="variant==='pop'" style="display:flex;flex-direction:column;gap:6px">
      <span class="lbl">Languages (tick one or more)</span>
      <div style="display:flex;flex-direction:column;gap:2px;max-height:190px;overflow-y:auto;padding:4px;border:1px solid var(--border);border-radius:9px">
        <label v-for="l in langs.list" :key="l.lang" class="opt" :class="{on:l.on}">
          <input type="checkbox" :checked="l.on" @change="toggleLang(l)">
          <span style="flex:1">{{ l.name }}</span><span style="font-size:.786rem;color:var(--muted)">{{ l.meta }}</span>
        </label>
        <button v-if="langs.hidden && !showAll" class="link" style="padding:6px 8px;text-align:left" @click="showAll=true">More languages ({{ langs.hidden }}, auto-translated)</button>
      </div>
    </div>
    <div v-else style="display:flex;flex-wrap:wrap;gap:6px">
      <button v-for="l in langs.list" :key="l.lang" class="lchip" :class="{on:l.on}" @click="toggleLang(l)" :aria-pressed="l.on" :title="l.meta"><span>{{ l.name }}</span><span style="font-size:.786rem;font-weight:500;opacity:.75">{{ l.meta }}</span></button>
      <button v-if="langs.hidden && !showAll" class="link" @click="showAll=true">+ {{ langs.hidden }} auto-translated</button>
    </div>
    <div style="display:flex;flex-direction:column;gap:6px">
      <span class="lbl">File format</span>
      <div class="segbar" :style="{gridTemplateColumns:'repeat(4,minmax(0,1fr))', maxWidth: variant==='inline' ? '300px' : 'none'}">
        <button v-for="f in FORMATS" :key="f" class="seg" :class="{on: fmt===f}" @click="setFmt(f)">{{ f.toUpperCase() }}</button>
      </div>
    </div>
  </template>
  <div v-if="isMp4" class="box" style="display:flex;flex-direction:column;gap:8px">
    <span class="lbl">{{ one ? 'With the video download' : 'MP4s: with the video download' }}</span>
    <div class="segbar" :style="{gridTemplateColumns:'repeat(3,minmax(0,1fr))', maxWidth: variant==='inline' ? '360px' : 'none'}">
      <button v-for="p in PUTS" :key="p[0]" class="seg" :class="{on: put===p[0]}" @click="setPut(p[0])" :disabled="!mp4s.length">{{ p[1] }}</button>
    </div>
    <span class="note">{{ putNote }}</span>
  </div>
  <div v-if="isMp3" class="box srow">
    <span style="display:flex;flex-direction:column"><span style="font-weight:600;font-size:.929rem">{{ one ? 'Save lyrics with the MP3' : 'MP3s: save lyrics' }}</span><span class="note">{{ lyrNote }}</span></span>
    <button class="switch" :class="{on: lyrOn}" role="switch" :aria-checked="lyrOn" aria-label="Save lyrics with the MP3" :disabled="lyrDisabled" @click="toggleLyrics"><span class="knob"></span></button>
  </div>
  <div v-if="isMp3 && lyricChoices.length > 1" class="srow" style="padding:0 2px">
    <label class="note" :for="'lyr-' + variant">Lyrics from</label>
    <select :id="'lyr-' + variant" class="field" :value="lyricLang" @change="setLyricLang" style="height:32px;max-width:260px">
      <option v-for="c in lyricChoices" :key="c.lang" :value="c.lang">{{ c.label }}</option>
    </select>
  </div>
  <div v-if="variant==='pop'" style="display:flex;flex-direction:column;gap:8px;padding-top:10px;border-top:1px solid var(--border)">
    <span class="note">{{ dlNowNote }}</span>
    <div style="display:flex;gap:8px">
      <button class="btn" style="flex:1" @click="closePop">Done</button>
      <button class="btn btn-primary" style="flex:1" @click="dlNow" :disabled="dlNowDisabled"><Icon name="download" :size="15" sw="2.2"/><span>{{ dlNowLabel }}</span></button>
    </div>
  </div>
  <div v-else style="display:flex;align-items:center;gap:12px;flex-wrap:wrap">
    <button class="btn" @click="dlNow" :disabled="dlNowDisabled"><Icon name="download" :size="15" sw="2.2"/><span>{{ dlNowLabel }}</span></button>
    <span class="note" style="flex:1;min-width:200px">{{ dlNowNote }}</span>
  </div>
</div>`,
};

// ---------------------------------------------------------------- storyboard frames

/** CSS for the frame of a YouTube storyboard sheet at time t (seconds). */
export function frameStyle(sheet, t) {
  const per = sheet.cols * sheet.rows;
  let start = 0;
  const frags = sheet.frags;
  for (let i = 0; i < frags.length; i++) {
    const f = frags[i];
    if (t < start + f.duration || i === frags.length - 1) {
      const idx = Math.max(0, Math.min(per - 1, Math.floor((t - start) * sheet.fps)));
      const col = idx % sheet.cols, row = Math.floor(idx / sheet.cols);
      return {
        backgroundImage: `url("${f.url}")`,
        backgroundSize: `${sheet.cols * 100}% ${sheet.rows * 100}%`,
        backgroundPosition: `${sheet.cols > 1 ? (col / (sheet.cols - 1)) * 100 : 0}% ${sheet.rows > 1 ? (row / (sheet.rows - 1)) * 100 : 0}%`,
      };
    }
    start += f.duration;
  }
  return {};
}

// ---------------------------------------------------------------- preview player (YouTube embed)

let ytPromise = null;
function loadYouTubeApi() {
  if (window.YT && window.YT.Player) return Promise.resolve(window.YT);
  if (ytPromise) return ytPromise;
  ytPromise = new Promise((resolve, reject) => {
    const prev = window.onYouTubeIframeAPIReady;
    window.onYouTubeIframeAPIReady = () => { if (prev) prev(); resolve(window.YT); };
    const s = document.createElement('script');
    s.src = 'https://www.youtube.com/iframe_api';
    s.onerror = () => { ytPromise = null; reject(new Error('offline')); };
    document.head.appendChild(s);
  });
  return ytPromise;
}

export const PreviewPlayer = {
  props: { item: { type: Object, required: true }, start: { type: Number, default: 0 }, board: Object, pos: { type: Number, default: 0 } },
  emits: ['time'],
  setup(props, { emit, expose }) {
    const host = ref(null);
    const failed = ref('');
    let player = null;
    let timer = null;
    let ready = false;

    async function create() {
      destroy();
      failed.value = '';
      try {
        const YT = await loadYouTubeApi();
        if (!host.value) return;
        const el = document.createElement('div');
        host.value.innerHTML = '';
        host.value.appendChild(el);
        player = new YT.Player(el, {
          host: 'https://www.youtube-nocookie.com',
          videoId: props.item.id,
          playerVars: { rel: 0, playsinline: 1, modestbranding: 1, start: Math.floor(props.start || 0), origin: location.origin },
          events: {
            onReady: () => { ready = true; },
            onError: (e) => {
              failed.value = [101, 150].includes(e.data)
                ? 'The owner doesn’t allow this video to play outside YouTube. Use the times or chapters to cut it.'
                : (e.data === 100 ? 'YouTube won’t play this video here, so there’s no preview. You can still type the times.'
                  : 'The preview couldn’t load. You can still type the times.');
            },
          },
        });
        timer = setInterval(() => {
          if (ready && player && player.getCurrentTime) emit('time', player.getCurrentTime() || 0);
        }, 250);
      } catch {
        failed.value = 'The preview needs an internet connection to YouTube. You can still type the times.';
      }
    }
    function destroy() {
      clearInterval(timer);
      timer = null;
      ready = false;
      if (player && player.destroy) { try { player.destroy(); } catch { /* already gone */ } }
      player = null;
    }
    function seek(t) { if (ready && player) { player.seekTo(t, true); emit('time', t); } }
    expose({ seek });
    onMounted(create);
    watch(() => props.item.id, create);
    onBeforeUnmount(destroy);
    return { host, failed, frameStyle, swatchFor };
  },
  template: `
<div class="player">
  <div ref="host" v-show="!failed" style="position:absolute;inset:0"></div>
  <template v-if="failed">
    <div v-if="board && board.large" :style="{position:'absolute',inset:0, ...frameStyle(board.large, pos)}"></div>
    <img v-else-if="item.thumbnail" :src="item.thumbnail" alt="" style="opacity:.55">
    <div v-else :style="{position:'absolute',inset:0,background: swatchFor(item.id)}"></div>
    <div :style="{position:'absolute',left:0,right:0,bottom:0,padding:'10px 14px',textAlign:'center',color:'#fff',fontSize:'.857rem',background:'linear-gradient(transparent, rgba(0,0,0,.75))'}">{{ failed }}</div>
  </template>
</div>`,
};

// ---------------------------------------------------------------- trim editor

const MODE_NOTE = {
  precise: 'Precise: cuts exactly at your times. The edges are re-encoded on your graphics card (a few seconds extra).',
  fast: 'Fast: no re-encoding, but the start snaps to the nearest keyframe, which can be a few seconds early.',
};

export const TrimPanel = {
  components: { Icon, PreviewPlayer },
  props: { item: { type: Object, required: true }, variant: { type: String, default: 'pop' } }, // pop | inline
  setup(props) {
    const player = ref(null);
    const pos = ref(0);
    const board = ref(null);
    async function loadBoard() {
      board.value = null;
      try { board.value = (await api(`/items/${encodeURIComponent(props.item.id)}/storyboard`)).storyboard; } catch { /* frames are optional */ }
    }
    onMounted(loadBoard);
    watch(() => props.item.id, loadBoard);
    const stripEl = ref(null);
    const stripW = ref(480);
    let ro = null;
    onMounted(() => {
      if (!stripEl.value) return;
      stripW.value = stripEl.value.clientWidth || 480;
      ro = new ResizeObserver((e) => { stripW.value = e[0].contentRect.width; });
      ro.observe(stripEl.value);
    });
    onBeforeUnmount(() => ro && ro.disconnect());
    const cells = computed(() => Math.max(4, Math.min(16, Math.round(stripW.value / 78))));
    const draft = reactive({ start: '', end: '', mode: 'precise' });
    const dur = computed(() => props.item.duration || 0);
    const isMp4 = computed(() => props.item.choice.kind === 'mp4');

    function reset() {
      const t = props.item.choice.trim;
      draft.start = hms(t ? t.start : 0);
      draft.end = hms(t ? t.end : dur.value);
      draft.mode = t ? t.mode : 'precise';
      pos.value = t ? t.start : 0;
    }
    reset();
    watch(() => props.item.id, reset);
    watch(() => props.item.duration, () => { if (!props.item.choice.trim) reset(); });

    const a = computed(() => parseHms(draft.start));
    const b = computed(() => parseHms(draft.end));
    const err = computed(() => {
      if (!dur.value) return 'Waiting for the video’s length…';
      if (a.value === null || b.value === null) return 'Use HH:MM:SS, for example 00:01:12.';
      if (b.value > dur.value) return `The end is past the end of the video (${hms(dur.value)}).`;
      if (b.value <= a.value) return 'The end must be after the start.';
      return '';
    });
    const line = computed(() => {
      if (err.value) return '';
      const len = b.value - a.value;
      const full = a.value === 0 && b.value === dur.value;
      return full ? `Whole video · ${hms(dur.value)}` : `Clip ${hms(a.value)} → ${hms(b.value)} · ${Math.floor(len / 60)} min ${len % 60} s`;
    });

    let liveTimer = null;
    function commitLive() {
      if (props.variant !== 'inline') return;
      clearTimeout(liveTimer);
      liveTimer = setTimeout(() => { if (!err.value) apply(); }, 350);
    }
    function apply() {
      if (err.value) return;
      patchOne(props.item.id, { trim: { start: a.value, end: b.value, mode: draft.mode } });
      if (props.variant === 'pop') closePop();
    }
    function removeTrim() {
      draft.start = hms(0); draft.end = hms(dur.value); draft.mode = 'precise';
      patchOne(props.item.id, { trim: null });
      if (props.variant === 'pop') closePop();
    }
    const setStart = (t) => { draft.start = hms(t); commitLive(); };
    const setEnd = (t) => { draft.end = hms(t); commitLive(); };
    const setMode = (m) => { draft.mode = m; commitLive(); };
    const onTime = (t) => { pos.value = t; };
    const scrub = (e) => { const t = Number(e.target.value); pos.value = t; if (player.value) player.value.seek(t); };
    const onRangeA = (e) => { const t = Math.min(Number(e.target.value), (b.value ?? dur.value) - 1); setStart(Math.max(0, t)); if (player.value) player.value.seek(t); };
    const onRangeB = (e) => { const t = Math.max(Number(e.target.value), (a.value ?? 0) + 1); setEnd(Math.min(dur.value, t)); if (player.value) player.value.seek(t); };
    const chapters = computed(() => (props.item.chapters || []).map((c) => ({
      label: `${c.title} · ${hms(c.start).replace(/^00:/, '')}`,
      pick: () => { setStart(c.start); setEnd(c.end || dur.value); if (player.value) player.value.seek(c.start); },
    })));
    // Filmstrip: frames from YouTube's storyboard, one cell per ~78 px so frames keep their 16:9 shape.
    const frames = computed(() => {
      const n = cells.value;
      const d = dur.value || 1;
      const sheet = board.value && board.value.small;
      return Array.from({ length: n }, (_, i) => {
        if (sheet) return frameStyle(sheet, ((i + 0.5) / n) * d);
        if (!props.item.thumbnail) return { background: swatchFor(props.item.id) };
        return { backgroundImage: `url("${props.item.thumbnail}")` };
      });
    });
    const pct = (t) => (dur.value ? Math.max(0, Math.min(100, (t / dur.value) * 100)) : 0);
    const selLeft = computed(() => pct(a.value ?? 0));
    const selWidth = computed(() => Math.max(0, pct(b.value ?? dur.value) - pct(a.value ?? 0)));
    return {
      player, pos, draft, dur, isMp4, err, line, apply, removeTrim, setMode, onTime, scrub, onRangeA, onRangeB,
      chapters, frames, cells, stripEl, board, selLeft, selWidth, pct, hms, MODE_NOTE, a, b, commitLive,
      startHere: () => setStart(Math.floor(pos.value)), endHere: () => setEnd(Math.ceil(pos.value)),
      fullVideo: () => { setStart(0); setEnd(dur.value); },
    };
  },
  template: `
<div :style="variant==='inline' ? 'display:flex;flex-wrap:wrap;gap:18px;align-items:flex-start' : 'display:flex;flex-direction:column;gap:12px'">
  <div :style="variant==='inline' ? 'flex:1 1 380px;min-width:0;display:flex;flex-direction:column;gap:10px' : 'display:flex;flex-direction:column;gap:10px'">
    <PreviewPlayer ref="player" :item="item" :start="a || 0" :board="board" :pos="pos" @time="onTime"/>
    <label class="sr" :for="'scrub-' + variant">Preview position</label>
    <input :id="'scrub-' + variant" class="scrub" type="range" min="0" :max="dur || 1" step="1" :value="pos" @input="scrub">
    <div class="strip" ref="stripEl">
      <div class="filmstrip" :style="{gridTemplateColumns: 'repeat(' + cells + ',minmax(0,1fr))'}">
        <div v-for="(f, i) in frames" :key="i" :style="f"></div>
      </div>
      <div style="position:absolute;inset:0;border-radius:8px;overflow:hidden;pointer-events:none">
        <div :style="{position:'absolute',top:0,bottom:0,left: selLeft + '%',width: selWidth + '%',border:'2px solid var(--accent)',borderRadius:'6px',boxShadow:'0 0 0 9999px rgba(0,0,0,.5)'}"></div>
        <div :style="{position:'absolute',top:0,bottom:0,left: pct(pos) + '%',width:'2px',background:'#fff'}"></div>
      </div>
      <input type="range" min="0" :max="dur || 1" step="1" :value="a ?? 0" @input="onRangeA" aria-label="Trim start">
      <input type="range" min="0" :max="dur || 1" step="1" :value="b ?? dur" @input="onRangeB" aria-label="Trim end">
    </div>
    <div class="mono" style="display:flex;justify-content:space-between;font-size:.786rem;color:var(--muted)"><span>00:00:00</span><span>{{ hms(pos) }}</span><span>{{ hms(dur) }}</span></div>
  </div>
  <div :style="variant==='inline' ? 'flex:1 1 250px;min-width:0;display:flex;flex-direction:column;gap:12px' : 'display:flex;flex-direction:column;gap:12px'">
    <div v-if="variant==='inline'" style="display:flex;align-items:center;justify-content:space-between;gap:8px">
      <span class="h">Cut</span><button class="link" @click="fullVideo">Use full video</button>
    </div>
    <div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px">
      <label style="display:flex;flex-direction:column;gap:4px"><span class="lbl">Start</span><input class="field mono" v-model="draft.start" @change="commitLive" placeholder="HH:MM:SS"></label>
      <label style="display:flex;flex-direction:column;gap:4px"><span class="lbl">End</span><input class="field mono" v-model="draft.end" @change="commitLive" placeholder="HH:MM:SS"></label>
      <button class="btn sm" @click="startHere">Start at playhead</button>
      <button class="btn sm" @click="endHere">End at playhead</button>
    </div>
    <div v-if="err" role="alert" style="font-size:.857rem;color:var(--danger)">{{ err }}</div>
    <div v-else class="note mono" style="color:var(--text)">{{ line }}</div>
    <template v-if="isMp4">
      <div class="segbar" style="grid-template-columns:repeat(2,minmax(0,1fr))">
        <button class="seg" :class="{on: draft.mode==='fast'}" @click="setMode('fast')">Fast cut</button>
        <button class="seg" :class="{on: draft.mode==='precise'}" @click="setMode('precise')">Precise cut</button>
      </div>
      <div class="note">{{ MODE_NOTE[draft.mode] }}</div>
    </template>
    <div v-else class="note">MP3 cuts are always exact to the second.</div>
    <div v-if="chapters.length" style="display:flex;flex-direction:column;gap:6px">
      <span class="lbl">Chapters</span>
      <div style="display:flex;flex-wrap:wrap;gap:6px"><button v-for="c in chapters" :key="c.label" class="lchip" style="height:28px;font-size:.857rem" @click="c.pick">{{ c.label }}</button></div>
    </div>
    <div v-if="variant==='pop'" style="display:flex;justify-content:space-between;gap:8px">
      <button class="btn" @click="removeTrim">Remove trim</button>
      <button class="btn btn-primary" @click="apply" :disabled="!!err">Apply</button>
    </div>
  </div>
</div>`,
};

export { choiceLabel, detailsKnown };
