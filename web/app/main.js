// App root: header, links box, the chosen layout, and the shared overlays.
import { createApp, computed, watchEffect, onMounted } from '../vendor/vue.esm-browser.prod.js';
import { state, view, connect, closePop } from './store.js';
import { AppHeader, LinkBar, Toast, Banner } from './components/shell.js';
import { Popover, DownloadsDrawer, SettingsDialog } from './components/overlays.js';
import { ServerSettings, PasswordDialog, YouTubeBanner } from './components/server.js';
import { TableView } from './views/table.js';
import { StudioView } from './views/studio.js';

const App = {
  components: { AppHeader, LinkBar, Toast, Banner, Popover, DownloadsDrawer, SettingsDialog, ServerSettings, PasswordDialog, YouTubeBanner, TableView, StudioView },
  setup() {
    const rootStyle = computed(() => ({ '--font': state.settings ? `"${state.settings.font}"` : '"Inter"' }));
    watchEffect(() => {
      document.documentElement.dataset.size = state.settings ? state.settings.text_size : 'normal';
      document.documentElement.style.colorScheme = view.theme.value;
      // The log-in page reads this so it opens in the look this browser used last.
      if (state.settings) {
        try { localStorage.setItem('mzv.look', JSON.stringify({ theme: view.theme.value, palette: state.settings.palette })); } catch { /* private window */ }
      }
    });
    onMounted(() => {
      connect();
      window.addEventListener('keydown', (e) => {
        if (e.key !== 'Escape') return;
        if (state.ui.pop) closePop();
        else if (state.ui.pwOpen) state.ui.pwOpen = false;
        else if (state.ui.settingsOpen) state.ui.settingsOpen = false;
        else if (state.ui.drawerOpen) state.ui.drawerOpen = false;
      });
    });
    return { state, view, rootStyle };
  },
  template: `
<div class="app" :data-theme="view.theme.value" :data-palette="state.settings ? state.settings.palette : 'violet'" :style="rootStyle">
  <AppHeader/>
  <div class="page">
    <Banner/>
    <LinkBar/>
    <YouTubeBanner/>
    <template v-if="state.settings">
      <TableView v-if="view.layout.value==='table'"/>
      <StudioView v-else/>
    </template>
    <div v-else class="note" style="padding:48px;text-align:center">Connecting to the engine…</div>
  </div>
  <Popover/>
  <DownloadsDrawer/>
  <ServerSettings v-if="view.server.value"/>
  <SettingsDialog v-else/>
  <PasswordDialog/>
  <Toast/>
</div>`,
};

createApp(App).mount('#app');
