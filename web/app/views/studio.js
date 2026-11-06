// Studio layout: list on the left, editor on the right. Tick 2+ videos to edit them all at once.
import { computed } from '../../vendor/vue.esm-browser.prod.js';
import { Icon } from '../components/icon.js';
import { OwnFolder, SortSelect, LoadMore, Thumb, swatchFor } from '../components/shell.js';
import { QualityPanel, SubsPanel, TrimPanel } from '../components/panels.js';
import { state, view, toggleSel, setAllSel, clearSel, focusItem, patchOne, patchItems, download, totalSize, recheck, cancelJob } from '../store.js';
import { choiceLabel, itemSize } from '../quality.js';
import { fmtDate, fmtSize, hms, fileBase, totalText } from '../format.js';
import { rowModel, jobState, downloadedBefore, isChecking } from './rows.js';

export const StudioView = {
  components: { Icon, OwnFolder, SortSelect, LoadMore, Thumb, QualityPanel, SubsPanel, TrimPanel },
  setup() {
    const avail = view.available;
    const selRows = view.selected;
    const batch = computed(() => selRows.value.length >= 2);
    const focus = computed(() => (batch.value ? null : view.focusItem.value));
    const visibleIds = computed(() => view.sorted.value.map((it) => it.id));
    const allSel = computed(() => avail.value.length > 0 && selRows.value.length === avail.value.length);
    const list = computed(() => view.sorted.value.map((it) => {
      const m = rowModel(it);
      const j = jobState(it.id);
      return {
        it, m, j,
        badge: it.choice.kind === 'mp3' ? `MP3 ${it.choice.q}` : `MP4 ${it.choice.q}`,
        statusText: j.st === 'active' ? j.label : ({ queued: 'Queued', done: j.skipped ? 'Exists' : 'Saved', failed: 'Failed' }[j.st] || (isChecking(it) ? 'Checking…' : '')),
        statusColor: j.st === 'done' ? 'var(--success)' : (j.st === 'failed' ? 'var(--danger)' : (j.st === 'idle' ? 'var(--muted)' : 'var(--accent-text)')),
      };
    }));
    const listMeta = computed(() => {
      const c = state.list.counts;
      const parts = [`${avail.value.length} videos`];
      if (c.unavailable) parts.push(`${c.unavailable} unavailable`);
      const secs = avail.value.reduce((a, it) => a + (it.duration || 0), 0);
      if (secs) parts.push(totalText(secs));
      if (c.total && c.checked < c.total) parts.push(`checking ${c.checked}/${c.total}`);
      return parts.join(' · ');
    });

    const single = computed(() => {
      const it = focus.value;
      if (!it) return null;
      const j = jobState(it.id);
      const parts = [choiceLabel(it.choice)];
      const t = it.choice.trim;
      if (t) parts.push(`clip ${hms(t.start)}–${hms(t.end)}`);
      if (it.choice.kind === 'mp4' && it.choice.subs.with_video !== 'off' && (it.tracks || []).length) parts.push(it.choice.subs.with_video === 'burn' ? 'subtitles burned in' : 'subtitles embedded');
      if (it.choice.kind === 'mp3' && it.choice.lyrics_on && it.lyrics) parts.push(it.lyrics.source === 'auto' ? 'lyrics (auto-generated)' : 'lyrics');
      if (it.choice.artwork) parts.push('artwork');
      const size = itemSize(it);
      return {
        it, j, prev: downloadedBefore(it.id),
        meta: [it.channel, fmtDate(it.upload_date), it.duration ? hms(it.duration) : ''].filter(Boolean).join(' · '),
        qNow: choiceLabel(it.choice) + (size ? ' · ≈ ' + fmtSize(size) : ''),
        summary: parts.join(' · '),
        sizeText: (size ? '≈ ' + fmtSize(size) + ' · ' : '') + fileBase(it) + '.' + it.choice.kind,
        busyLine: j.st === 'queued' ? 'Waiting for a free slot' : (j.job && j.st === 'active'
          ? (j.job.stage && j.job.stage !== 'Downloading' ? j.job.stage + '…' : `${j.pct}% · ${((j.job.speed || 0) / 1e6).toFixed(1)} MB/s` + (j.job.eta ? ` · ${Math.ceil(j.job.eta)} s left` : ''))
          : ''),
        artNote: it.choice.artwork ? (it.choice.kind === 'mp3' ? 'Thumbnail cropped to a square as cover art, plus title, channel and date tags.' : 'Thumbnail (16:9) as cover art, plus title, channel and date tags.') : 'No cover art or tags.',
      };
    });

    const b = computed(() => {
      if (!batch.value) return null;
      const kinds = {};
      for (const it of selRows.value) { const k = choiceLabel(it.choice); kinds[k] = (kinds[k] || 0) + 1; }
      const allArt = selRows.value.every((it) => it.choice.artwork);
      return {
        count: selRows.value.length, thumbs: selRows.value.slice(0, 4), allArt,
        summary: Object.keys(kinds).map((k) => `${kinds[k]} × ${k}`).join(', '),
        sizeText: '≈ ' + fmtSize(totalSize(selRows.value)) + ' in total',
      };
    });
    const toggleBatchArt = () => { const on = !b.value.allArt; patchItems(selRows.value.map((it) => ({ id: it.id, patch: { artwork: on } }))); };
    return {
      state, view, list, listMeta, batch, focus, single, b, selRows, allSel, visibleIds, swatchFor,
      toggleSel, setAllSel, clearSel, focusItem, patchOne, recheck, toggleBatchArt,
      download: (ids) => download(ids), cancel: (j) => j && cancelJob(j.id),
    };
  },
  template: `
<div style="display:flex;flex-wrap:wrap;gap:16px;align-items:flex-start">
  <section class="card" aria-label="Videos" style="flex:1 1 360px;max-width:430px;min-width:0;display:flex;flex-direction:column">
    <div style="display:flex;align-items:center;gap:10px;padding:12px 14px;border-bottom:1px solid var(--border)">
      <input type="checkbox" :checked="allSel" @change="setAllSel(!allSel)" aria-label="Select all videos">
      <div style="flex:1;min-width:0"><div class="h ellipsis">{{ state.list.title || 'Your links' }}</div><div class="note">{{ listMeta }}</div></div>
      <label for="mzv-order-s" class="sr">Sort videos</label>
      <SortSelect id="mzv-order-s" width="132px"/>
    </div>
    <OwnFolder block/>
    <div style="padding:8px;display:flex;flex-direction:column;gap:2px;max-height:calc(100vh - 290px);min-height:240px;overflow-y:auto">
      <template v-if="state.list.resolving && !list.length">
        <div v-for="n in 6" :key="n" style="display:grid;grid-template-columns:20px 84px minmax(0,1fr);gap:10px;align-items:center;padding:6px 8px">
          <div class="skel" style="width:16px;height:16px"></div><div class="skel" style="width:84px;height:47px"></div>
          <div style="display:flex;flex-direction:column;gap:6px"><div class="skel" style="height:13px"></div><div class="skel" style="width:40%;height:12px"></div></div>
        </div>
      </template>
      <template v-for="r in list" :key="r.it.id">
        <div v-if="r.it.status !== 'unavailable'" class="lrow" :class="{'is-focus': focus && focus.id===r.it.id, 'is-checked': state.ui.sel[r.it.id]}">
          <input type="checkbox" :checked="!!state.ui.sel[r.it.id]" @click="toggleSel(r.it.id, $event.shiftKey, visibleIds)" :aria-label="'Select ' + r.it.title">
          <button class="lrow-btn" @click="focusItem(r.it.id)" :aria-current="focus && focus.id===r.it.id ? 'true' : 'false'">
            <Thumb :item="r.it" :w="84" :h="47" :pct="r.j.st==='active' || r.j.st==='queued' ? r.j.pct : -1"/>
            <span style="min-width:0;display:flex;flex-direction:column;gap:4px">
              <span class="ellipsis" style="font-weight:500;font-size:.964rem">{{ r.it.title || r.it.url }}</span>
              <span style="display:flex;align-items:center;gap:6px;color:var(--muted)">
                <span class="mini">{{ r.badge }}</span>
                <Icon v-if="r.it.choice.trim" name="scissors" :size="13"/>
                <Icon v-if="r.m.hasSubs" name="cc" :size="14"/>
                <Icon v-if="r.it.choice.artwork" name="image" :size="13"/>
                <span :style="{marginLeft:'auto',fontSize:'.821rem',fontWeight:600,color:r.statusColor}">{{ r.statusText }}</span>
              </span>
            </span>
          </button>
        </div>
        <div v-else class="lrow" style="opacity:.6">
          <input type="checkbox" disabled aria-label="Unavailable video">
          <div style="display:grid;grid-template-columns:84px minmax(0,1fr);gap:10px;align-items:center">
            <span style="width:84px;height:47px;border-radius:7px;background:var(--border);color:var(--muted);display:flex;align-items:center;justify-content:center"><Icon name="lock" :size="18"/></span>
            <span style="display:flex;flex-direction:column;min-width:0"><span class="ellipsis" style="font-weight:500;font-size:.964rem">{{ r.it.title || 'Unavailable video' }}</span><span class="note">{{ r.it.reason }}</span>
              <button class="link" style="align-self:flex-start" @click="recheck(r.it.id)">Retry</button></span>
          </div>
        </div>
      </template>
    </div>
    <LoadMore compact/>
    <div class="note" style="padding:10px 14px;border-top:1px solid var(--border)">Click a video to edit it. Tick two or more to edit them together.</div>
  </section>

  <section class="card" aria-label="Video settings" style="flex:999 1 600px;min-width:0;display:flex;flex-direction:column">
    <div v-if="!single && !b" style="padding:64px 24px;text-align:center;color:var(--muted)">
      {{ view.items.value.length ? 'Click a video on the left to edit it.' : 'Paste a link at the top and press Fetch to get started.' }}
    </div>

    <template v-if="single">
      <div style="padding:16px 18px;border-bottom:1px solid var(--border);display:flex;flex-direction:column;gap:6px">
        <div style="font-weight:600;font-size:1.214rem;line-height:1.3">{{ single.it.title || single.it.url }}</div>
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
          <span class="note">{{ single.meta }}</span>
          <span v-if="single.prev" class="tag warn">Downloaded before</span>
          <span v-if="single.it.status==='checking' || single.it.status==='listed'" class="tag">Reading details…</span>
        </div>
      </div>
      <div style="padding:16px 18px;display:flex;flex-direction:column;gap:18px">
        <TrimPanel v-if="single.it.duration" :item="single.it" variant="inline"/>
        <div class="sec" :style="single.it.duration ? '' : 'border-top:0;padding-top:0'">
          <div style="display:flex;align-items:baseline;justify-content:space-between;gap:12px;flex-wrap:wrap"><span class="h">Quality</span><span class="note">{{ single.qNow }}</span></div>
          <QualityPanel :items="[single.it]" mode="row" columns/>
        </div>
        <div class="sec"><SubsPanel :items="[single.it]" variant="inline"/></div>
        <div class="sec" style="flex-direction:row;align-items:center;gap:14px">
          <span class="thumb" :style="{width: single.it.choice.kind==='mp3' ? '56px' : '100px', height:'56px', display:'block', opacity: single.it.choice.artwork ? 1 : .35, background: swatchFor(single.it.id)}"><img :src="single.it.thumbnail" alt="" onerror="this.style.display='none'"></span>
          <span style="flex:1;min-width:0;display:flex;flex-direction:column"><span class="h">Artwork &amp; tags</span><span class="note">{{ single.artNote }}</span></span>
          <button class="switch" :class="{on: single.it.choice.artwork}" role="switch" :aria-checked="single.it.choice.artwork" aria-label="Embed artwork and tags" @click="patchOne(single.it.id, {artwork: !single.it.choice.artwork})"><span class="knob"></span></button>
        </div>
      </div>
      <div style="position:sticky;bottom:0;margin-top:auto;padding:14px 18px;border-top:1px solid var(--border);background:var(--surface);border-radius:0 0 14px 14px;display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap">
        <div style="min-width:0;flex:1">
          <div style="font-weight:600">{{ single.summary }}</div>
          <div class="note mono ellipsis">{{ single.sizeText }}</div>
        </div>
        <button v-if="single.j.st==='idle'" class="btn btn-primary lg" @click="download([single.it.id])"><Icon name="download" sw="2.3"/><span>Download</span></button>
        <div v-else-if="single.j.st==='queued' || single.j.st==='active'" style="display:flex;align-items:center;gap:10px;min-width:260px">
          <div style="flex:1;display:flex;flex-direction:column;gap:4px">
            <span class="note mono" style="color:var(--text)">{{ single.busyLine }}</span>
            <div class="progress" :class="{busy: single.j.indeterminate}" role="progressbar" :aria-valuenow="single.j.pct" aria-valuemin="0" aria-valuemax="100" aria-label="Download progress"><div :style="{width: (single.j.indeterminate ? 100 : single.j.pct) + '%'}"></div></div>
          </div>
          <button class="btn" @click="cancel(single.j.job)">Cancel</button>
        </div>
        <div v-else-if="single.j.st==='failed'" style="display:flex;align-items:center;gap:10px;max-width:420px">
          <span style="color:var(--danger);font-size:.929rem">{{ single.j.job.error || 'The download failed.' }}</span>
          <button class="btn" @click="download([single.it.id])">Try again</button>
        </div>
        <div v-else style="display:flex;align-items:center;gap:10px">
          <span style="display:inline-flex;align-items:center;gap:6px;color:var(--success);font-weight:600" :title="(single.j.job.files || [])[0]"><Icon name="check" sw="2.6"/>{{ single.j.skipped ? 'Already saved' : 'Saved' }}</span>
          <button class="btn" @click="download([single.it.id])">Download again</button>
        </div>
      </div>
    </template>

    <template v-if="b">
      <div style="padding:16px 18px;border-bottom:1px solid var(--border);display:flex;align-items:center;gap:14px;flex-wrap:wrap">
        <div style="display:flex;padding-right:14px">
          <span v-for="it in b.thumbs" :key="it.id" class="thumb" :style="{width:'44px',height:'44px',marginRight:'-14px',border:'2px solid var(--surface)',display:'block',background: swatchFor(it.id)}"><img :src="it.thumbnail" alt="" onerror="this.style.display='none'"></span>
        </div>
        <div style="flex:1;min-width:200px">
          <div style="font-weight:600;font-size:1.214rem">Editing {{ b.count }} videos</div>
          <div class="note">Every change here applies to all of the ticked videos.</div>
        </div>
        <button class="btn sm" @click="clearSel">Edit one at a time</button>
      </div>
      <div style="padding:0 18px 16px;display:flex;flex-direction:column;gap:18px">
        <div class="sec" style="border-top:0"><span class="h">Quality</span><QualityPanel :items="selRows" mode="batch" columns/></div>
        <div class="sec"><SubsPanel :items="selRows" variant="inline"/></div>
        <div class="sec" style="flex-direction:row;align-items:center;gap:14px">
          <span style="flex:1;min-width:0;display:flex;flex-direction:column"><span class="h">Artwork &amp; tags</span><span class="note">Cover art plus title, channel and date tags on every file.</span></span>
          <button class="switch" :class="{on: b.allArt}" role="switch" :aria-checked="b.allArt" aria-label="Embed artwork and tags" @click="toggleBatchArt"><span class="knob"></span></button>
        </div>
        <div class="sec"><span class="note">Trimming works one video at a time. Click a single video in the list to cut it.</span></div>
      </div>
      <div style="position:sticky;bottom:0;margin-top:auto;padding:14px 18px;border-top:1px solid var(--border);background:var(--surface);border-radius:0 0 14px 14px;display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap">
        <div style="min-width:0"><div style="font-weight:600">{{ b.summary }}</div><div class="note mono">{{ b.sizeText }}</div></div>
        <button class="btn btn-primary lg" @click="download(selRows.map(it => it.id))"><Icon name="download" sw="2.3"/><span>Download {{ b.count }}</span></button>
      </div>
    </template>
  </section>
</div>`,
};
