"""Builds the C4 mockup boards (PLAN §18): one row per server screen, Option A left, Option B right.

Writes mockups/project/Server-*.dc.html and updates mockups/project/canvas.json.
Run: .venv\\Scripts\\python.exe mockups\\server_boards.py
"""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent / "project"
APP_CSS = (HERE / "App.dc.html").read_text(encoding="utf-8").split("<style>\n", 1)[1].split("</style>", 1)[0].rstrip("\n")
EXTRA_CSS = """
.app .tag.bad{background:rgba(180,35,24,.1);color:var(--danger)}
.app[data-theme="dark"] .tag.bad{background:rgba(255,143,128,.14)}
.app .warnbox{display:flex;gap:10px;align-items:flex-start;padding:12px 14px;border-radius:10px;background:var(--warn-soft);border:1px solid rgba(138,83,0,.25)}
.app .badbox{display:flex;gap:12px;align-items:flex-start;padding:14px 16px;border-radius:12px;background:rgba(180,35,24,.07);border:1px solid rgba(180,35,24,.3)}
.app[data-theme="dark"] .badbox{background:rgba(255,143,128,.08);border-color:rgba(255,143,128,.35)}
.app .avatar{flex:0 0 auto;width:28px;height:28px;border-radius:50%;background:var(--accent-soft);color:var(--accent-text);display:inline-flex;align-items:center;justify-content:center;font-weight:700;font-size:12px}
.app .bar{height:6px;border-radius:3px;background:var(--surface2);overflow:hidden}
.app .bar span{display:block;height:100%;background:var(--accent);border-radius:3px}
.app .err{display:flex;gap:8px;align-items:center;font-size:13px;color:var(--danger);font-weight:500}
.app .faded{opacity:.45}
.app .rowline{display:flex;flex-direction:column;gap:6px;padding:10px 0;border-top:1px solid var(--border)}
"""


def svg(paths: str, size: int = 16, sw: str = "2", style: str = "") -> str:
    st = f' style="{style}"' if style else ""
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="{sw}" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"{st}>{paths}</svg>')


I_DOWN = '<path d="M12 4v11"></path><path d="m7 10 5 5 5-5"></path><path d="M5 20h14"></path>'
I_UP = '<path d="M12 15V4"></path><path d="m7 9 5-5 5 5"></path><path d="M5 20h14"></path>'
I_MOON = '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"></path>'
I_GEAR = '<circle cx="12" cy="12" r="3"></circle><path d="M12 2v3M12 19v3M4.2 4.2l2.1 2.1M17.7 17.7l2.1 2.1M2 12h3M19 12h3M4.2 19.8l2.1-2.1M17.7 6.3l2.1-2.1"></path>'
I_CHEV = '<path d="m6 9 6 6 6-6"></path>'
I_KEY = '<circle cx="8" cy="15" r="4"></circle><path d="m10.8 12.2 9.2-9.2M17 6l3 3M14 9l2 2"></path>'
I_OUT = '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"></path><path d="m16 17 5-5-5-5"></path><path d="M21 12H9"></path>'
I_X = '<path d="M18 6 6 18M6 6l12 12"></path>'
I_ALERT = '<circle cx="12" cy="12" r="9"></circle><path d="M12 8v5M12 16h.01"></path>'
I_WARN = '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"></path><path d="M12 9v4M12 17h.01"></path>'
I_SHIELD = '<path d="M12 3 4 6v6c0 4.5 3.4 8.2 8 9 4.6-.8 8-4.5 8-9V6z"></path><path d="M12 8v4M12 15.5h.01"></path>'

LOGO = ('<span aria-hidden="true" style="width: 36px; height: 36px; border-radius: 10px; background: var(--accent); color: var(--accent-ink); '
        'display: inline-flex; align-items: center; justify-content: center; font-weight: 800; font-size: 11px; letter-spacing: 0.04em;">MZV</span>')
CLOSE = f'<button class="icon-btn" aria-label="Close">{svg(I_X, 14, "2.4")}</button>'


def header(account: str) -> str:
    return f"""
<header style="position: relative; z-index: 30; background: var(--surface); border-bottom: 1px solid var(--border);">
  <div style="padding: 10px 24px; display: flex; align-items: center; gap: 10px 18px; flex-wrap: wrap;">
    <div style="display: flex; align-items: center; gap: 10px;">{LOGO}<span style="font-weight: 700; font-size: 16px; white-space: nowrap;">MZV YT Downloader</span></div>
    <div class="segbar" style="grid-template-columns: repeat(2, auto);"><button class="seg big on">Table</button><button class="seg big">Studio</button></div>
    <div style="margin-left: auto; display: flex; align-items: center; gap: 8px;">
      <button class="btn">{svg(I_DOWN)}<span>Downloads</span></button>
      <button class="icon-btn" aria-label="Switch theme">{svg(I_MOON)}</button>
      <button class="icon-btn" aria-label="Settings">{svg(I_GEAR)}</button>
      {account}
    </div>
  </div>
</header>"""


def faded_list(rows: int = 4) -> str:
    skel = "".join('<div class="skel" style="height: 44px;"></div>' for _ in range(rows))
    return f"""
<div class="faded" aria-hidden="true" style="padding: 18px 24px; display: flex; flex-direction: column; gap: 14px;">
  <div class="card" style="height: 72px;"></div>
  <div class="card" style="padding: 14px; display: flex; flex-direction: column; gap: 10px;"><div class="skel" style="height: 18px; width: 30%;"></div>{skel}</div>
</div>"""


def caption(text: str) -> str:
    return f'<div style="padding: 10px 24px; font-size: 12px; color: var(--muted); border-bottom: 1px dashed var(--border-strong); background: var(--surface2);">{text}</div>'


def window(title: str, inner: str, width: int = 640) -> str:
    return f"""
<div class="card" role="dialog" aria-label="{title}" style="width: 100%; max-width: {width}px; padding: 20px; display: flex; flex-direction: column; gap: 18px; box-shadow: var(--shadow-lg);">
  <div class="srow"><span style="font-weight: 700; font-size: 17px;">{title}</span>{CLOSE}</div>
  {inner}
</div>"""


# ---------------------------------------------------------------- 1 · log-in

def login_form(with_logo: bool) -> str:
    logo = f'<div style="display: flex; align-items: center; gap: 10px;">{LOGO}<span style="font-weight: 700; font-size: 16px;">MZV YT Downloader</span></div>' if with_logo else ""
    return f"""
<form style="flex: 1 1 320px; padding: 28px; display: flex; flex-direction: column; gap: 14px;">
  {logo}
  <div style="display: flex; flex-direction: column; gap: 2px;"><span style="font-weight: 700; font-size: 20px;">Log in</span><span class="note">Use the name and password you were given.</span></div>
  <div style="display: flex; flex-direction: column; gap: 6px;"><label class="lbl" for="lg-n">Username</label>
    <div id="lg-n" class="field" style="height: 44px; font-size: 15px; display: flex; align-items: center;">anna</div></div>
  <div style="display: flex; flex-direction: column; gap: 6px;"><label class="lbl" for="lg-p">Password</label>
    <div id="lg-p" class="field" style="height: 44px; font-size: 15px; display: flex; align-items: center; justify-content: space-between;"><span>••••••••••</span><span class="link" style="text-decoration: none;">Show</span></div></div>
  <div class="err" role="alert">{svg(I_ALERT)}Wrong username or password.</div>
  <button class="btn btn-primary lg" type="button" style="width: 100%;">Log in</button>
  <span class="note">No account? Ask the person who runs this server to add you.</span>
</form>"""


LOGIN_NOTE = caption("Shown after a wrong password. After 10 wrong tries the message reads “Too many tries. Try again in 15 minutes.”")
LOGIN_A = LOGIN_NOTE + f"""
<div style="padding: 56px 16px; display: flex; justify-content: center;">
  <div class="card" style="width: 100%; max-width: 380px; display: flex; overflow: hidden; box-shadow: var(--shadow-lg);">{login_form(True)}</div>
</div>"""
LOGIN_B = LOGIN_NOTE + f"""
<div style="padding: 56px 16px; display: flex; justify-content: center;">
  <div class="card" style="width: 100%; max-width: 860px; display: flex; flex-wrap: wrap; overflow: hidden; box-shadow: var(--shadow-lg);">
    <div style="flex: 1 1 320px; background: var(--accent); color: var(--accent-ink); padding: 36px 32px; display: flex; flex-direction: column; gap: 18px;">
      <span aria-hidden="true" style="width: 44px; height: 44px; border-radius: 12px; background: rgba(255,255,255,.18); display: inline-flex; align-items: center; justify-content: center; font-weight: 800; font-size: 13px;">MZV</span>
      <span style="font-weight: 800; font-size: 26px; line-height: 1.15;">MZV YT Downloader</span>
      <div style="display: flex; flex-direction: column; gap: 10px; font-size: 14px;"><span>MP4 in every quality, or MP3.</span><span>Cut, subtitles, lyrics and artwork.</span><span>Whole playlists and channels at once.</span></div>
      <span style="margin-top: auto; font-size: 12.5px; opacity: .85;">A private server: only people the admin adds can log in.</span>
    </div>
    {login_form(False)}
  </div>
</div>"""

# ---------------------------------------------------------------- 2 · name and log out

MENU = f"""
<div style="position: relative;">
  <button class="btn" aria-expanded="true" style="padding: 0 10px 0 4px;"><span class="avatar">Z</span><span>zain</span>{svg(I_CHEV, 12, "2.6")}</button>
  <div class="card" role="menu" style="position: absolute; right: 0; top: 44px; width: 240px; padding: 6px; display: flex; flex-direction: column; gap: 2px; box-shadow: var(--shadow-lg);">
    <div style="padding: 8px 10px 10px; display: flex; flex-direction: column; gap: 2px; border-bottom: 1px solid var(--border); margin-bottom: 4px;">
      <span class="note">Logged in as</span>
      <span style="display: flex; align-items: center; gap: 8px;"><span style="font-weight: 600;">zain</span><span class="tag accent" style="padding: 0 8px;">Admin</span></span>
    </div>
    <button class="opt" role="menuitem">{svg(I_KEY, 15)}<span>Change password…</span></button>
    <button class="opt" role="menuitem">{svg(I_OUT, 15)}<span>Log out</span></button>
  </div>
</div>"""
INLINE = f"""
<span style="display: inline-flex; align-items: center; gap: 8px; height: 36px; padding-left: 10px; border-left: 1px solid var(--border);">
  <span class="avatar">Z</span><span style="font-weight: 600;">zain</span><button class="btn sm">{svg(I_OUT, 14)}<span>Log out</span></button>
</span>"""
HEADER_A = caption("The header, with the name menu open (it opens when you click your name).") + header(MENU) + faded_list()
HEADER_B = caption("The header. Nothing to open: your name and Log out are always there.") + header(INLINE) + faded_list()

# ---------------------------------------------------------------- 3 · settings


def srow(title: str, note: str, right: str) -> str:
    return (f'<div class="srow"><span style="display: flex; flex-direction: column; min-width: 0;"><span style="font-weight: 600; font-size: 13px;">{title}</span>'
            f'<span class="note">{note}</span></span><span style="display: flex; align-items: center; gap: 8px; flex: 0 0 auto;">{right}</span></div>')


def switch(on: bool, label: str, disabled: bool = False) -> str:
    return (f'<button class="switch{" on" if on else ""}" role="switch" aria-checked="{"true" if on else "false"}" aria-label="{label}"'
            f'{" disabled" if disabled else ""}><span class="knob"></span></button>')


def admin_tag(text: str = "Admin only") -> str:
    return f'<span class="tag accent" style="padding: 0 8px;">{text}</span>'


SET_ME = f"""
<div style="display: flex; flex-direction: column; gap: 10px;">
  <span class="h">Look</span>
  <div class="srow"><span class="note" style="color: var(--text);">Layout, colour, font, text size</span><span class="note">Same as today</span></div>
  <div class="srow"><span class="note" style="color: var(--text);">Theme</span>
    <div class="segbar" style="grid-template-columns: repeat(3, minmax(0, 1fr)); width: 260px;"><button class="seg on">Light</button><button class="seg">Dark</button><button class="seg">System</button></div></div>
  <span class="note">“Windows” is renamed “System”, and Font lists the 6 bundled fonts only.</span>
</div>
<div class="sec">
  <span class="h">Where finished files go</span>
  <div class="box" style="display: flex; gap: 12px; align-items: flex-start;">
    {svg(I_DOWN, 20, "2", "flex: 0 0 auto; margin-top: 1px; color: var(--accent-text);")}
    <span style="display: flex; flex-direction: column; gap: 2px;"><span style="font-weight: 600;">To this browser’s download folder</span>
      <span class="note">Each file comes to this browser as it finishes. Keep this tab open while downloads run; anything that finishes while it’s closed waits in Downloads for 24 hours.</span></span>
  </div>
  {srow("New playlists get their own folder", "Not on the server: a browser saves single files, not folders.", switch(False, "New playlists get their own folder", True))}
</div>
<div class="sec"><span class="h">File names, lyrics</span><span class="note">Same as today.</span></div>
<div class="sec">
  {srow("Browser notification when a batch finishes", "Replaces the Windows notification. Your browser asks once for permission.", switch(True, "Browser notification when a batch finishes"))}
</div>
<div class="sec">
  <span class="h">My account</span>
  <div class="srow"><span style="display: flex; align-items: center; gap: 10px;"><span class="avatar">Z</span><span style="display: flex; flex-direction: column;"><span style="font-weight: 600;">zain</span><span class="note">Admin</span></span></span>
    <span style="display: flex; gap: 8px;"><button class="btn sm">Change password…</button><button class="btn sm">Log out</button></span></div>
</div>"""

SET_SERVER = f"""
<div class="srow"><span class="h">Server</span>{admin_tag("Admin only · applies to everyone")}</div>
{srow("Downloads at once", "Shared by everyone. 1 is gentlest on YouTube.",
      '<div class="segbar" style="grid-template-columns: repeat(4, minmax(0, 1fr)); width: 180px;"><button class="seg on">1</button><button class="seg">2</button><button class="seg">3</button><button class="seg">4</button></div>')}
{srow("Update the engine automatically", "Gets the newest yt-dlp each day, then restarts when nobody is downloading.", '<button class="btn sm">Update now</button>' + switch(True, "Update the engine automatically"))}
<span class="note mono" style="font-size: 11.5px;">yt-dlp 2026.11.28 · FFmpeg 7.1 · Deno 2.5</span>
{srow("YouTube cookies (optional)", "Only if YouTube keeps blocking the server. cookies.txt uploaded 3 Dec 2026.",
      f'<button class="btn sm">{svg(I_UP, 14)}<span>Replace…</span></button><button class="btn sm">Remove</button>')}
<div class="warnbox">{svg(I_WARN, 18, "2", "flex: 0 0 auto; color: var(--warn); margin-top: 1px;")}
  <span style="font-size: 12.5px;"><b>Use a spare Google account, never your main one.</b> YouTube can block an account whose cookies are used from a server.</span></div>
<div style="display: flex; flex-direction: column; gap: 6px;">
  <div class="srow"><span style="font-weight: 600; font-size: 13px;">Files waiting on the server</span><span class="note">2.4 GB of 20 GB</span></div>
  <div class="bar" aria-hidden="true"><span style="width: 12%;"></span></div>
  <span class="note">Each file is deleted 24 hours after it finishes.</span>
</div>
{srow("Connection to YouTube", "Set in the server’s setup file, not here.", '<span class="tag ok" style="padding: 0 8px;">Direct · working</span>')}"""


def person(name: str, tags: str, buttons: str, extra: str = "", first: bool = False) -> str:
    border = "0" if first else "1px solid var(--border)"
    return f"""
<div style="display: flex; flex-direction: column; gap: 8px; padding: 10px 12px; border-top: {border};">
  <div class="srow" style="flex-wrap: wrap;"><span style="display: flex; align-items: center; gap: 10px;"><span class="avatar">{name[0].upper()}</span><span style="font-weight: 600;">{name}</span>{tags}</span>
    <span style="display: flex; gap: 6px;">{buttons}</span></div>{extra}
</div>"""


TAG = '<span class="tag {cls}" style="padding: 0 8px;">{t}</span>'
SET_PEOPLE = f"""
<div class="srow"><span class="h">People</span>{admin_tag()}</div>
<span class="note">Everyone has their own list, settings and history. Nobody sees anyone else’s.</span>
<div style="display: flex; flex-direction: column; border: 1px solid var(--border); border-radius: 10px;">
  {person("zain", TAG.format(cls="", t="You") + TAG.format(cls="accent", t="Admin"), '<button class="btn sm">New password…</button>', first=True)}
  {person("anna", "", '<button class="btn sm">New password…</button><button class="btn sm">Stop log-in</button><button class="btn sm" style="color: var(--danger);">Remove</button>')}
  {person("ben", TAG.format(cls="warn", t="Can’t log in"), "",
          '<div class="badbox" role="alertdialog" aria-label="Remove ben" style="align-items: center; flex-wrap: wrap;"><span style="flex: 1 1 240px; font-size: 13px;">Remove <b>ben</b>? Their list, settings, history and waiting files are deleted. This can’t be undone.</span>'
          '<span style="display: flex; gap: 6px;"><button class="btn sm">Cancel</button><button class="btn sm" style="background: var(--danger); border-color: var(--danger); color: #ffffff;">Remove</button></span></div>')}
</div>
<div style="display: flex; flex-direction: column; gap: 8px; padding: 12px; border: 1px dashed var(--border-strong); border-radius: 10px;">
  <span style="font-weight: 600; font-size: 13px;">Add a person</span>
  <div style="display: flex; gap: 8px; flex-wrap: wrap; align-items: flex-end;">
    <span style="display: flex; flex-direction: column; gap: 4px; flex: 1 1 140px;"><span class="lbl">Username</span><span class="field" style="display: flex; align-items: center;">sara</span></span>
    <span style="display: flex; flex-direction: column; gap: 4px; flex: 1 1 200px;"><span class="lbl">Password</span><span style="display: flex; gap: 6px;"><span class="field mono" style="flex: 1; display: flex; align-items: center;">maple-orbit-38</span><button class="btn">Make one</button></span></span>
    <label style="display: inline-flex; align-items: center; gap: 6px; height: 36px; font-size: 13px;"><input type="checkbox">Admin</label>
    <button class="btn btn-primary">Add</button>
  </div>
  <span class="note">Give them the name and password yourself. They can change the password after logging in.</span>
</div>"""

DONE = '<div style="display: flex; justify-content: flex-end;"><button class="btn btn-primary">Done</button></div>'
SETTINGS_A = caption("Settings as the admin sees it, scrolled from top to bottom. A member sees everything down to “My account”, and nothing after.") + f"""
<div style="padding: 28px 16px; display: flex; justify-content: center;">
  {window("Settings", SET_ME + '<div class="sec">' + SET_SERVER + '</div><div class="sec">' + SET_PEOPLE + '</div>' + DONE)}
</div>"""


def tabs(on: int) -> str:
    names = ["For me", "Server", "People"]
    b = "".join(f'<button role="tab" class="seg{" on" if i == on else ""}" aria-selected="{"true" if i == on else "false"}">{n}</button>' for i, n in enumerate(names))
    return f'<div role="tablist" class="segbar" style="grid-template-columns: repeat(3, minmax(0, 1fr));">{b}</div>'


SETTINGS_B = caption("Settings as the admin sees it: the same window three times, once for each tab. A member sees no tabs, just “For me”.") + f"""
<div style="padding: 28px 24px; display: flex; gap: 32px; align-items: flex-start; justify-content: center;">
  {window("Settings", tabs(0) + SET_ME + DONE, 600)}
  {window("Settings", tabs(1) + '<div style="display: flex; flex-direction: column; gap: 12px;">' + SET_SERVER + '</div>' + DONE, 600)}
  {window("Settings", tabs(2) + '<div style="display: flex; flex-direction: column; gap: 12px;">' + SET_PEOPLE + '</div>' + DONE, 600)}
</div>"""

# ---------------------------------------------------------------- 4 · getting files


def file_row(name: str, meta: str, status: str, cls: str, button: str = "", running: bool = False) -> str:
    bar = '<div class="bar" aria-hidden="true"><span style="width: 62%;"></span></div>' if running else ""
    btn = f'<button class="btn sm">{button}</button>' if button else ""
    return f"""
<div class="rowline">
  <div class="srow" style="align-items: flex-start;"><span style="display: flex; flex-direction: column; min-width: 0;">
    <span style="font-weight: 600; font-size: 13px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;">{name}</span><span class="note">{meta}</span></span>{btn}</div>
  {bar}<span class="tag {cls}" style="align-self: flex-start; padding: 0 8px;">{status}</span>
</div>"""


F1 = ("Paper Planes — Acoustic Session (Live) - Room 7 Sessions.mp3", "MP3 · 128 kbps · 3.4 MB")
F2 = ("Night Market Street Food Tour - Wander Plates.mp4", "MP4 · 1080p · about 410 MB")
F3 = ("How Jet Engines Actually Work - Plain Mechanics.mp4", "MP4 · 720p · 96 MB")
F4 = ("Neon Hearts (Official Audio) - Mira Vale.mp3", "MP3 · 128 kbps · 3.1 MB")


def drawer(banner: str, rows: str) -> str:
    return f"""
<div style="position: relative; min-height: 700px;">
  {faded_list(3)}
  <div class="card" role="dialog" aria-label="Downloads" style="position: absolute; top: 12px; right: 24px; width: 470px; padding: 16px; display: flex; flex-direction: column; gap: 12px; box-shadow: var(--shadow-lg);">
    <div class="srow"><span style="font-weight: 700; font-size: 16px;">Downloads</span>{CLOSE}</div>
    {banner}{rows}
    <span class="note" style="border-top: 1px solid var(--border); padding-top: 10px;">Finished files stay on the server for 24 hours, then they’re deleted.</span>
  </div>
  <div style="position: absolute; left: 24px; bottom: 24px; display: flex; flex-direction: column; gap: 8px; max-width: 560px;">
    <span class="note">The message when a batch finishes (today it says “Windows also shows a notification”):</span>
    <div role="status" style="display: flex; align-items: center; gap: 14px; padding: 12px 16px; border-radius: 12px; background: var(--toast-bg); color: var(--toast-text); box-shadow: var(--shadow-lg); font-size: 13px;">
      <span>All downloads finished.</span><span style="font-weight: 700; text-decoration: underline;">Notify me next time</span></div>
  </div>
</div>"""


def banner(text: str, button: str) -> str:
    return (f'<div class="box" style="display: flex; align-items: center; gap: 10px; background: var(--accent-soft);">'
            f'<span style="flex: 1; font-size: 13px; color: var(--accent-text); font-weight: 600;">{text}</span><button class="btn sm btn-primary">{button}</button></div>')


FILES_A = caption("Downloads, after coming back to the tab. Files that finished while it was open were saved by themselves.") + drawer(
    banner("2 files finished while this tab was closed.", "Save them"),
    file_row(*F1, "Saved by this browser", "ok", "Save again")
    + file_row(*F2, "Downloading on the server · 62%", "accent", running=True)
    + file_row(*F3, "Waiting for you · deleted in 23 h", "warn", "Save")
    + file_row(*F4, "Waiting for you · deleted in 23 h", "warn", "Save"))
FILES_B = caption("Downloads. Nothing is saved until you press Save or Save all.") + drawer(
    banner("3 files are ready.", "Save all"),
    file_row(*F1, "Ready · deleted in 23 h", "warn", "Save")
    + file_row(*F2, "Downloading on the server · 62%", "accent", running=True)
    + file_row(*F3, "Ready · deleted in 23 h", "warn", "Save")
    + file_row(*F4, "Saved by this browser", "ok", "Save again"))

# ---------------------------------------------------------------- 5 · youtube blocked


def links_box(chip_extra: str, bad: bool) -> str:
    return f"""
<section class="card" style="padding: 14px 16px; display: flex; flex-direction: column; gap: 10px;">
  <div style="display: flex; gap: 10px;"><div class="field mono" style="flex: 1; display: flex; align-items: center; font-size: 12.5px; height: 40px;">https://www.youtube.com/playlist?list=PLquietHoursStudy</div>
    <button class="btn btn-primary" style="height: 40px;">Fetch</button></div>
  <div style="display: flex;"><div class="chip{" bad" if bad else ""}"><span style="font-weight: 600;">Playlist</span><span class="mono" style="color: var(--muted); font-size: 11px;">PLquietHoursStudy</span>{chip_extra}</div></div>
</section>"""


def failed_card(extra: str) -> str:
    return f"""
<section class="card" aria-label="Downloads" style="flex: 1 1 380px; padding: 14px 16px; display: flex; flex-direction: column; gap: 8px;">
  <span style="font-weight: 700;">Downloads</span>
  <div class="srow" style="align-items: flex-start; border-top: 1px solid var(--border); padding-top: 8px;">
    <span style="display: flex; flex-direction: column; min-width: 0;"><span style="font-weight: 600; font-size: 13px;">Rainy Window — Lo-fi Beats to Study To</span><span class="note">MP3 · 128 kbps</span>
      <span class="tag bad" style="align-self: flex-start; padding: 0 8px; margin-top: 4px;">Blocked by YouTube</span>{extra}</span>
    <button class="btn sm">Retry</button></div>
</section>"""


SKEL_LIST = ('<section class="card faded" aria-hidden="true" style="flex: 999 1 520px; padding: 14px; display: flex; flex-direction: column; gap: 10px;">'
             '<div class="skel" style="height: 18px; width: 30%;"></div><div class="skel" style="height: 44px;"></div><div class="skel" style="height: 44px;"></div></section>')
BLOCK_BANNER = f"""
<div class="badbox" role="alert">{svg(I_SHIELD, 22, "2", "flex: 0 0 auto; color: var(--danger); margin-top: 1px;")}
  <div style="flex: 1; display: flex; flex-direction: column; gap: 6px;">
    <span style="font-weight: 700; font-size: 15px;">YouTube is blocking this server right now</span>
    <span style="font-size: 13px;">YouTube asked the server to prove it isn’t a bot, so links can’t be fetched and downloads may fail. It isn’t your link. This often clears within an hour or two.</span>
    <span class="note" style="color: var(--text);"><b>Admin:</b> uploading cookies from a spare account (Settings → Server) usually fixes it. Members read instead: “If it lasts all day, tell the person who runs this server.”</span>
    <span style="display: flex; gap: 8px; margin-top: 2px;"><button class="btn sm">Try again</button><button class="btn sm">Open Settings → Server</button></span>
  </div>
</div>"""
BLOCKED_A = caption("The main page when YouTube refuses the server, as the admin sees it.") + f"""
<div style="padding: 18px 24px; display: flex; flex-direction: column; gap: 14px;">
  {links_box("", False)}
  {BLOCK_BANNER}
  <div style="display: flex; gap: 14px; flex-wrap: wrap; align-items: flex-start;">{SKEL_LIST}{failed_card("")}</div>
</div>"""
BLOCKED_B = caption("The main page when YouTube refuses the server, as the admin sees it.") + f"""
<div style="padding: 18px 24px; display: flex; flex-direction: column; gap: 14px;">
  {links_box('<span style="font-size: 11.5px; color: var(--danger); font-weight: 600;">Blocked by YouTube: not your link. Try again later.</span>', True)}
  <div style="display: flex; gap: 14px; flex-wrap: wrap; align-items: flex-start;">{SKEL_LIST}{failed_card('<span class="note" style="margin-top: 4px;">Admin: cookies from a spare account (Settings → Server) usually fix this.</span>')}</div>
</div>"""

# ---------------------------------------------------------------- the rows

ROWS = [
    ("login", "1 · Log-in page", 780, (LOGIN_A, 1280, "Log-in · A · plain card (follows the plan)"), (LOGIN_B, 1280, "Log-in · B · card with a welcome side"),
     "Log-in: B differs from A\n• A coloured panel on the left with the app name and three lines on what it does.\n• The card is wider (860 px instead of 380 px). On a phone the panel goes above the form.\n• The form is the same."),
    ("header", "2 · Your name and Log out (header)", 520, (HEADER_A, 1280, "Header · A · name opens a menu (follows the plan)"), (HEADER_B, 1280, "Header · B · name and Log out always showing"),
     "Header: B differs from A\n• No menu: Log out is always one click away.\n• Change password is only in Settings → My account.\n• Uses more room, so on a phone the header wraps to two lines sooner."),
    ("settings", "3 · Settings and People (admin)", 2050, (SETTINGS_A, 1280, "Settings · A · one window, as today (follows the plan)"), (SETTINGS_B, 1960, "Settings · B · three tabs"),
     "Settings: B differs from A\n• Tabs at the top: For me, Server, People. Each tab holds the same sections as in A.\n• Less scrolling for the admin.\n• Members see no tabs at all, only “For me”."),
    ("files", "4 · Getting finished files", 760, (FILES_A, 1280, "Files · A · save themselves (follows the plan)"), (FILES_B, 1280, "Files · B · you press Save"),
     "Getting files: B differs from A\n• Nothing downloads by itself; every finished file gets a Save button, plus Save all.\n• Closing the tab mid-batch never loses a file.\n• One extra click per batch.\n(The finish message is the same in both.)"),
    ("blocked", "5 · When YouTube blocks the server", 640, (BLOCKED_A, 1280, "YouTube blocked · A · banner (follows the plan)"), (BLOCKED_B, 1280, "YouTube blocked · B · only where it failed"),
     "YouTube blocked: B differs from A\n• No banner: the link and each failed download say “Blocked by YouTube”.\n• Quieter, but people may not realise every link will fail until it clears.\n• The admin tip sits under the failed download."),
]


def board_file(title: str, body: str, w: int, h: int) -> str:
    props = json.dumps({"theme": {"editor": "enum", "options": ["light", "dark"], "default": "light"},
                        "palette": {"editor": "enum", "options": ["violet", "blue", "teal"], "default": "violet"},
                        "$preview": {"width": w, "height": h}})
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{title}</title>
<script src="./support.js"></script>
</head>
<body>
<x-dc>
<helmet>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&amp;family=JetBrains+Mono:wght@500;600&amp;display=swap">
<style>
{APP_CSS}{EXTRA_CSS}</style>
</helmet>
<div data-root="1" class="app" data-theme="{{{{theme}}}}" data-palette="{{{{palette}}}}" style="min-height: {h}px; background: var(--bg); color: var(--text); font-family: Inter, system-ui, sans-serif; font-size: 14px; line-height: 1.45;">
{body}
</div>
</x-dc>
<script type="text/x-dc" data-dc-script data-props='{props}'>
class Component extends DCLogic {{
  renderVals() {{
    return {{ theme: this.props.theme ?? 'light', palette: this.props.palette ?? 'violet' }};
  }}
}}
</script>
</body>
</html>
"""


def main() -> None:
    canvas_path = HERE / "canvas.json"
    c = json.loads(canvas_path.read_text(encoding="utf-8"))
    for key in [k for k in c["boards"] if k.startswith("Server")]:
        del c["boards"][key]
    c["order"] = [k for k in c["order"] if not k.startswith("Server")]
    c["notes"] = {k: v for k, v in c["notes"].items() if not k.startswith("server")}
    for old in HERE.glob("Server*.dc.html"):
        old.unlink()

    x_a, y = 1600, 0
    c["notes"]["server-intro"] = {
        "x": x_a, "y": -640, "w": 1280, "size": "l", "fill": "blue",
        "text": "Server version (C4). Each row is one screen. LEFT = Option A: follows the plan and today’s look. "
                "RIGHT = Option B. The note at the end of each row lists what B changes. Pick A or B for each row. "
                "Shown as the admin (zain); the desktop app stays exactly as it is today."}
    for key, label, h, (body_a, w_a, title_a), (body_b, w_b, title_b), diff in ROWS:
        x_b = x_a + w_a + 80
        c["notes"][f"server-{key}-title"] = {"kind": "title1", "x": x_a, "y": y - 260, "text": label, "w": 240, "maxW": w_a + 80 + w_b}
        c["notes"][f"server-{key}-diff"] = {"x": x_b + w_b + 80, "y": y, "w": 420, "size": "m", "fill": "orange", "text": diff}
        for side, body, w, x, title in (("A", body_a, w_a, x_a, title_a), ("B", body_b, w_b, x_b, title_b)):
            name = f"Server-{key}-{side}.dc.html"
            (HERE / name).write_text(board_file(title, body, w, h), encoding="utf-8", newline="\n")
            c["boards"][name] = {"x": x, "y": y, "w": w, "h": h, "title": title}
            c["order"].append(name)
        y += h + 120 + 260
    canvas_path.write_text(json.dumps(c, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print("boards:", [k for k in c["order"] if k.startswith("Server")])


if __name__ == "__main__":
    main()
