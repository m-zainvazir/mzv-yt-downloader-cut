# MZV YT Downloader — Project Plan

Status: **M0–M10 built** (6 Nov 2026). Next: **M11, your comparison session** (§15 item 4), then you pick a layout. M12 (packaged `.exe`) is for later. **Now (3 Dec 2026): cloud deployment, milestones C1–C8 in §18.**

| Milestone | What was built |
|---|---|
| M0 | `.venv` on the PC's Python 3.12, launcher, desktop shortcut, local git; FFmpeg via winget |
| M1 | Engine: links, playlist/channel listing (15, then 50), background details + lyrics check, choices, settings, live updates, demo backend |
| M2–M4 | Vue front end ported from the mockup: header, links box, Table and Studio, popovers, Settings, Downloads panel |
| M5 | Real downloads: queue, formats, MP3 CBR, Fast/Precise cuts (NVENC), subtitles embed/burn/Download now, lyrics (.lrc / inside MP3), artwork + tags, naming, save options A/B/C, Own folder |
| M6–M7 | Storyboard filmstrip, frame view when embedding is blocked, "Lyrics from" language pick |
| M8–M9 | History (SQLite), "Downloaded before", error states with Retry, yt-dlp auto-update + "Update now" (nightly fallback), self-restart, Windows notification, idle shutdown, cookies copy |
| M10 | 76 automated tests incl. a Chrome run of both layouts, all 3 colours, light and dark, downloads, a 315-video list |

How to run it: double-click **MZV YT Downloader** on the desktop. How to test: `.venv\Scripts\python.exe -m pytest` (add `MZV_E2E=1` for the Chrome run; screenshots go to `data\ui-shots`).

Measured with real YouTube (6 Nov 2026, this PC's connection ≈ 2 MB/s from YouTube):
- MP3 of a 3.5-min song: 13 s; a 37 s MP3 clip: 10 s.
- 37 s clip of a 1080p video: Fast 37 s, Precise 30 s (only the clip is fetched; the whole 84 MB video takes 40 s, so fetching only the clip wins, more so for long videos).
- Precise cuts, burn-in and "Convert to H.264" use NVENC at CQ 23 (a 37 s 1080p clip = 28 MB; CQ 19 was 44 MB with no visible gain).
- "Me at the zoo" cut 3–12 s → exactly 9.0 s, English + German tracks embedded, cover + tags; Rick Astley MP3 cut 0:43–1:20 → 37.0 s, square 720×720 cover, lyrics re-timed to the clip in the .lrc and inside the MP3.
- 315-video list in Chrome: "select all" 95 ms, "set 320 kbps for all" 223 ms.
- Engine restart (after an update) back on the same port in 1.5 s; idle exit after 2 min with no tab.

Implementation notes:
- yt-dlp's optional `curl_cffi` add-on is installed (YouTube asks for browser impersonation on some requests).
- The engine puts FFmpeg's folder on its own PATH at start-up (yt-dlp's cut downloads look for FFmpeg on PATH only).
- "Downloaded before" shows only for videos downloaded in an earlier session; this session's show "Saved" on the row.
- Some music videos don't allow playing outside YouTube; the trim preview then shows storyboard frames while you scrub.
- Windows notifications currently appear under "Windows PowerShell" (see §17).
- Git commits use zainvazir1@gmail.com (set for this project only).
Mockup: https://claude.ai/artifact/Hb3KgvywnMFMEws3aA5Xsr (version 12, updated 6 Nov 2026 with every decision below). One board with **Table** and **Studio** layouts, a switch at the top, and the Blue/Violet/Teal colour dots. It's clickable: Fetch, the quality list, subtitles, trim, downloads and settings all respond. Mockup source files: `mockups/project/` in this folder (`App.dc.html` is the current board; the three older option files are kept for reference). Option 1 is dropped.

Rule: all project files stay inside this folder.

---

## 1. Decisions so far

| Topic | Decision |
|---|---|
| Name | **MZV YT Downloader** (one config constant, so renaming is a one-line change). Icon: "MZV" monogram |
| Stack | Python 3.12 + FastAPI "engine", yt-dlp as a Python library, FFmpeg for merging/cutting/converting |
| UI | Local web app on `127.0.0.1`, opened in a **normal Chrome tab** (Settings → "Open the app in" picks another browser: any installed one, the Windows default, or any .exe; added 2 Dec 2026). One app, **two layouts (Table, Studio)** switched in the header. Table opens on first launch, then it remembers the last one |
| Colours | **Blue, Violet and Teal** all available in both layouts (header dots + Settings), with light/dark for each. **Violet** on first launch, then it remembers. You may settle on one later |
| Font | One font for every colour: **Inter** (bundled, works offline). Settings: pick from 6 bundled fonts (Inter, Segoe UI, Roboto, Open Sans, Nunito, Source Sans 3) **or any font installed on Windows**, plus **text size** Small / Normal / Large |
| Launch | **(a) now:** desktop shortcut → engine starts hidden → a tab opens in the chosen browser (Chrome by default). **(b) later:** packaged `.exe` |
| Default output | **MP3 · 128 kbps, constant bitrate**, for every newly added video |
| Quality list | One list like your picture: **MP4** group (1080p 60fps … 144p; **1440p/4K at the top only when a video has them**), then **MP3** group (**320, 256, 192, 160, 128, 96, 64 kbps**, all constant bitrate, no VBR). Sizes next to each. Options a video doesn't have are **greyed out**, not hidden |
| Subtitles | **Download now** = subtitle file(s) only. **With the video download** = Off / Embed / **Burn in**. Several languages at once. Embed puts the languages inside the MP4 only (no extra .srt) |
| MP3 lyrics | **Lyrics (.lrc)** toggle per MP3, **off by default**. After fetching, each video is checked: toggle can be turned on where lyrics exist, **greyed out where none**. Source: the video's own YouTube subtitles, **uploaded or auto-generated** (auto-generated ones are labelled). **No LRCLIB.** Settings → "Save lyrics as": **.lrc file** (default) / Inside the MP3 / Both; each row's switch stays a simple Lyrics on/off. (A per-video choice may be tried later) |
| Trim | Table's trim box gets the same preview player + "Start/End at playhead" as Studio. MP4 default **Precise**. Several clips from one video: later |
| Trimmed + Download now | Subtitles for the **trimmed part only**, re-timed to the clip |
| File names | **`Title - Channel.ext`**; if the file exists, add **(2)**. No clip times in trimmed files' names. " - Topic" is removed from music channel names. Playlist files are not numbered |
| Where files go | **B · My folder** by default: `D:\Downloads\YouTube` (created if missing, changeable). **A · Through Chrome** and **C · Ask each time** stay as choices in Settings. MP3s and MP4s share one folder |
| Playlist folder | **Off** by default. An **"Own folder"** switch above the list (both layouts) turns it on for the playlists in the current list; Settings → "New playlists get their own folder" changes the default. Not available with A |
| App data | Everything the app makes stays in its own folder: `data\` (settings, history, logs, unfinished downloads, caches) and `.venv\` (Python packages). Outside: the desktop shortcut, and **FFmpeg, installed system-wide** with winget at its default location (your choice, 6 Nov 2026) |
| FFmpeg | **Gyan.FFmpeg 9.0.2 (full build)** via `winget install Gyan.FFmpeg`, in `%LOCALAPPDATA%\Microsoft\WinGet\Packages\Gyan.FFmpeg_…\ffmpeg-9.0.2-full_build\bin`, added to PATH. The app finds it on PATH, falls back to that winget folder, and can be pointed elsewhere in Settings. Update with `winget upgrade Gyan.FFmpeg`. Checked: `h264_nvenc` works on the RTX A2000 (5 s of 1080p in 2.3 s), `libmp3lame` and the libass `subtitles` filter are present |
| Already installed, used as is | Python 3.12.10, Node 24.21, Git 2.56, NVIDIA driver 610.60. Nothing is reinstalled |
| Links | Videos, playlists, video-in-playlist, Shorts, channel links. Live streams only after they end |
| Fetching | **Starts automatically when you paste** (typing doesn't; the Fetch button stays). Pasting adds to the links box like any text box, then everything in the box is fetched. **Each fetch replaces the list**, so choices for videos not yet downloaded are reset. A **Clear** button empties the links box |
| Channel links | **Newest 15 first**, then **"Load 50 more"** each time. A **Videos / Shorts / Live** choice on the channel link (Videos by default; Live = past streams) |
| Closing the tab | Downloads **keep going**; **Windows notification** when a batch finishes |
| History | Kept until you clear it |
| Reopening the app | Brings back the list you had. Settings → "When the app opens": **Last list** (default) or **Blank** |
| Artwork | On by default (cover image + title/channel/date tags). **MP3 covers are cropped to a square** (centre crop); MP4s keep the 16:9 thumbnail |
| JS runtime for yt-dlp | Node 24 (already installed); Deno as fallback |
| YouTube Premium | No (best source audio ≈ 128–160 kbps) |
| Version control | Local git in the project folder (GitHub optional) |
| Target PC | Windows 11, i7-11850H, 32 GB RAM, RTX A2000 (NVENC), ~192 GB free on D: |

---

## 2. Architecture

```
 Chrome tab
 ┌──────────────────────────────────────────────────────────────────┐
 │ Header: MZV · [Table | Studio] · colour dots · Downloads · theme · ⚙ │ ← shared
 │ Link bar (paste links, Fetch, link chips)                          │ ← shared
 │ ┌──────────── Table view ────────────┐  or  ┌── Studio view ──┐   │ ← only this swaps
 │ └────────────────────────────────────┘      └─────────────────┘   │
 │ Shared pieces: quality list, subtitle panel, trim editor,         │
 │ downloads/history panel, settings, toasts                         │
 │ Shared "brain": one state store + one API client                  │
 └──────────────────────────────────────────────────────────────────┘
        │ HTTP (JSON) + Server-Sent Events (live progress)
        ▼
 FastAPI engine (127.0.0.1 only, session token)
   resolver → details/lyrics check → job queue → yt-dlp → FFmpeg → delivery
   history (SQLite) · settings (JSON) · updater (yt-dlp)
```

---

## 3. Two layouts in one app

| Approach | Verdict |
|---|---|
| Two separate apps, each with its own logic | ✗ Logic written twice; unfair comparison |
| Build one now, the other later | ✗ Can't compare end to end |
| **One app, one shared brain, two interchangeable layouts** | ✓ Same data and features; switch any time |

About 30–40% more front-end work than one layout.

**Fair-comparison rules:** switching keeps the list, ticks, qualities, trims, subtitle settings and running downloads; both layouts have every feature; same colours and font in both (colour is a separate setting that applies to both).

| Shared | Table view | Studio view |
|---|---|---|
| Header, link bar (fetch on paste, Clear, channel tab choice), list header (Own folder, sort, "Load 50 more" at the bottom), colour/theme, Downloads panel, Settings | "Set for all / ticked" bar for bulk changes | List on the left, editor on the right |
| Quality list (MP4 + MP3 groups, sizes, greyed options) | Opens as a dropdown from the Quality column | Shown open, MP4 and MP3 side by side |
| Subtitle panel (languages, format, with-video choice, lyrics toggle, Download now) | Opens as a box from the Subtitles column; quick Embed/Lyrics switch right in the row | Inline section in the editor |
| Trim editor (preview, playhead buttons, HH:MM:SS, chapters, Fast/Precise) | Opens as a box from the row's ✂ button | Inline under the preview |
| — | Bottom bar: ticked count, size, queue, Download ticked | Tick 2+ → editor edits them all at once |

---

## 4. Front-end structure (no build step)

Vue 3 bundled locally (no internet or npm needed to run).

```
web/
  index.html
  vendor/vue.esm-browser.prod.js · vendor/fonts/ (Inter, Roboto, Open Sans, Nunito, Source Sans 3, JetBrains Mono)
  core/    api.js (HTTP + SSE) · store.js · actions.js · format.js
  shared/  AppHeader · LayoutSwitch · ColourPicker · LinkBar · ListHeader (title, counts, Own folder, sort) · QualityList · SubtitlePanel · TrimEditor
           PreviewPlayer · DownloadsPanel · SettingsDialog · Toasts · ConfirmDialog
  views/   TableView.js · StudioView.js
  styles/  tokens.css (neutral light/dark + blue/violet/teal accents) · base.css · table.css · studio.css
```

Long playlists only draw the rows on screen. The current list is saved; on reopening, Settings → "When the app opens" decides: **Last list** (default) or **Blank**. Settings also holds the font (bundled list, or any installed Windows font listed by the engine) and the text size. Both are CSS variables, and every size is in `rem`, so both layouts and all colours change together.

---

## 5. Data model

```
List (saved; restored on reopen unless "Blank" is chosen; replaced by each fetch)
  items[], own_folder: bool (starts from the Settings default, off)
  channel: null | {url, tab: videos | shorts | live, shown, total}   (for "Load 50 more")

Item
  id, url, title, channel, duration, upload_date, thumbnail, chapters
  from_playlist: null | {id, title}   (decides the "Own folder" name)
  status: listed | checking | ready | unavailable (+ reason)
  qualities: [{key: "1080p60", height, fps, codec, est_size}]
  subtitle_tracks: [{lang, name, kind: uploaded | auto | translated}]
  lyrics: null | {source: uploaded | auto, lang, synced: true}
  choice: kind mp3|mp4 · quality key or kbps (default mp3/128) · compat_h264
  trim: null | {start, end, mode: fast | precise (default precise)}
  subs: {langs[], format srt|vtt|ass|lrc, with_video: off | embed | burn}
  lyrics_on: false
  artwork: true
  selected, focused (view state)

Job
  id, item_id, type: media | subtitles | lyrics
  snapshot of the choices at click time, save target
  status: queued | downloading | processing | done | failed | cancelled
  progress %, speed, ETA, output files, error

Settings (data\settings.json)
  layout, palette, theme, font, text_size: small | normal | large, on_open: last | blank
  save: folder | ask | chrome (default folder), folder (D:\Downloads\YouTube), new_playlist_folder: false
  lyrics_as: lrc | mp3 | both (default lrc), if_exists, parallel, notify, auto_update, cookies_file
```

---

## 6. Engine API

| Endpoint | Purpose |
|---|---|
| `POST /api/resolve` | Pasted text → a new list (streamed in via SSE); channels return their first 15 |
| `POST /api/list/more` | Next 50 of the current channel |
| `GET /api/items/{id}/details` | Qualities, subtitle tracks, chapters, lyrics check (run in the background for every item after a fetch) |
| `POST /api/jobs` | Start a media, subtitles-only or lyrics-only job |
| `POST /api/jobs/{id}/cancel` | Cancel |
| `GET /api/files/{job}` | Hand a finished file to Chrome (option A) |
| `POST /api/pick-folder` | Windows folder dialog (Settings, option C) |
| `GET /api/fonts` | Fonts installed on Windows, for the font picker |
| `POST /api/open-folder` | Open the folder of a finished file |
| `GET/PUT /api/settings` | Settings |
| `GET /api/history`, `DELETE …` | History |
| `GET /api/engine`, `POST /api/engine/update` | yt-dlp version / update |
| `GET /api/events` | SSE: item updates, job progress, notices |

Demo engine (`MZV_DEMO=1`) with fake videos for automated tests of both layouts.

---

## 7. Feature → yt-dlp / FFmpeg mapping

| Feature | Implementation |
|---|---|
| Links | Split, de-duplicate, classify (video, playlist, video-in-playlist, Shorts, channel, live, invalid). Playlists/channels listed fast (`extract_flat`), then each item's details load in the background (3 at a time, 0.4 s apart, pausing 30 s if YouTube says "too many requests"). Measured 6 Nov 2026: a channel's first 15 + 1 video listed in 1.5 s and fully checked in 27 s (about 3 min per 100 videos); "Load 50 more" listed in 2.2 s. Channels: the chosen tab's URL (`/videos`, `/shorts`, `/streams`) with `playlist_items` 1–15, then 16–65, 66–115, … for "Load 50 more" |
| Quality list | Standard entries always shown: 1080p 60fps, 1080p, 720p 60fps, 720p, 480p, 360p, 240p, 144p, greyed when the video doesn't have them (a 60fps video has 720p/1080p **only** at 60fps; a 30fps one only at 30). 1440p/2160p entries appear at the top only when available. "Set for all": a video without the chosen quality gets the closest one below |
| MP3 | `bestaudio` → `FFmpegExtractAudio` mp3, CBR 320/256/192/160/128/96/64 |
| MP4 | `bv*[height<=H][fps<=F]+ba/b`, `merge_output_format=mp4`; H.264 + AAC up to 1080p. Above 1080p only VP9/AV1 exists; optional "Convert to H.264" via `h264_nvenc` |
| Trim | `download_ranges`; Fast = keyframe cut; Precise (default) = `force_keyframes_at_cuts` on the GPU. MP3 cuts always exact |
| Preview | Embedded YouTube player; storyboard frames if embedding is blocked |
| Artwork | `writethumbnail` → jpg → `EmbedThumbnail`; `FFmpegMetadata`. MP3s: the thumbnail is centre-cropped to a square with FFmpeg's `crop` filter before embedding |
| Queue | `progress_hooks`/`postprocessor_hooks` → SSE; 2 at a time (1–4) |
| History | SQLite; "Downloaded before" badge |
| Errors | Private/removed videos skipped with a reason; bot check → cookies.txt hint; "YouTube changed" → update hint |

---

## 8. Subtitles and lyrics

**Subtitle panel** (same in both layouts):
- Languages: tick one or several (uploaded / auto-generated / auto-translated shown next to each).
- File format for Download now: SRT, VTT, ASS, LRC.
- **Download now**: saves only the ticked subtitle file(s), immediately. If the video is trimmed, only the trimmed part, re-timed. Named `Title - Channel.en.srt`, so video players load it automatically next to the video.
- **With the video download (MP4):** Off (default) · **Embed** = switchable tracks inside the MP4, all ticked languages · **Burn in** = drawn onto the picture, first ticked language.
- Quick switch in each Table row: "Embed" for MP4s, "Lyrics" (or "Lyrics · auto") for MP3s.

**Lyrics for MP3s:**
- After a fetch, each video's own YouTube subtitles are checked for lyrics, in this order: (1) **uploaded** by the creator, in the song's language; (2) **auto-generated** (YouTube's speech recognition). Auto-translated tracks never count. If several languages exist, the lyrics box lets you pick which one becomes the lyrics.
- **Auto-generated lyrics are labelled:** the row switch reads "Lyrics · auto", and the lyrics box says "From auto-generated captions; words may be wrong".
- Auto captions that hold only sound tags such as "[Music]" or "[Applause]" count as **no lyrics**, so the toggle is greyed.
- Toggle **off by default**. While checking it shows "Checking…"; if found it can be switched on; if not, it's **greyed out** with "No lyrics found".
- When on, Settings → **"Save lyrics as"** decides the form (same for every MP3):
  - **.lrc file** (default): `Title - Channel.lrc` next to the MP3 (same name, so players like MusicBee, foobar2000, Poweramp and Samsung Music pick it up).
  - **Inside the MP3:** the words go in the file's lyrics tag (what phone players read), plus a timed copy for players that support it. No extra file.
  - **Both.**
  - A per-video choice (a second switch in the lyrics box) may be tried later.
- **No LRCLIB.** Effect: songs from "… - Topic" channels and "Official Audio" uploads usually have no subtitles at all, so many of them will show "No lyrics found". LRCLIB could be added later as a Settings switch (about half a day).

**Engineering notes:** trimmed clips get subtitles cut and re-timed with pysubs2; auto-captions (which roll in word by word) are de-duplicated and merged into whole lines for the .lrc; subtitle requests are spaced and retried (YouTube HTTP 429).

### Burn-in: effort and tools (decided: included now)
- **No new tools.** The FFmpeg build already includes the subtitle renderer (libass), and the GPU encoder is already planned for Precise cuts and H.264 conversion.
- **Build effort: small**, about half a day to a day. It's one more choice in the subtitle panel, one FFmpeg step (`subtitles` filter, then `h264_nvenc`), a few style options (size, outline, position), and tests in both layouts.
- **Cost at download time:** the whole video (or clip) is re-encoded. On your RTX A2000 that's roughly 1 extra minute per 10 minutes of 1080p, more for 4K. If the clip is already Precise-cut it's the same single pass, so almost no extra time.
- **Limits:** one language, can't be turned off, MP4 only (greyed for MP3), with a tiny quality loss from re-encoding (set high enough to be invisible).

---

## 9. Where finished files go (decided)

The engine on your PC does all the downloading and converting in its own work folder. The "save option" only decides **where the finished file is put**.

| Option | How it works |
|---|---|
| **A. Through Chrome** | Like downloading any file from a website: the finished file is handed to Chrome, shows in Chrome's download bubble, and lands in Chrome's download folder (normally Windows **Downloads**, on C:) |
| **B. My folder** | The app saves straight into one folder you choose once in Settings. No Chrome bubble, no windows; the app's Downloads panel shows "Saved ✓ · Show in folder" |
| **C. Ask each time** | Clicking Download opens one Windows "Select folder" window; everything from that click goes there (one window for a 20-song playlist, not 20) |

Problems with A in this app:
- **It needs the tab open.** Downloads keep going when you close the tab, but with A the finished files can't reach Chrome until you open the tab again.
- Chrome asks once "Allow this site to download multiple files?". If Chrome's own "Ask where to save each file" is on, you get one Save window per file.
- Chrome can't create folders, so playlist folders don't work.
- Each file is written twice (work folder, then Chrome's copy); a 1 GB 4K video briefly needs 2 GB.

**Decision:** **B is the default**, saving to `D:\Downloads\YouTube` (created if missing; "Change…" in Settings). **A and C stay** as choices in Settings, so you can switch any time. MP3s and MP4s go to the same folder. If A is chosen and a file finishes while the tab is closed, it waits in `data\` and goes to Chrome when the tab is opened again.

**Playlist folder: off by default.** When on, videos that came from a playlist link go into a folder named after the playlist inside the save folder. Example: playlist "Gym Mix", 20 songs, save folder `D:\Downloads\YouTube`:
- On: `D:\Downloads\YouTube\Gym Mix\Song A - Artist.mp3`, … all 20 together.
- Off: `D:\Downloads\YouTube\Song A - Artist.mp3`, … loose among everything else you've downloaded.

How to turn it on:
- **In the app:** the **"Own folder"** switch above the list (same spot in Table and Studio). It shows only when the list has playlist videos, and applies to the list you have loaded. With several playlists in one list, each goes into its own folder.
- **Default:** Settings → "New playlists get their own folder" (off).

Rules: single videos never get a folder; ticking only 3 of the 20 still uses "Gym Mix"; downloading from the same playlist later adds to the same folder; channel links get a folder named after the channel. Works with B and C only; with A the switch is greyed ("not with A · Through Chrome").

---

## 10. Defaults

| Setting | Default |
|---|---|
| Format for new videos | MP3 · 128 kbps CBR |
| Subtitles | Off; with-video Off; lyrics toggle Off |
| Lyrics saved as | .lrc file (other choices: Inside the MP3, Both) |
| Artwork & tags | On |
| Trim mode (MP4) | Precise |
| Downloads at once | 2 |
| Layout | Table first, then remembers |
| Colour | Violet first, then remembers |
| Font | Inter, text size Normal |
| Theme | Follows Windows; toggle in header |
| When the app opens | Last list (other choice: Blank) |
| Save option | B, my folder: `D:\Downloads\YouTube` |
| Playlist folder | Off ("Own folder" switch above the list) |
| If file exists | Add (2) |
| Engine auto-update | On |
| Notification when a batch finishes | On |

---

## 11. App lifecycle

- **Launcher:** desktop shortcut starts the engine (no console window) and opens a tab in the browser chosen in Settings (Chrome by default; the Windows default browser if Chrome isn't installed). If it's already running, it just opens another tab to the same engine.
- **Closing the tab:** downloads keep going. When idle with no tab open for ~2 minutes, the engine exits.
- **Notification:** Windows toast when a batch finishes.
- **Data:** everything inside the app's folder:
  - `data\` holds settings.json, history.db, logs, unfinished downloads (`data\temp`), and the yt-dlp and pip caches.
  - `.venv\` holds the Python packages (pip's download cache points to `data\cache\pip`, not C:).
  - FFmpeg is the exception: installed system-wide with winget (see §1).
  - The only thing outside is the desktop shortcut, which also lets Windows show notifications under the app's name.
  - `data\` and `.venv\` are left out of git.
  - The packaged `.exe` later keeps the same layout next to the `.exe`.

---

## 12. Updates & maintenance

yt-dlp is the only part needing regular updates: auto-update at startup (stable), **Update now** in Settings, nightly fallback if a fix hasn't reached stable yet. FFmpeg/Node/Python need no routine updates.

---

## 13. Security

`127.0.0.1` only; per-session token + Host/Origin checks; no telemetry. Only YouTube is contacted, plus the yt-dlp update check.

---

## 14. Resource budget (this PC)

- **Disk:** ~200–250 MB. **RAM:** idle ~60–100 MB + the tab; ~100–200 MB downloading; up to ~1 GB briefly during GPU re-encodes.
- **Per 10 min:** MP3 128 ≈ 10 MB · 192 ≈ 14 MB · 320 ≈ 24 MB · 720p ≈ 60–110 MB · 1080p ≈ 120–300 MB · 4K ≈ 0.7–1.5 GB.

---

## 15. Testing

1. **Unit:** link classification, HH:MM:SS, quality list + fallback rule, subtitle cut/re-time, lyrics detection (uploaded / auto-generated / "[Music]" only = none), file naming (" - Topic" removed), UI choices → yt-dlp options.
2. **End-to-end (Playwright + demo engine):** the same scenarios against **both** layouts and all three colours, light and dark.
3. **Real-world:** short, 1-hour, 4K60, 50+ playlist, video-in-playlist, Shorts, channel (each tab, first 15 + Load 50 more), fetch on paste, private, age-restricted, MP3 with trim, all subtitle kinds, lyrics from uploaded / auto-generated subtitles / none, burn-in, every save option.
4. **Your comparison session:** each task in Table, then Studio:
   1. Paste a playlist, download 3 chosen songs as MP3 128.
   2. Download one video in 1080p MP4.
   3. Cut 00:01:12–00:04:15 of a video and download it as MP4.
   4. Cut a song's chorus and download it as MP3 with its lyrics.
   5. Download English subtitles only (Download now).
   6. Download a video with English subtitles embedded.
   7. Change 5 videos to MP3 192 at once, turn artwork off for 2, download all.
   8. Find yesterday's download in history and download it again.

---

## 16. Milestones

| # | Deliverable |
|---|---|
| M0 | Setup: git, `.venv`, dependencies, `data\`, desktop shortcut, launcher (FFmpeg installed system-wide with winget) |
| M1 | Engine: resolving (channel pages of 15, then 50), background details + lyrics check, demo engine, settings, SSE |
| M2 | Shared front end: state, API client, header (layout switch, colours, theme), link bar (fetch on paste, Clear, channel tabs), settings (incl. font, text size, "when the app opens", "save lyrics as"), downloads panel |
| M3 | Table view |
| M4 | Studio view |
| M5 | Real downloads: quality list, queue, progress, save options A/B/C (B default), "Own folder" switch, file naming |
| M6 | Trim: Fast/Precise, preview, chapters |
| M7 | Subtitles (Download now, Embed, Burn in, cut/re-time) + lyrics (.lrc and inside the MP3, from uploaded or auto-generated subtitles) + artwork |
| M8 | History, "Downloaded before", error states |
| M9 | Auto-update, cookies.txt, notifications, idle shutdown |
| M10 | Automated tests on both layouts → **your comparison session** |
| M11 | You pick a layout (and maybe one colour) |
| M12 (later) | Packaged `.exe` |

---

## 17. Questions (all answered)

Answered on 6 Nov 2026 and folded into the sections above: burn-in included now; auto-generated subtitles count for lyrics (labelled); no LRCLIB; lyrics inside the MP3 off by default; 4K/2K only when available; missing qualities greyed; MP3 320/256/192/160/128/96/64 CBR; no clip times in names; " - Topic" dropped; one font, changeable in Settings; Violet first; last list restored, with a Blank option; no playlist numbering.

Second round, also 6 Nov 2026: save option B by default, with A and C kept as choices; playlist folder off by default, switchable in the app; any installed font plus text size; "Save lyrics as" in Settings (per-video maybe later); app data inside the app's folder; one save folder.

Smaller things I decided (say if you want any changed):
- The 6 bundled fonts: Inter, Segoe UI, Roboto, Open Sans, Nunito, Source Sans 3.
- "Inside the MP3" stores the plain words (what phone players read) plus a timed copy.
- `D:\Downloads\YouTube` is created if it doesn't exist.
- With A, files that finish while the tab is closed wait in `data\` until it's opened again.

Third round, also 6 Nov 2026: "Own folder" switch above the list as in the mockup; each fetch replaces the list; fetch starts on paste; channels show the newest 15 first, then 50 per "Load more", with a Videos / Shorts / Live choice; square cover art for MP3s.

Smaller things from the third round:
- A **Clear** button next to Paste empties the links box.
- Pasting adds to whatever is already in the box (normal text-box behaviour), then the whole box is fetched and the list replaced. To start fresh, click Clear first (or select all and paste over it).
- Switching a channel's Videos / Shorts / Live choice after fetching fetches again.
- With "Own folder" on and several playlists or channels in one list, each goes into its own folder.

Question from the build (my pick in brackets):

1. **Notification name:** Windows shows the "downloads finished" notification under "Windows PowerShell". To show "MZV YT Downloader" with its icon, the app needs one small registry entry for your user account (HKCU\Software\Classes\AppUserModelId\MZV.YTDownloader; no files outside this folder). Add it? (yes)

---

## 18. Cloud deployment (option 7) — planned 3 Dec 2026, approved

Background: `reports/Free hosting options summary.md` (9 hosting options, ranked by how likely YouTube is to block them). You chose **#7, a free cloud server, for now**, built so that any other option is a settings change rather than new code.

### Decisions (3 Dec 2026)

| Topic | Decision |
|---|---|
| Provider | **Oracle Always Free**, Ampere A1 (Arm), 2 OCPU / 12 GB, 10 TB/month traffic. Check in C8 whether Pay-As-You-Go stops idle reclamation |
| Log-in | **Accounts you create**: you are the admin; Settings → Users adds a username + password per person. Each person has their own list, history, downloads and look settings |
| Address | **Free DuckDNS name** (e.g. `mzv-yt.duckdns.org`); Caddy gets the HTTPS certificate automatically. The DuckDNS token lives only in the server's `.env` |
| If YouTube blocks the server | **Decide after the C8 test.** Every fallback is built as a switch (proxy → home PC over Tailscale, WARP, paid proxy; cookies of a throwaway account; PO-token helper) and measured on the real server |
| Desktop app | Stays exactly as it is, alongside the server |
| Smaller defaults (say if you want any changed) | Files kept on the server **24 h**, then deleted; **20 GB** disk limit; **1** download at a time on the server (admin can raise); image **built on the VM** from the GitHub repo (no public registry image); browser notifications replace Windows ones on the server |

### One codebase, three switches

A **profile** (`desktop` / `server`) sets defaults for three switches and turns the Windows-only parts (pickers, Explorer, Windows notifications, opening a browser, idle exit) on or off.

| Switch | Values |
|---|---|
| Who can use it (`MZV_AUTH`) | `local` (desktop-shortcut key, today) · `accounts` (the app's own log-in) · `header` (trust Tailscale / Cloudflare Access identity) |
| Where files go (`MZV_DELIVERY`) | `folder` (today) · `browser` (each person downloads to their own device) |
| Where YouTube traffic leaves from (`MZV_YT_PROXY`) | empty = direct · any proxy URL (home PC via Tailscale, WARP, paid). Plus the optional PO-token helper (`MZV_POT_URL`, empty = none) and an admin cookies.txt |

| Option | Profile | Log-in | Files | YouTube traffic | Runs as |
|---|---|---|---|---|---|
| **7. Free cloud server (now)** | server | accounts | browser | direct (proxy if blocked) | Docker on the VM + Caddy |
| 6. Cloud, traffic via home | server | accounts | browser | proxy → home PC | same, one setting changed |
| 5. Spare home machine | server | any | browser | direct | same Docker image |
| 2. Your PC + Tailscale | server | header | browser | direct | your PC |
| 3. Your PC + Cloudflare | server | header | browser | direct | same image + `cloudflared` |
| 4. Other tunnels | server | accounts | browser | direct | your PC |
| 1. Everyone's own copy | desktop | local | folder | direct | M12 installer |

### Milestones

| # | Deliverable |
|---|---|
| C1 | Deployment config (profile + switches from `MZV_*` environment variables) and the platform layer; desktop unchanged |
| C2 | Users and per-user data: list, history, downloads, settings split (per-user look/defaults vs server-wide engine settings); existing history moved to your user |
| C3 | Log-in modes `accounts` and `header`; public-internet hardening (HTTPS-only cookies, log-in rate limit, Host/Origin from the public address, forwarded headers from Caddy only) |
| C4 | Mockups of the new screens (log-in, Settings → Users, server-mode Settings, file-ready downloads, "YouTube blocked this server") → your pick → build |
| C5 | Browser delivery in server mode, deleting files after 24 h, disk limit; folder-only controls hidden |
| C6 | YouTube traffic switches (proxy, PO-token helper, cookies upload, clear block messages); yt-dlp updates into `data/` (`pip --target`), restart = exit and let Docker restart it |
| C7 | `deploy/`: Dockerfile (amd64 + arm64: Python 3.12, FFmpeg, Deno), `compose.yaml` (app, Caddy, bgutil, DuckDNS updater; optional WARP and cloudflared), `.env.example`, step-by-step guide; full local test run in server mode |
| C8 | Go live on Oracle (you create the account and sign in to DuckDNS; I give each step), real YouTube test of ~10 downloads from the cloud address, results recorded here, then you pick the fallback |

### Build status

- **C1 done (3 Dec 2026).** `engine/deploy.py` reads the `MZV_*` settings and explains any wrong value in plain words. The server profile listens on the configured address and port (no random-port fallback), logs to the console too (`docker logs`), keeps running with no tab open, restarts by exiting (Docker starts it again), turns off the Windows-only helpers (pickers, Explorer, installed fonts and browsers, Windows notifications), and sends every download to the browser whatever Settings says. Host/Origin checks accept the public address. `/api/engine` now tells the page which profile it runs as and what it can show. A `batch_done` event is sent for browser notifications later. Desktop behaviour is unchanged. Until C3 the engine refuses `MZV_AUTH=accounts|header` rather than running a server nobody can log in to. Tests: 110 passed (23 new in `tests/test_deploy.py`); the Chrome run passed 8 times out of 9 (one unexplained browser console error that didn't come back).
- **C2 done (3 Dec 2026).** Each person has a *workspace* (`engine/workspaces.py`): their own list, their view of Settings and their own live-update channel (`events.py` tags each tab with its user). The download queue is shared ("downloads at once" is server-wide), but every job carries its user, who alone sees it, cancels it, retries it, receives its files and gets its "downloads finished". History has a `user` column; rows from before users existed belong to the owner (`me`), checked on a copy of the real `history.db`. Settings split: **server-wide** (`parallel`, `auto_update`, `cookies_file`, `ffmpeg_dir`, `browser`; admin only, refused with a 403 otherwise) vs **personal** (everything else). The owner keeps `data/settings.json` and `data/list.json` exactly as before; other users get `data/users/<id>/`. Until C3 every request is the owner, so the desktop app behaves as before. Fixed on the way: since C1 the desktop "downloads finished" toast was sent twice. Tests: 119 passed (9 new in `tests/test_users.py`); Chrome run passed 3 of 3.
- **C3 done (3 Dec 2026).** `engine/users.py`: accounts in `data/users.db`; passwords stored only as scrypt hashes (Python's own hashlib); sessions are a random token in an HttpOnly, SameSite=Lax cookie (Secure when the public address is https), only its SHA-256 is stored, 30 days from the last visit. **The first admin is created with a command on the server** (your choice, 3 Dec 2026): `python -m engine.users add <name> --admin` (also `list`, `password`, `remove`, `admin`, `not-admin`, `disable`, `enable`). The first admin gets the id `me`, so they take over the owner's existing list, settings and history. Log-in: 10 wrong tries per address or username → wait 15 minutes; the real address comes from `X-Forwarded-For` only when the request came from a trusted proxy (`MZV_TRUSTED_PROXIES`; server default loopback + private ranges, because in Docker only Caddy can reach the app). `MZV_AUTH=header` trusts `MZV_AUTH_HEADER` (e.g. `Tailscale-User-Login`) only from a trusted proxy, and only for people on the list (others get "ask the admin to add you"). Admin API: `/api/users` (list, add, change password/admin/disabled, remove; removing deletes their list, settings, history and waiting files; at least one admin always stays). `/api/me`, `/api/me/password` (logs out other devices). Restart/update and server-wide settings are admin-only; non-admins don't see server folders. Security headers (nosniff, same-origin referrer, no framing) on every response. **Temporary** plain log-in page at `/login` and log-out at `/logout` until the C4 designs; the page goes to log-in by itself when its session ends. Notes for C4: the "downloads finished" toast still mentions Windows notifications, and the header has no name / Log out yet. Tests: 134 passed (14 new in `tests/test_login.py`); new `scripts/ui_server_smoke.py` (log-in page, wrong password, log in, file arrives in the browser, log out) runs with the Chrome tests: 2 of 2 passed (once, headless Chrome itself didn't start within 3 minutes; the retry was fine).
- **C4 done (4 Dec 2026).** Mockups on the canvas (`mockups/server_boards.py` builds them: one row per screen, A left, B right). **Your picks: option A everywhere except Settings, which is B (tabs).** Built, server only (desktop untouched, its Chrome run still passes):
  - **Log-in page** (A): the app's own card and colours, Show/Hide password, the wrong-password and too-many-tries messages; opens in the look this browser used last.
  - **Your name in the header** (A) opens a menu: who you are (Admin tag), Change password… (dialog; other devices get logged out), Log out. With header log-in (Tailscale/Cloudflare) the menu just says you came through the secure link.
  - **Settings** (B): admins get tabs **For me / Server / People**; members see no tabs, only their own settings. For me hides the desktop-only parts (A/B/C, folder picker, installed fonts, "Open the app in", app folder), says files come to this browser, and has a **browser notification** switch. Server: downloads at once, updates and versions, **cookies.txt upload** (`POST/DELETE /api/cookies`, kept in `data/cookies.txt`; spare-account warning), files waiting on the server out of the disk limit, how the engine reaches YouTube. People: list, New password…, Stop/Let log in, Remove (with a confirm), Add a person with "Make one" (12 random characters).
  - **Getting files** (A): files still download by themselves while the tab is open. Ones that finished while it was closed now **wait** (on the desktop they still go to Chrome at once): a toast on return, a "N files finished while this tab was closed · Save them" bar in Downloads, Save / Save again on each, "deleted in N h". On a server, job details carry file names only, not the server's folders.
  - **YouTube blocked** (A): `engine/health.py` notes YouTube's "not a bot" refusals from fetching and downloading; a banner shows for everyone until something works again; admins also get what usually fixes it. Failed downloads say "Blocked by YouTube".
  - The "downloads finished" toast on a server no longer mentions Windows; it offers "Notify me next time".
  - Tests: 137 passed (3 new); the server Chrome run now checks 10 things (member and admin Settings, banner, waiting file, password change, people), 2 of 2 Chrome runs passed. Left for later: making someone admin is still command-line only (`python -m engine.users admin <name>`), and the runtime line says "JavaScript runtime" until Deno arrives with Docker (C7).
- **C5 done (4 Dec 2026).** On a server, files waiting for a browser are now looked after while the engine runs, not only when it starts: every 5 minutes anything older than `MZV_KEEP_HOURS` (24) is deleted, saved or not, and Downloads stops offering it. The outbox is capped at `MZV_DISK_LIMIT_GB` (20); when it's full, files a browser has already taken go first (oldest first), files nobody has saved yet are never deleted early, and if that isn't enough new downloads wait with "Waiting for space on the server" (also when less than 1 GB of disk is left). A new server starts with **1 download at once** (the admin can raise it; a saved choice wins). The "Own folder" switch is hidden on a server. Desktop unchanged (no limit, no periodic clean-up). Tests: 140 passed (3 new in `tests/test_cleanup.py`), 2 of 2 Chrome runs passed.
- **C6 done (4 Dec 2026).** Getting through to YouTube from a server:
  - **Proxy:** `MZV_YT_PROXY` (e.g. `socks5://warp:1080`) now carries all YouTube traffic (pages, video, subtitles). A dead proxy shows "The server can't reach YouTube through its proxy".
  - **PO-token helper:** new `MZV_POT_URL` (e.g. `http://bgutil:4416`) points yt-dlp at the bgutil helper. The plugin `bgutil-ytdlp-pot-provider` goes in the server image (C7), not the desktop `.venv`. Settings → Server shows a "PO-token helper" row: Answering · version / Not answering / Plugin missing.
  - **Block messages:** a 429 "Too many requests" now counts as a block, like the bot check. The banner then reads "YouTube is limiting this server right now". On a server, failed rows say "YouTube is blocking (or limiting) this server right now. See the message above the list.", not "add a cookies.txt". The desktop wording is unchanged. yt-dlp's terminal colour codes are removed from all error text.
  - **yt-dlp updates:** on a server they install with `pip --target` into `data/pylib` (built in `pylib.new`, swapped in only when pip succeeds, the old copy removed at the next start). At start-up `engine/pylib.py` puts it first on the path, before anything loads yt-dlp, but only while it's newer than the image's; an older saved copy is deleted. The PO-token plugin is updated alongside when the image has it. Restart = exit, and Docker starts it again. Checked with real pip: nightly yt-dlp and curl_cffi both loaded from `data/`.
  - Desktop unchanged. Tests: 153 passed (12 new in `tests/test_youtube_access.py`), 2 of 2 Chrome runs passed.
  - Noted on 4 Dec: YouTube was giving **this PC's own connection** the bot check (429, then "confirm you're not a bot") with plain desktop options too. That's on YouTube's side; it usually clears in a few hours.
- **C7 done (5 Dec 2026).** The server package is in `deploy/`:
  - **Image** (`Dockerfile`): Python 3.12-slim (Debian 13), FFmpeg 7.1, Deno 2.9.8, tini, Liberation fonts (for "Arial" in burned-in subtitles), and the PO-token plugin 2.0.2. It runs as an ordinary user, keeps everything in the `/data` volume, and has a health check (`/healthz`). About 1.1 GB. `.dockerignore` lets in only `engine/`, `web/` and the requirements.
  - **`compose.yaml`:** the app, the bgutil helper 2.0.2 and Caddy 2.11 (HTTPS), plus a DuckDNS updater (curl, every 5 min). WARP and cloudflared are optional. Which parts run is `COMPOSE_PROFILES` in `.env`. Only the `MZV_*` settings reach the app (the DuckDNS and tunnel tokens don't). Logs are capped at 3 × 10 MB per service. `.env.example` is the template, and `deploy/.env` is git-ignored.
  - **Guide** (`deploy/README.md`): the Oracle steps (including Oracle's own firewall rules), Docker, DuckDNS, `.env`, first start, making the admin account, day-to-day commands, backups, what to try when YouTube blocks the server, and the `.env` changes for the other hosting options.
  - **Engine changes:** Deno is used when there's no Node (the desktop still uses Node). Settings → Server names the runtime ("Deno 2.9.8"). `python -m engine.users add … --password-stdin` is for scripts. uvicorn has no websockets on a server.
  - **Found and fixed:** unpinned, pip installed `opentelemetry-api` 1.46.0, which breaks *every request* in FastAPI 0.162. The image now pins the web stack to the desktop's exact versions, and a test keeps the two lists in step (and the plugin's version in step with the helper image).
  - **Tests:**
    - Windows: 156 passed (3 new in `tests/test_deploy_files.py`), 2 of 2 Chrome runs passed.
    - The same suite **on Linux inside the image**: all passed. Some tests had assumed Windows (`ffprobe.exe`, Node, no plugin); they now work in both places.
    - **Docker stack test** (`scripts/docker_smoke.py`, 10 of 10 checks):
      - the stack turns healthy; accounts can be added by command; HTTP redirects to HTTPS; the session cookie is Secure and HttpOnly;
      - a download made in the container arrives in Chrome;
      - Settings → Server shows "Answering · 2.0.2" and Deno;
      - "Restart" exits the engine and Docker restarts it, with people still logged in; a recreated container keeps accounts and history;
      - a member can't restart the engine;
      - "Update now" saves yt-dlp 2026.12.03 nightly in `/data/pylib`, and a new container uses it.
      - Real YouTube from inside the container worked ("Me at the zoo", 25 formats), with the bgutil HTTP provider registered.
    - **Arm (arm64) build:** built here under emulation in 8 minutes. On Arm, FFmpeg 7.1, Deno, curl_cffi, FastAPI and the plugin all load; the engine turned healthy, logged in, and made a demo MP3 (FFmpeg) that downloaded through the API, with no errors in the log.
  - Docker clean-up: only `mzv-*` things were created, all removed afterwards (images, containers, volumes, and the separate `mzv-builder` with its build cache). Docker Desktop is back to its 9 images and 4.19 GB; the other projects weren't touched.
  - Left for C8: the first real build on the Oracle server, HTTPS with a real certificate, and YouTube from Oracle's address.

### Risks

- YouTube is likely to block the cloud address (often from the first request); C8 measures it and the fallback is a setting.
- Oracle sign-up often fails at the card check; Arm capacity can be "out of stock"; idle free VMs can be reclaimed.
- No GPU: Precise cuts, burn-in and "Convert to H.264" use the CPU and are several times slower. MP3 and normal downloads are fine.
- On the public internet, log-in and HTTPS are required, not optional.
