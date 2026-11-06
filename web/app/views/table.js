// Table layout (opens first): one row per video, popovers for quality / subtitles / trim.
import { computed } from '../../vendor/vue.esm-browser.prod.js';
import { Icon } from '../components/icon.js';
import { OwnFolder, SortSelect, LoadMore, Thumb } from '../components/shell.js';
import { state, view, toggleSel, setAllSel, clearSel, openPop, patchOne, patchItems, applyDefaults, download, totalSize, recheck, cancelJob } from '../store.js';
import { choiceLabel } from '../quality.js';
import { fmtSize, totalText } from '../format.js';
import { rowModel, jobState, toggleQuick, downloadedBefore } from './rows.js';

const LANGS = [['keep', 'Keep as is'], ['en', 'English'], ['ur', 'Urdu'], ['hi', 'Hindi'], ['ar', 'Arabic'], ['es', 'Spanish'], ['fr', 'French'], ['de', 'German']];

export const TableView = {
  components: { Icon, OwnFolder, SortSelect, LoadMore, Thumb },
  setup() {
    const rows = computed(() => view.sorted.value.map((it) => ({ it, m: rowModel(it), j: jobState(it.id), prev: downloadedBefore(it.id) })));
    const visibleIds = computed(() => view.sorted.value.map((it) => it.id));
    const avail = view.available;
    const selCount = computed(() => view.selected.value.length);
    const allSel = computed(() => avail.value.length > 0 && selCount.value === avail.value.length);
    const allArt = computed(() => avail.value.length > 0 && avail.value.every((it) => it.choice.artwork));
    const listMeta = computed(() => {
      const c = state.list.counts;
      const parts = [`${avail.value.length} videos`];
      if (c.unavailable) parts.push(`${c.unavailable} unavailable`);
      const secs = avail.value.reduce((a, it) => a + (it.duration || 0), 0);
      if (secs) parts.push(totalText(secs));
      if (c.total && c.checked < c.total) parts.push(`checking subtitles & lyrics ${c.checked}/${c.total}`);
      return parts.join(' · ');
    });
    const busy = computed(() => state.jobs.filter((j) => j.status === 'queued' || j.status === 'active'));
    const active = computed(() => busy.value.filter((j) => j.status === 'active'));
    const queueSummary = computed(() => {
      if (!busy.value.length) return `Downloads · ${state.history.length} done`;
      const speed = active.value.reduce((a, j) => a + (j.speed || 0), 0);
      return `${active.value.length} downloading` + (busy.value.length > active.value.length ? ` · ${busy.value.length - active.value.length} queued` : '') + (speed ? ` · ${(speed / 1e6).toFixed(1)} MB/s` : '');
    });
    function toggleAllArt() {
      const on = !allArt.value;
      patchItems(avail.value.map((it) => ({ id: it.id, patch: { artwork: on } })));
    }
    const cancel = (j) => j && cancelJob(j.id);
    return {
      state, view, rows, visibleIds, selCount, allSel, allArt, listMeta, LANGS, queueSummary, active, busy,
      scopeText: computed(() => (selCount.value ? `the ${selCount.value} ticked` : `all ${avail.value.length} videos`)),
      defQText: computed(() => choiceLabel(state.ui.defaults)),
      selSize: computed(() => fmtSize(totalSize(view.selected.value))),
      toggleSel, setAllSel, clearSel, openPop, patchOne, applyDefaults, toggleQuick, toggleAllArt, recheck, cancel,
      download: (ids) => download(ids),
      downloadSelected: () => download(view.selected.value.map((it) => it.id)),
      openDrawer: () => { state.ui.drawerOpen = true; state.ui.drawerTab = busy.value.length ? 'active' : 'hist'; },
    };
  },
  template: `
<section style="display:flex;align-items:center;gap:10px 14px;flex-wrap:wrap;padding:10px 14px;border:1px dashed var(--border-strong);border-radius:12px">
  <span style="font-size:.929rem;font-weight:600">Set for {{ scopeText }}</span>
  <button class="pick" style="width:180px" @click="openPop('quality','bulk',$event)" aria-haspopup="dialog" :aria-label="'Quality to apply: ' + defQText"><span>{{ defQText }}</span><Icon name="chevron" :size="12" sw="2.6"/></button>
  <label style="display:inline-flex;align-items:center;gap:6px;font-size:.929rem;color:var(--muted)">Subtitles
    <select class="field" v-model="state.ui.defaults.lang" style="height:32px"><option v-for="l in LANGS" :key="l[0]" :value="l[0]">{{ l[1] }}</option></select>
  </label>
  <span style="display:inline-flex;align-items:center;gap:8px;font-size:.929rem;color:var(--muted)">Embed subs / save lyrics
    <button class="switch" :class="{on: state.ui.defaults.put}" role="switch" :aria-checked="state.ui.defaults.put" aria-label="Embed subtitles in MP4s and save lyrics with MP3s" @click="state.ui.defaults.put = !state.ui.defaults.put"><span class="knob"></span></button>
  </span>
  <label style="display:inline-flex;align-items:center;gap:6px;font-size:.929rem;color:var(--muted)"><input type="checkbox" v-model="state.ui.defaults.art">Artwork</label>
  <button class="btn" style="margin-left:auto;height:32px" @click="applyDefaults" :disabled="!view.available.value.length">Apply</button>
</section>

<section class="card">
  <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;padding:12px 16px;border-bottom:1px solid var(--border);flex-wrap:wrap">
    <div style="display:flex;align-items:baseline;gap:10px;flex-wrap:wrap">
      <span style="font-weight:700;font-size:1.071rem">{{ state.list.title || 'Your links' }}</span>
      <span class="note">{{ listMeta }}</span>
    </div>
    <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
      <OwnFolder/>
      <label for="mzv-order-t" class="note">Sort</label>
      <SortSelect id="mzv-order-t"/>
    </div>
  </div>
  <div style="overflow-x:auto">
    <div style="min-width:1060px">
      <div class="tgrid head">
        <div><input type="checkbox" :checked="allSel" @change="setAllSel(!allSel)" aria-label="Select all videos"></div>
        <span>Video</span><span>Quality</span><span>Subtitles</span>
        <label style="display:inline-flex;align-items:center;gap:6px;cursor:pointer"><input type="checkbox" :checked="allArt" @change="toggleAllArt"><span>Art</span></label>
        <span style="text-align:right">Download</span>
      </div>

      <template v-if="state.list.resolving && !rows.length">
        <div v-for="n in 5" :key="n" class="tgrid" style="padding:12px 16px">
          <div class="skel" style="width:16px;height:16px"></div>
          <div style="display:flex;gap:12px;align-items:center"><div class="skel" style="width:96px;height:54px"></div><div style="flex:1;display:flex;flex-direction:column;gap:6px"><div class="skel" style="height:14px"></div><div class="skel" style="width:50%;height:12px"></div></div></div>
          <div class="skel" style="height:32px"></div><div class="skel" style="height:48px"></div><div class="skel" style="width:16px;height:16px"></div><div class="skel" style="height:36px"></div>
        </div>
      </template>
      <div v-else-if="!rows.length" class="note" style="padding:48px 24px;text-align:center">Paste a link at the top and press Fetch to get started.</div>

      <template v-for="r in rows" :key="r.it.id">
        <div v-if="r.it.status !== 'unavailable'" class="row tgrid" :class="{'is-sel': state.ui.sel[r.it.id]}">
          <div><input type="checkbox" :checked="!!state.ui.sel[r.it.id]" @click="toggleSel(r.it.id, $event.shiftKey, visibleIds)" :aria-label="'Select ' + r.it.title"></div>
          <div style="display:flex;gap:12px;align-items:center;min-width:0">
            <Thumb :item="r.it"/>
            <div style="min-width:0;display:flex;flex-direction:column;gap:3px">
              <div class="ellipsis" style="font-weight:600;line-height:1.3" :title="r.it.title">{{ r.it.title || r.it.url }}</div>
              <div class="note">{{ r.m.meta }}</div>
              <div style="display:flex;gap:6px;flex-wrap:wrap">
                <span v-if="r.prev" class="tag warn">Downloaded before</span>
                <span v-if="r.it.is_short" class="tag">Short</span>
                <span v-if="r.it.choice.trim" class="tag accent">
                  <Icon name="scissors" :size="12" sw="2.2"/>
                  <button class="tag-btn mono" @click="openPop('trim', r.it.id, $event)" aria-label="Edit trim">{{ r.m.trimText }}</button>
                  <button class="tag-x" @click="patchOne(r.it.id, {trim: null})" aria-label="Remove trim"><Icon name="x" :size="10" sw="3"/></button>
                </span>
              </div>
            </div>
          </div>
          <div style="display:flex;flex-direction:column;gap:5px;min-width:0">
            <button class="pick" style="width:100%" @click="openPop('quality', r.it.id, $event)" aria-haspopup="dialog" :aria-label="'Quality for ' + r.it.title + ': ' + r.m.qText"><span>{{ r.m.qText }}</span><Icon name="chevron" :size="12" sw="2.6"/></button>
            <span class="mono" style="font-size:.821rem;color:var(--muted)">{{ r.m.sizeText }}</span>
          </div>
          <div style="display:flex;flex-direction:column;gap:6px;min-width:0">
            <button v-if="r.m.subsBtn" class="pick" :class="{'is-on': r.m.wOn}" style="width:100%" @click="openPop('subs', r.it.id, $event)" aria-haspopup="dialog" :aria-label="'Subtitles for ' + r.it.title"><span>{{ r.m.subsText }}</span><Icon name="chevron" :size="12" sw="2.6"/></button>
            <span v-else class="note" style="display:flex;align-items:center;height:32px">{{ r.m.ck ? 'No subtitles' : 'Checking…' }}</span>
            <div style="display:flex;align-items:center;gap:8px">
              <button class="switch sm" :class="{on: r.m.wOn}" role="switch" :aria-checked="r.m.wOn" :aria-label="(r.m.isMp4 ? 'Embed subtitles in ' : 'Save lyrics for ') + r.it.title" :disabled="!r.m.wAvail" @click="toggleQuick(r.it)"><span class="knob"></span></button>
              <span :style="{fontSize:'.857rem', color: r.m.wAvail ? 'var(--text)' : 'var(--muted)'}">{{ r.m.wText }}</span>
            </div>
          </div>
          <div><input type="checkbox" :checked="r.it.choice.artwork" @change="patchOne(r.it.id, {artwork: !r.it.choice.artwork})" :aria-label="'Artwork for ' + r.it.title"></div>
          <div style="display:flex;align-items:center;justify-content:flex-end;gap:6px">
            <button class="icon-btn" @click="openPop('trim', r.it.id, $event)" aria-haspopup="dialog" :aria-label="'Trim ' + r.it.title" :disabled="!r.it.duration"><Icon name="scissors"/></button>
            <button v-if="r.j.st==='idle'" class="btn btn-primary" style="width:116px" @click="download([r.it.id])"><Icon name="download" :size="15" sw="2.2"/><span>Download</span></button>
            <div v-else-if="r.j.st==='queued'" style="width:116px;height:36px;display:flex;align-items:center;justify-content:space-between;gap:6px;padding:0 4px 0 12px;border-radius:9px;background:var(--surface2);font-size:.857rem;color:var(--muted)">
              <span>Queued</span><button class="chip-x" @click="cancel(r.j.job)" :aria-label="'Cancel ' + r.it.title"><Icon name="x" :size="12" sw="2.6"/></button>
            </div>
            <div v-else-if="r.j.st==='active'" style="width:116px;display:flex;flex-direction:column;gap:4px" :title="r.j.job.stage">
              <div style="display:flex;align-items:center;justify-content:space-between;font-size:.821rem">
                <span class="mono" style="font-weight:600">{{ r.j.label }}</span>
                <button class="chip-x" style="width:22px;height:22px" @click="cancel(r.j.job)" :aria-label="'Cancel ' + r.it.title"><Icon name="x" :size="11" sw="2.8"/></button>
              </div>
              <div class="progress" :class="{busy: r.j.indeterminate}" role="progressbar" :aria-valuenow="r.j.pct" aria-valuemin="0" aria-valuemax="100" :aria-label="'Downloading ' + r.it.title"><div :style="{width: (r.j.indeterminate ? 100 : r.j.pct) + '%'}"></div></div>
            </div>
            <div v-else-if="r.j.st==='failed'" style="width:116px;display:flex;gap:6px" :title="r.j.job.error">
              <span class="tag" style="flex:1;height:36px;justify-content:center;border-radius:9px;color:var(--danger);background:var(--warn-soft)">Failed</span>
              <button class="icon-btn" @click="download([r.it.id])" :aria-label="'Try ' + r.it.title + ' again'"><Icon name="retry" :size="15"/></button>
            </div>
            <div v-else style="width:116px;display:flex;gap:6px" :title="r.j.skipped ? r.j.job.error : (r.j.job.files || [])[0]">
              <span class="tag ok" style="flex:1;height:36px;justify-content:center;border-radius:9px"><Icon name="check" :size="13" sw="2.6"/>{{ r.j.skipped ? 'Exists' : 'Saved' }}</span>
              <button class="icon-btn" @click="download([r.it.id])" :aria-label="'Download ' + r.it.title + ' again'"><Icon name="again" :size="15"/></button>
            </div>
          </div>
        </div>
        <div v-else class="tgrid" style="grid-template-columns:36px minmax(0,1fr) auto;background:var(--surface2)">
          <div><input type="checkbox" disabled aria-label="Unavailable video"></div>
          <div style="display:flex;gap:12px;align-items:center;min-width:0">
            <div style="flex:0 0 auto;width:96px;height:54px;border-radius:8px;background:var(--border);color:var(--muted);display:flex;align-items:center;justify-content:center"><Icon name="lock" :size="20"/></div>
            <div style="min-width:0">
              <div class="ellipsis" style="font-weight:600;color:var(--muted)">{{ r.it.title || 'Unavailable video' }}</div>
              <div style="font-size:.857rem;color:var(--danger)">{{ r.it.reason }}</div>
            </div>
          </div>
          <div style="display:flex;gap:6px;align-items:center">
            <button class="btn sm" @click="recheck(r.it.id)" title="Check this video again"><Icon name="retry" :size="13"/>Retry</button>
            <span class="tag">Skipped</span>
          </div>
        </div>
      </template>
    </div>
  </div>
  <LoadMore/>
</section>

<div style="position:sticky;bottom:12px;z-index:20">
  <div class="card" style="display:flex;align-items:center;justify-content:space-between;gap:10px 16px;padding:8px 8px 8px 16px;flex-wrap:wrap;box-shadow:var(--shadow-lg)">
    <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap;font-size:.929rem">
      <template v-if="selCount">
        <strong>{{ selCount }} selected</strong>
        <span class="note mono">≈ {{ selSize }}</span>
        <button class="tag-btn" style="color:var(--accent-text);font-size:.929rem;text-decoration:underline" @click="clearSel">Clear</button>
      </template>
      <span v-else class="note">Tick videos to download them together, or use each row’s Download button.</span>
    </div>
    <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
      <button class="btn" @click="openDrawer"><span class="dot" :style="{background: active.length ? 'var(--accent)' : 'var(--border-strong)'}"></span><span>{{ queueSummary }}</span></button>
      <button class="btn btn-primary" @click="downloadSelected" :disabled="!selCount"><Icon name="download" :size="15" sw="2.2"/><span>{{ selCount ? 'Download ' + selCount : 'Download ticked' }}</span></button>
    </div>
  </div>
</div>`,
};
