# CLAUDE.md — MZV YT Downloader

## Rules for working in this project
- **Keep every file inside this folder** (`D:\Projects\My\YT_Downloader_Cut_Convert`). Don't write to C:, AppData, the temp scratchpad, or Claude Code's memory folder. Notes go in this file or in PLAN.md.
- **Building started** on 6 Nov 2026 (user said "go"); M0–M10 are done. Work milestone by milestone (PLAN.md §16), commit after each. New UI-heavy ideas still get shown visually first.
- **Cloud deployment (approved 3 Dec 2026):** milestones **C1–C8 in PLAN.md §18** (Oracle Always Free + Docker + Caddy + DuckDNS, accounts log-in). Everything that differs between hosting options is a `MZV_*` setting (profile, auth, delivery, YouTube proxy); **desktop mode must keep working unchanged**, and its tests must stay green at every step. The repo is public: no secrets (DuckDNS token, passwords, cookies) in git.
- **Git:** commits use **zainvazir1@gmail.com** (repo-local `git config user.email`; the user asked for this address). Don't change global git settings. **GitHub:** `origin` = https://github.com/m-zainvazir/mzv-yt-downloader-cut (**public**, set up 3 Dec 2026); push `main` when the user asks. `data\` is git-ignored and must never be pushed.
- **Tests write only inside `data\`** (pytest `--basetemp=data/pytest-tmp`, `MZV_DATA_DIR`, Playwright profile/TEMP in `data\ui-run`). Never let a test download into the real `D:\Downloads\YouTube`.
- **Show UI options visually before building UI-heavy features**, and wait for a pick. The first option follows the user's spec exactly; others can improvise, and every change from their spec must be listed and explained.
- Ask about anything unclear, even minor things; give a recommended answer with each question.

## Project summary (full details in PLAN.md)
- **Name:** "MZV YT Downloader" (may change; keep it in one constant).
- **What:** personal YouTube downloader with MP4 in every quality, MP3, trim (HH:MM:SS), subtitles, lyrics, artwork, history, and light/dark themes.
- **Stack:** Python 3.12 + FastAPI engine + yt-dlp (as a library) + FFmpeg. The UI is a local web app in a **normal Chrome tab**; Settings → "Open the app in" can pick another browser (Chrome stays the default). Launch: desktop shortcut now, packaged .exe later.
- **Layouts:** **Table** and **Studio** in one app, switched in the header. Table opens first. Option 1 is dropped. **Blue/Violet/Teal** colours are selectable in both layouts.
- **Quality list:** one grouped list. MP4 first (1080p 60fps … 144p, greyed when a video lacks one; 1440p/4K only when available), then MP3 320/256/192/160/128/96/64 (CBR, no VBR).
- **Look:** Violet first; one font (Inter). Settings: 6 bundled fonts or any installed Windows font, text size Small/Normal/Large, "When the app opens": Last list (default) or Blank.
- **Where files go:** B "My folder" by default (`D:\Downloads\YouTube`); A (through Chrome) and C (ask each time) kept as Settings choices. One folder for MP3 and MP4. Playlist folder **off** by default; "Own folder" switch above the list in both layouts, plus a Settings default; greyed with A.
- **App data:** everything the app makes stays inside this folder (`data\`, `.venv\`). Outside: the desktop shortcut, and **FFmpeg, installed system-wide via winget** (Gyan.FFmpeg 9.0.2, default location, on PATH) at the user's request. Python 3.12, Node 24 and Git are the PC's existing installs, used as is; never reinstall them.
- **Fetching:** starts automatically on paste (typing doesn't); each fetch **replaces** the list; a Clear button empties the links box.
- **Channel links:** newest **15** first, then **"Load 50 more"**; Videos / Shorts / Live choice on the channel link (Videos default).
- **Defaults:**
  - MP3 128 kbps CBR.
  - Precise cut for MP4.
  - Artwork on (MP3 covers cropped to a square; MP4 keeps 16:9).
  - 2 downloads at once.
- **Subtitles:**
  - "Download now" saves only the subtitle files; if the video is trimmed, only the trimmed part, re-timed.
  - Several languages at once.
  - "Embed" puts them inside the MP4 only.
- **Subtitles with the video:** Off / Embed / Burn in.
- **MP3 lyrics:** the `.lrc` toggle is off by default. It is greyed out where the per-video check finds no lyrics. Source: YouTube subtitles only, uploaded or auto-generated (auto ones labelled; "[Music]"-only counts as none). **No LRCLIB.** Settings → "Save lyrics as": .lrc file (default) / Inside the MP3 / Both; the row switch is a plain Lyrics on/off.
- **Files:** named `Title - Channel.ext`; add "(2)" when a name already exists. No clip times, " - Topic" removed, no playlist numbering.
- **Behaviour:**
  - Downloads keep going when the tab closes.
  - A Windows notification shows when a batch finishes.
  - History is kept until cleared.
  - Use local git.
- **Target PC:** Windows 11, i7-11850H, 32 GB RAM, RTX A2000 (NVENC), Python 3.12 + Node 24. No YouTube Premium.

## Where things are
- `PLAN.md`: the full plan, decisions, milestones (M0–M12), build status and measurements at the top, and §17 (one open question: notification name). The mockup (version 12) matches every decision up to 6 Nov 2026.
- `engine/`: Python engine (FastAPI). `server.py` routes, `listing.py` the list, `jobs.py` downloads, `pipeline.py` post-processing, `youtube.py` yt-dlp, `demo.py` offline demo backend (`MZV_DEMO=1`).
- `web/`: Vue 3 front end, no build step (`web/vendor` holds Vue and fonts). `app/store.js` is the shared brain; `views/table.js`, `views/studio.js` the two layouts.
- `launcher.pyw` (desktop shortcut target), `scripts/` (icon, shortcut, `ui_smoke.py`), `tests/`.
- `deploy/`: the server package (C7): `Dockerfile`, `compose.yaml`, `Caddyfile`, `.env.example`, `README.md` (step-by-step guide), `compose.test.yaml` (local test). `scripts/docker_smoke.py` tests it on Docker Desktop as project `mzv-test`. Build with the separate builder: `docker buildx build --builder mzv-builder --load -t mzv-yt-downloader:local -f deploy/Dockerfile .` (create it with `docker buildx create --name mzv-builder --driver docker-container`). Docker here also runs the user's other projects (leadgen, n8n): **never use global `docker system/builder/image prune`**; remove only `mzv-*` things.
- Run tests: `.venv\Scripts\python.exe -m pytest` (set `MZV_E2E=1` to include the Chrome run).
- `mockups/project/`: mockup sources. `App.dc.html` is the current combined board; `canvas.json` is the canvas layout; the three older option files are kept for reference.
- Published mockup: https://claude.ai/artifact/Hb3KgvywnMFMEws3aA5Xsr (also holds the C4 server-screen rows `Server-*.dc.html`, built by `mockups/server_boards.py`). To republish, use root `mockups`, file_path `mockups/project/canvas.json`, and files `["project/App.dc.html"]`.
