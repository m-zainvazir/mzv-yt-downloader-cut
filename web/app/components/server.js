// Server version only (PLAN §18, C4 picks: option A everywhere except Settings, which uses B · tabs).
// The desktop app never shows any of this: its header, Settings and Downloads stay as they were.
import { computed, ref, watch, nextTick } from '../../vendor/vue.esm-browser.prod.js';
import { Icon } from './icon.js';
import { PALETTES } from './shell.js';
import { state, view, setSetting, toast, setNotify, notifyOn, logOut, openSettings, fetchLinks } from '../store.js';
import { api } from '../api.js';
import { fileBase, fmtSize } from '../format.js';

const BUNDLED = ['Inter', 'Segoe UI', 'Roboto', 'Open Sans', 'Nunito', 'Source Sans 3'];

/** A password that is easy to read out: three groups of four, no look-alike characters. */
export function makePassword() {
  const abc = 'abcdefghjkmnpqrstuvwxyz23456789';
  const r = new Uint32Array(12);
  crypto.getRandomValues(r);
  const c = Array.from(r, (x) => abc[x % abc.length]).join('');
  return `${c.slice(0, 4)}-${c.slice(4, 8)}-${c.slice(8)}`;
}

// ---------------------------------------------------------------- header: your name opens a menu (option A)

export const AccountMenu = {
  components: { Icon },
  setup() {
    const open = ref(false);
    const me = computed(() => state.me || {});
    const initial = computed(() => (me.value.name || '?').slice(0, 1).toUpperCase());
    const accounts = computed(() => me.value.auth === 'accounts');
    return {
      open, me, initial, accounts,
      toggle: () => { open.value = !open.value; },
      close: () => { open.value = false; },
      changePw: () => { open.value = false; state.ui.pwOpen = true; },
      logOut: () => { open.value = false; logOut(); },
    };
  },
  template: `
<div v-if="me.auth && me.auth !== 'local'" style="position:relative">
  <button class="btn" @click="toggle" aria-haspopup="menu" :aria-expanded="open" style="padding:0 10px 0 4px">
    <span class="avatar">{{ initial }}</span><span>{{ me.name }}</span><Icon name="chevron" :size="12" sw="2.6"/>
  </button>
  <template v-if="open">
    <button class="overlay" style="z-index:44;background:transparent" aria-label="Close menu" @click="close"></button>
    <div class="card menu" role="menu" @keydown.esc="close">
      <div style="padding:8px 10px 10px;display:flex;flex-direction:column;gap:2px;border-bottom:1px solid var(--border);margin-bottom:4px">
        <span class="note">Logged in as</span>
        <span style="display:flex;align-items:center;gap:8px"><span style="font-weight:600">{{ me.name }}</span>
          <span v-if="me.admin" class="tag accent">Admin</span></span>
      </div>
      <button v-if="accounts" class="opt" role="menuitem" @click="changePw"><Icon name="key" :size="15"/><span>Change password…</span></button>
      <button v-if="accounts" class="opt" role="menuitem" @click="logOut"><Icon name="logout" :size="15"/><span>Log out</span></button>
      <span v-if="!accounts" class="note" style="padding:6px 10px">You’re logged in through the app’s secure link.</span>
    </div>
  </template>
</div>`,
};

// ---------------------------------------------------------------- change my password

export const PasswordDialog = {
  components: { Icon },
  setup() {
    const old = ref('');
    const fresh = ref('');
    const err = ref('');
    const done = ref(false);
    const busy = ref(false);
    const first = ref(null);
    watch(() => state.ui.pwOpen, async (o) => {
      if (!o) return;
      old.value = fresh.value = err.value = '';
      done.value = false;
      await nextTick();
      if (first.value) first.value.focus();
    });
    async function save() {
      err.value = '';
      if (fresh.value.length < 8) { err.value = 'The new password needs at least 8 characters.'; return; }
      busy.value = true;
      try {
        await api('/me/password', { method: 'POST', body: { old: old.value, new: fresh.value } });
        done.value = true;
      } catch (e) { err.value = e.message; }
      busy.value = false;
    }
    return { state, old, fresh, err, done, busy, first, save, close: () => { state.ui.pwOpen = false; } };
  },
  template: `
<div v-if="state.ui.pwOpen" style="position:fixed;inset:0;z-index:70;display:flex;align-items:flex-start;justify-content:center;padding:80px 16px">
  <button class="overlay" style="background:rgba(8,8,14,.5)" aria-label="Close" @click="close"></button>
  <form class="card" role="dialog" aria-modal="true" aria-label="Change password" @submit.prevent="save" @keydown.esc="close"
    style="position:relative;width:100%;max-width:420px;padding:20px;display:flex;flex-direction:column;gap:12px;box-shadow:var(--shadow-lg)">
    <div class="srow"><span style="font-weight:700;font-size:1.214rem">Change password</span>
      <button type="button" class="icon-btn sm" @click="close" aria-label="Close"><Icon name="x" :size="14" sw="2.4"/></button></div>
    <template v-if="done">
      <div class="box" role="status" style="display:flex;gap:8px;align-items:center"><span class="dot"></span>Password changed. Your other devices have been logged out.</div>
      <div style="display:flex;justify-content:flex-end"><button type="button" class="btn btn-primary" @click="close">Done</button></div>
    </template>
    <template v-else>
      <label class="lbl" for="pw-old">Current password</label>
      <input id="pw-old" ref="first" v-model="old" class="field" type="password" autocomplete="current-password" style="height:40px">
      <label class="lbl" for="pw-new">New password</label>
      <input id="pw-new" v-model="fresh" class="field" type="password" autocomplete="new-password" style="height:40px">
      <span class="note">At least 8 characters. You stay logged in here; your other devices are logged out.</span>
      <div v-if="err" class="err" role="alert">{{ err }}</div>
      <div style="display:flex;justify-content:flex-end;gap:8px">
        <button type="button" class="btn" @click="close">Cancel</button>
        <button class="btn btn-primary" :disabled="busy || !old || !fresh">Change password</button>
      </div>
    </template>
  </form>
</div>`,
};

// ---------------------------------------------------------------- YouTube is blocking this server (option A: banner)

export const YouTubeBanner = {
  components: { Icon },
  setup() {
    const show = computed(() => view.server.value && state.youtube && state.youtube.blocked);
    const admin = computed(() => !!(state.me && state.me.admin));
    const rate = computed(() => state.youtube && state.youtube.reason === 'rate');
    return { show, admin, rate, retry: () => fetchLinks(), settings: () => openSettings('server'), state };
  },
  template: `
<div v-if="show" class="badbox" role="alert">
  <Icon name="shield" :size="22" style="flex:0 0 auto;color:var(--danger);margin-top:1px"/>
  <div style="flex:1;display:flex;flex-direction:column;gap:6px">
    <span style="font-weight:700;font-size:1.071rem">{{ rate ? 'YouTube is limiting this server right now' : 'YouTube is blocking this server right now' }}</span>
    <span v-if="rate" style="font-size:.929rem">YouTube says the server sent too many requests, so links can’t be fetched and downloads may fail. It isn’t your link. This usually clears within an hour.</span>
    <span v-else style="font-size:.929rem">YouTube asked the server to prove it isn’t a bot, so links can’t be fetched and downloads may fail. It isn’t your link. This often clears within an hour or two.</span>
    <span v-if="admin" class="note" style="color:var(--text)"><b>For you as admin:</b> uploading cookies from a spare account (Settings → Server) usually fixes it. If it keeps happening, the setup guide shows how to send YouTube traffic through another connection.</span>
    <span v-else class="note" style="color:var(--text)">If it lasts all day, tell the person who runs this server.</span>
    <span style="display:flex;gap:8px;margin-top:2px;flex-wrap:wrap">
      <button class="btn sm" @click="retry" :disabled="!state.ui.input.trim()">Try again</button>
      <button v-if="admin" class="btn sm" @click="settings">Open Settings → Server</button>
    </span>
  </div>
</div>`,
};

// ---------------------------------------------------------------- Settings on a server (option B: tabs)

const People = {
  components: { Icon },
  setup() {
    const list = ref([]);
    const loaded = ref(false);
    const mode = ref({}); // id -> 'confirm' | 'reset'
    const resetPw = ref('');
    const msg = ref({ text: '', ok: true });
    const form = ref({ name: '', password: '', admin: false });
    const header = computed(() => state.me && state.me.auth === 'header');
    async function load() {
      try { list.value = (await api('/users')).users; loaded.value = true; } catch (e) { toast(e.message, 'error'); }
    }
    load();
    const say = (text, ok = true) => { msg.value = { text, ok }; };
    async function patch(u, body, text) {
      try { await api(`/users/${encodeURIComponent(u.id)}`, { method: 'PATCH', body }); say(text); mode.value = {}; load(); } catch (e) { say(e.message, false); }
    }
    async function remove(u) {
      try { await api(`/users/${encodeURIComponent(u.id)}`, { method: 'DELETE' }); say(`${u.name} was removed.`); mode.value = {}; load(); } catch (e) { say(e.message, false); }
    }
    async function add() {
      const body = { name: form.value.name.trim(), admin: form.value.admin };
      if (!header.value) body.password = form.value.password;
      try {
        const u = (await api('/users', { method: 'POST', body })).user;
        say(header.value ? `Added ${u.name}. They can open the app through the secure link now.`
          : `Added ${u.name}. Send them the address, their name and the password.`);
        form.value = { name: '', password: '', admin: false };
        load();
      } catch (e) { say(e.message, false); }
    }
    return {
      state, list, loaded, mode, resetPw, msg, form, header, add, remove,
      isYou: (u) => state.me && u.id === state.me.id,
      ask: (u, m) => { mode.value = { [u.id]: m }; if (m === 'reset') resetPw.value = makePassword(); },
      cancel: () => { mode.value = {}; },
      toggle: (u) => patch(u, { disabled: !u.disabled }, u.disabled ? `${u.name} can log in again.` : `${u.name} is logged out and can’t log in. Their things are kept.`),
      saveReset: (u) => (resetPw.value.length < 8 ? say('The password needs at least 8 characters.', false)
        : patch(u, { password: resetPw.value }, `New password saved for ${u.name}. Tell them yourself; they’re logged out everywhere until they use it.`)),
      makeOne: () => { form.value.password = makePassword(); },
    };
  },
  template: `
<div style="display:flex;flex-direction:column;gap:12px">
  <span class="note">Everyone has their own list, settings and history. Nobody sees anyone else’s.</span>
  <div v-if="loaded" style="display:flex;flex-direction:column;border:1px solid var(--border);border-radius:10px">
    <div v-for="(u, i) in list" :key="u.id" :style="{display:'flex',flexDirection:'column',gap:'8px',padding:'10px 12px',borderTop: i ? '1px solid var(--border)' : '0'}">
      <div class="srow" style="flex-wrap:wrap">
        <span style="display:flex;align-items:center;gap:10px;min-width:0">
          <span class="avatar">{{ u.name.slice(0,1).toUpperCase() }}</span>
          <span style="font-weight:600" class="ellipsis">{{ u.name }}</span>
          <span v-if="isYou(u)" class="tag">You</span>
          <span v-if="u.admin" class="tag accent">Admin</span>
          <span v-if="u.disabled" class="tag warn">Can’t log in</span>
        </span>
        <span v-if="!mode[u.id]" style="display:flex;gap:6px;flex-wrap:wrap">
          <button v-if="!header" class="btn sm" @click="ask(u,'reset')">New password…</button>
          <template v-if="!isYou(u)">
            <button class="btn sm" @click="toggle(u)">{{ u.disabled ? 'Let log in' : 'Stop log-in' }}</button>
            <button class="btn sm" style="color:var(--danger)" @click="ask(u,'confirm')">Remove</button>
          </template>
        </span>
      </div>
      <div v-if="mode[u.id]==='confirm'" class="badbox" role="alertdialog" :aria-label="'Remove ' + u.name" style="align-items:center;flex-wrap:wrap">
        <span style="flex:1 1 240px;font-size:.929rem">Remove <b>{{ u.name }}</b>? Their list, settings, history and waiting files are deleted. This can’t be undone.</span>
        <span style="display:flex;gap:6px"><button class="btn sm" @click="cancel">Cancel</button>
          <button class="btn sm" style="background:var(--danger);border-color:var(--danger);color:#fff" @click="remove(u)">Remove</button></span>
      </div>
      <div v-if="mode[u.id]==='reset'" class="box" style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">
        <label class="lbl" :for="'rp-' + u.id">New password for {{ u.name }}</label>
        <input :id="'rp-' + u.id" v-model="resetPw" class="field mono" autocomplete="new-password" style="flex:1 1 160px;height:32px">
        <button class="btn sm" @click="cancel">Cancel</button>
        <button class="btn sm btn-primary" @click="saveReset(u)">Save</button>
      </div>
    </div>
  </div>
  <div v-else class="skel" style="height:120px"></div>

  <form @submit.prevent="add" style="display:flex;flex-direction:column;gap:8px;padding:12px;border:1px dashed var(--border-strong);border-radius:10px">
    <span style="font-weight:600;font-size:.929rem">Add a person</span>
    <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:flex-end">
      <span style="display:flex;flex-direction:column;gap:4px;flex:1 1 140px"><label class="lbl" for="np-n">{{ header ? 'Their sign-in email' : 'Username' }}</label>
        <input id="np-n" v-model="form.name" class="field" autocomplete="off" autocapitalize="none" spellcheck="false" :placeholder="header ? 'name@example.com' : 'e.g. sara'"></span>
      <span v-if="!header" style="display:flex;flex-direction:column;gap:4px;flex:1 1 200px"><label class="lbl" for="np-p">Password</label>
        <span style="display:flex;gap:6px"><input id="np-p" v-model="form.password" class="field mono" autocomplete="new-password" style="flex:1;min-width:0">
          <button type="button" class="btn" @click="makeOne">Make one</button></span></span>
      <label style="display:inline-flex;align-items:center;gap:6px;height:36px;font-size:.929rem"><input type="checkbox" v-model="form.admin">Admin</label>
      <button class="btn btn-primary" :disabled="!form.name.trim()">Add</button>
    </div>
    <div v-if="msg.text" :class="msg.ok ? 'note' : 'err'" role="status">{{ msg.text }}</div>
    <span class="note">{{ header ? 'They log in through the secure link with that email; no password here.' : 'Give them the name and password yourself. They can change the password after logging in.' }}</span>
  </form>
</div>`,
};

export const ServerSettings = {
  components: { Icon, People },
  setup() {
    const s = computed(() => state.settings || {});
    const admin = computed(() => !!(state.me && state.me.admin));
    const tab = computed(() => (admin.value ? state.ui.settingsTab : 'me'));
    const engine = ref(null);
    async function loadEngine() { try { engine.value = await api('/engine'); } catch { engine.value = null; } }
    watch(() => state.ui.settingsOpen, (o) => { if (o) loadEngine(); });
    const srv = computed(() => (engine.value && engine.value.server) || null);
    const keepHours = computed(() => (state.deploy && state.deploy.keep_hours) || 24);
    const used = computed(() => {
      if (!srv.value) return null;
      const limit = srv.value.disk_limit_gb * 1e9;
      return { text: `${srv.value.waiting_bytes ? fmtSize(srv.value.waiting_bytes) : '0 MB'} of ${srv.value.disk_limit_gb} GB`, pct: Math.min(100, (srv.value.waiting_bytes / limit) * 100) };
    });
    const cookiesWhen = computed(() => {
      const t = srv.value && srv.value.cookies_uploaded;
      return t ? new Date(t * 1000).toLocaleString(undefined, { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '';
    });
    const fileInput = ref(null);
    async function onCookies(e) {
      const f = e.target.files && e.target.files[0];
      e.target.value = '';
      if (!f) return;
      if (f.size > 2e6) { toast('That file is too big for a cookies.txt.', 'error'); return; }
      try {
        await api('/cookies', { method: 'POST', body: { text: await f.text() } });
        toast('Cookies saved. Every download now uses them.');
        loadEngine();
      } catch (err) { toast(err.message, 'error'); }
    }
    async function removeCookies() {
      try { await api('/cookies', { method: 'DELETE' }); toast('Cookies removed.'); loadEngine(); } catch (err) { toast(err.message, 'error'); }
    }
    async function updateNow() {
      toast('Checking for a newer yt-dlp…');
      try { toast((await api('/engine/update', { method: 'POST', body: { pre: false } })).message); } catch (e) { toast(e.message, 'error'); }
    }
    const example = { title: 'Paper Planes — Acoustic Session (Live)', channel: 'Room 7 Sessions - Topic' };
    const existsNote = computed(() => ({
      number: fileBase(example) + ' (2).mp3',
      replace: 'The old file is replaced by the new one.',
      skip: 'The new download is skipped and marked “Already saved”.',
    })[s.value.if_exists]);
    const lyrAsNote = computed(() => ({
      lrc: `${fileBase(example)}.lrc, sent with the MP3. Music players load it by matching the name.`,
      mp3: 'The words are stored in the MP3’s lyrics tag, so phone players show them. No extra file.',
      both: 'A .lrc file with the MP3, and the words inside the MP3 too.',
    })[s.value.lyrics_as]);
    const me = computed(() => state.me || {});
    return {
      state, s, admin, tab, engine, srv, keepHours, used, cookiesWhen, fileInput, onCookies, removeCookies, updateNow,
      PALETTES, BUNDLED, fileBase, example, existsNote, lyrAsNote, me, notifyOn, setSetting,
      setTab: (t) => { state.ui.settingsTab = t; },
      toggleNotify: () => setNotify(!notifyOn.value),
      pickCookies: () => fileInput.value && fileInput.value.click(),
      changePw: () => { state.ui.pwOpen = true; },
      logOut, close: () => { state.ui.settingsOpen = false; },
    };
  },
  template: `
<div v-if="state.ui.settingsOpen && state.settings" style="position:fixed;inset:0;z-index:60;display:flex;align-items:flex-start;justify-content:center;padding:40px 16px;overflow-y:auto">
  <button class="overlay" style="background:rgba(8,8,14,.5)" aria-label="Close settings" @click="close"></button>
  <div class="card" role="dialog" aria-modal="true" aria-label="Settings" style="position:relative;width:100%;max-width:640px;padding:20px;display:flex;flex-direction:column;gap:18px;box-shadow:var(--shadow-lg)">
    <div class="srow"><span style="font-weight:700;font-size:1.214rem">Settings</span>
      <button class="icon-btn sm" @click="close" aria-label="Close settings"><Icon name="x" :size="14" sw="2.4"/></button></div>

    <div v-if="admin" role="tablist" aria-label="Settings sections" class="segbar" style="grid-template-columns:repeat(3,minmax(0,1fr))">
      <button role="tab" class="seg" :class="{on: tab==='me'}" :aria-selected="tab==='me'" @click="setTab('me')">For me</button>
      <button role="tab" class="seg" :class="{on: tab==='server'}" :aria-selected="tab==='server'" @click="setTab('server')">Server</button>
      <button role="tab" class="seg" :class="{on: tab==='people'}" :aria-selected="tab==='people'" @click="setTab('people')">People</button>
    </div>

    <template v-if="tab==='me'">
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
            <button class="seg" :class="{on: s.theme==='system'}" @click="setSetting({theme:'system'})">System</button></div></div>
        <div class="srow"><label for="mzv-font-s" class="note" style="color:var(--text)">Font</label>
          <select id="mzv-font-s" class="field" :value="BUNDLED.includes(s.font) ? s.font : 'Inter'" @change="setSetting({font: $event.target.value})" style="height:34px;width:260px">
            <option v-for="f in BUNDLED" :key="f" :value="f">{{ f }}{{ f==='Inter' ? ' (default)' : '' }}</option></select></div>
        <div class="srow"><span class="note" style="color:var(--text)">Text size</span>
          <div class="segbar" style="grid-template-columns:repeat(3,minmax(0,1fr));width:260px">
            <button class="seg" :class="{on: s.text_size==='small'}" @click="setSetting({text_size:'small'})">Small</button>
            <button class="seg" :class="{on: s.text_size==='normal'}" @click="setSetting({text_size:'normal'})">Normal</button>
            <button class="seg" :class="{on: s.text_size==='large'}" @click="setSetting({text_size:'large'})">Large</button></div></div>
      </div>

      <div class="sec">
        <span class="h">Where finished files go</span>
        <div class="box" style="display:flex;gap:12px;align-items:flex-start">
          <Icon name="download" :size="20" style="flex:0 0 auto;margin-top:1px;color:var(--accent-text)"/>
          <span style="display:flex;flex-direction:column;gap:2px"><span style="font-weight:600">To this browser’s download folder</span>
            <span class="note">Each file comes to this browser as it finishes. Keep this tab open while downloads run; anything that finishes while it’s closed waits in Downloads for {{ keepHours }} hours.</span></span>
        </div>
        <div class="srow">
          <span style="display:flex;flex-direction:column"><span style="font-weight:600;font-size:.929rem">New playlists get their own folder</span>
            <span class="note">Not on the server: a browser saves single files, not folders.</span></span>
          <button class="switch" role="switch" aria-checked="false" aria-label="New playlists get their own folder" disabled><span class="knob"></span></button>
        </div>
      </div>

      <div class="sec">
        <span class="h">File names</span>
        <div class="field mono ellipsis" style="display:flex;align-items:center;font-size:.857rem">{{ fileBase(example) }}.mp3</div>
        <div class="note">Trimmed clips keep the same name (no times added). “ - Topic” is dropped from music channel names.</div>
        <div class="srow"><span class="note" style="color:var(--text)">If a file with that name already exists</span>
          <div class="segbar" style="grid-template-columns:repeat(3,minmax(0,1fr));width:260px">
            <button class="seg" :class="{on: s.if_exists==='number'}" @click="setSetting({if_exists:'number'})">Add (2)</button>
            <button class="seg" :class="{on: s.if_exists==='replace'}" @click="setSetting({if_exists:'replace'})">Replace</button>
            <button class="seg" :class="{on: s.if_exists==='skip'}" @click="setSetting({if_exists:'skip'})">Skip</button></div></div>
        <div class="note mono" style="font-size:.821rem">{{ existsNote }}</div>
      </div>

      <div class="sec">
        <div class="srow">
          <span style="display:flex;flex-direction:column"><span style="font-weight:600;font-size:.929rem">Save lyrics as</span><span class="note">For MP3s whose Lyrics switch is on.</span></span>
          <div class="segbar" style="grid-template-columns:repeat(3,minmax(0,1fr));width:290px;flex:0 0 auto">
            <button class="seg" :class="{on: s.lyrics_as==='lrc'}" @click="setSetting({lyrics_as:'lrc'})">.lrc file</button>
            <button class="seg" :class="{on: s.lyrics_as==='mp3'}" @click="setSetting({lyrics_as:'mp3'})">Inside MP3</button>
            <button class="seg" :class="{on: s.lyrics_as==='both'}" @click="setSetting({lyrics_as:'both'})">Both</button></div>
        </div>
        <div class="note" style="margin-top:-6px">{{ lyrAsNote }}</div>
        <div class="srow">
          <span style="display:flex;flex-direction:column"><span style="font-weight:600;font-size:.929rem">Browser notification when a batch finishes</span>
            <span class="note">{{ state.ui.notifyPerm === 'denied' ? 'Blocked by this browser. Allow notifications in the site settings first.' : 'Works while this tab is open, even in the background. Your browser asks once.' }}</span></span>
          <button class="switch" :class="{on: notifyOn}" role="switch" :aria-checked="notifyOn" aria-label="Browser notification when a batch finishes" @click="toggleNotify"><span class="knob"></span></button></div>
        <div class="srow"><span class="note" style="color:var(--text);font-weight:600;font-size:.929rem">When the app opens</span>
          <div class="segbar" style="grid-template-columns:repeat(2,minmax(0,1fr));width:240px">
            <button class="seg" :class="{on: s.on_open==='last'}" @click="setSetting({on_open:'last'})">Last list</button>
            <button class="seg" :class="{on: s.on_open==='blank'}" @click="setSetting({on_open:'blank'})">Blank</button></div></div>
      </div>

      <div class="sec">
        <span class="h">My account</span>
        <div class="srow" style="flex-wrap:wrap">
          <span style="display:flex;align-items:center;gap:10px"><span class="avatar">{{ (me.name || '?').slice(0,1).toUpperCase() }}</span>
            <span style="display:flex;flex-direction:column"><span style="font-weight:600">{{ me.name }}</span><span class="note">{{ me.admin ? 'Admin' : 'Member' }}</span></span></span>
          <span v-if="me.auth==='accounts'" style="display:flex;gap:8px"><button class="btn sm" @click="changePw">Change password…</button><button class="btn sm" @click="logOut">Log out</button></span>
        </div>
      </div>
    </template>

    <template v-if="tab==='server'">
      <div style="display:flex;flex-direction:column;gap:12px">
        <div class="srow"><span class="h">Server</span><span class="tag accent">Applies to everyone</span></div>
        <div class="srow">
          <span style="display:flex;flex-direction:column"><span style="font-weight:600;font-size:.929rem">Downloads at once</span><span class="note">Shared by everyone. 1 is gentlest on YouTube.</span></span>
          <div class="segbar" style="grid-template-columns:repeat(4,minmax(0,1fr));width:180px">
            <button v-for="n in [1,2,3,4]" :key="n" class="seg" :class="{on: s.parallel===n}" @click="setSetting({parallel:n})">{{ n }}</button></div></div>
        <div class="srow">
          <span style="display:flex;flex-direction:column"><span style="font-weight:600;font-size:.929rem">Update the engine automatically</span><span class="note">Gets the newest yt-dlp each time the engine starts.</span></span>
          <span style="display:flex;align-items:center;gap:10px"><button class="btn sm" @click="updateNow">Update now</button>
            <button class="switch" :class="{on: s.auto_update}" role="switch" :aria-checked="s.auto_update" aria-label="Update the engine automatically" @click="setSetting({auto_update: !s.auto_update})"><span class="knob"></span></button></span></div>
        <div v-if="engine" class="note mono" style="font-size:.786rem">yt-dlp {{ engine.yt_dlp }} · FFmpeg {{ engine.ffmpeg || 'not found' }} · JavaScript runtime {{ engine.node || 'not found' }}<span v-if="srv && srv.yt_dlp_saved && srv.yt_dlp_saved !== engine.yt_dlp"> · yt-dlp {{ srv.yt_dlp_saved }} is saved and used after the next restart</span></div>

        <div class="srow">
          <span style="display:flex;flex-direction:column;min-width:0"><span style="font-weight:600;font-size:.929rem">YouTube cookies (optional)</span>
            <span class="note">Only if YouTube keeps blocking the server. Used for everyone’s downloads.</span>
            <span v-if="cookiesWhen" class="note mono" style="font-size:.786rem">cookies.txt · uploaded {{ cookiesWhen }}</span></span>
          <span style="display:flex;gap:6px;flex:0 0 auto">
            <input ref="fileInput" type="file" accept=".txt,text/plain" style="display:none" @change="onCookies" aria-label="Choose a cookies.txt file">
            <button class="btn sm" @click="pickCookies"><Icon name="upload" :size="14"/><span>{{ cookiesWhen ? 'Replace…' : 'Upload cookies.txt…' }}</span></button>
            <button v-if="cookiesWhen" class="btn sm" @click="removeCookies">Remove</button></span>
        </div>
        <div class="warnbox"><Icon name="warn" :size="18" style="flex:0 0 auto;color:var(--warn);margin-top:1px"/>
          <span><b>Use a spare Google account, never your main one.</b> YouTube can block an account whose cookies are used from a server.</span></div>

        <div v-if="used" style="display:flex;flex-direction:column;gap:6px">
          <div class="srow"><span style="font-weight:600;font-size:.929rem">Files waiting on the server</span><span class="note">{{ used.text }}</span></div>
          <div class="bar" aria-hidden="true"><span :style="{width: used.pct + '%'}"></span></div>
          <span class="note">Each file is deleted {{ keepHours }} hours after it finishes. When the limit is reached, files people have already saved go first; if that isn’t enough, new downloads wait for space.</span>
        </div>
        <div v-if="srv" class="srow">
          <span style="display:flex;flex-direction:column"><span style="font-weight:600;font-size:.929rem">Connection to YouTube</span><span class="note">Set in the server’s setup file, not here.</span></span>
          <span class="tag" :class="state.youtube.blocked ? 'warn' : 'ok'">{{ srv.connection === 'proxy' ? 'Through a proxy' : 'Direct' }} · {{ state.youtube.blocked ? (state.youtube.reason === 'rate' ? 'limited right now' : 'blocked right now') : 'working' }}</span>
        </div>
        <div v-if="srv && srv.pot" class="srow">
          <span style="display:flex;flex-direction:column"><span style="font-weight:600;font-size:.929rem">PO-token helper</span><span class="note">Makes the server look more like a real browser to YouTube. Set in the setup file.</span></span>
          <span class="tag" :class="srv.pot.plugin && srv.pot.reachable ? 'ok' : 'warn'">{{ !srv.pot.plugin ? 'Plugin missing' : srv.pot.reachable ? 'Answering' + (srv.pot.version ? ' · ' + srv.pot.version : '') : 'Not answering' }}</span>
        </div>
      </div>
    </template>

    <template v-if="tab==='people'">
      <div style="display:flex;flex-direction:column;gap:12px">
        <div class="srow"><span class="h">People</span><span class="tag accent">Admin only</span></div>
        <People/>
      </div>
    </template>

    <div style="display:flex;justify-content:flex-end"><button class="btn btn-primary" @click="close">Done</button></div>
  </div>
</div>`,
};
