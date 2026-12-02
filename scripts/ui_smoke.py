"""UI smoke run: demo engine + headless Chrome (the PC's own Chrome via Playwright).

Everything it writes stays in data/: its own data folder, the browser profile, temp files, screenshots.
Usage: .venv\\Scripts\\python.exe scripts\\ui_smoke.py [--headed]
"""
from __future__ import annotations

import os
import shutil
import socket
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "data" / "ui-run"
SHOTS = ROOT / "data" / "ui-shots"
shutil.rmtree(RUN, ignore_errors=True)
(RUN / "tmp").mkdir(parents=True, exist_ok=True)
SHOTS.mkdir(parents=True, exist_ok=True)
os.environ.update({"MZV_DATA_DIR": str(RUN / "data"), "MZV_DEMO_DELAY": "0.05", "MZV_NO_NOTIFY": "1",
                   "TEMP": str(RUN / "tmp"), "TMP": str(RUN / "tmp")})
sys.path.insert(0, str(ROOT))

import uvicorn  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

from engine.config import COOKIE_NAME, ensure_dirs  # noqa: E402
from engine.server import create_app  # noqa: E402

SECRET = "u" * 43
DEMO = ("https://www.youtube.com/playlist?list=PLdemo42StudyMix\n"
        "https://www.youtube.com/watch?v=demoExtra01&list=PLdemo77Travel\n"
        "https://www.youtube.com/shorts/demoVideo09")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main() -> int:
    ensure_dirs()
    port = free_port()
    app = create_app(SECRET, port, demo=True)
    app.state.settings.update({"folder": str(RUN / "downloads"), "save": "folder"})  # never the real Downloads folder
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", lifespan="on"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    base = f"http://127.0.0.1:{port}"
    errors: list[str] = []
    shots: list[str] = []
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(str(RUN / "profile"), channel="chrome", headless="--headed" not in sys.argv,
                                                   viewport={"width": 1440, "height": 1000})
        ctx.add_cookies([{"name": COOKIE_NAME, "value": SECRET, "url": base}])
        page = ctx.new_page()
        page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type in ("error", "warning") else None)
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))

        def shot(name: str) -> None:
            path = SHOTS / f"{name}.png"
            page.screenshot(path=str(path), full_page=False)
            shots.append(path.name)

        page.goto(base + "/")
        page.wait_for_selector(".topbar")
        page.fill("#mzv-links", DEMO)
        page.click("button:has-text('Fetch')")
        page.wait_for_function("document.querySelectorAll('.tgrid.row').length >= 11", timeout=15000)
        page.wait_for_function("!document.body.innerText.includes('checking subtitles')", timeout=15000)
        shot("1-table-light")

        page.click(".tgrid.row >> nth=2 >> .pick >> nth=0")  # quality of 3rd row
        page.wait_for_selector(".pop")
        shot("2-quality-popover")
        page.click(".pop .qrow:has(span:text-is('1080p'))")
        page.click(".tgrid.row >> nth=2 >> .pick >> nth=1")  # subtitles
        page.wait_for_selector(".pop")
        shot("3-subs-popover")
        page.keyboard.press("Escape")
        page.click(".tgrid.row >> nth=2 >> [aria-label^='Trim']")
        page.wait_for_selector(".pop .strip")
        page.fill(".pop input[placeholder='HH:MM:SS'] >> nth=0", "00:01:12")
        page.fill(".pop input[placeholder='HH:MM:SS'] >> nth=1", "00:04:15")
        page.wait_for_timeout(300)
        shot("4-trim-popover")
        page.click(".pop button:has-text('Apply')")
        page.wait_for_timeout(300)
        shot("5-table-after-edits")

        # real (demo) downloads: one row, then two ticked rows together
        page.click(".tgrid.row >> nth=2 >> button:has-text('Download')")
        page.click(".tgrid.row >> nth=4 >> input[type=checkbox]")
        page.click(".tgrid.row >> nth=5 >> input[type=checkbox]")
        page.click("button:has-text('Download 2')")
        page.wait_for_timeout(700)
        shot("5b-downloading")
        page.wait_for_function("document.querySelectorAll('.tgrid.row .tag.ok').length >= 3", timeout=30000)
        shot("5c-saved")
        page.click("button:has-text('Downloads ·')")
        page.wait_for_selector("aside[aria-label='Downloads']")
        page.click("aside .seg:has-text('History')")
        page.wait_for_timeout(200)
        shot("5d-history")
        page.keyboard.press("Escape")
        saved = sorted(p.name for p in (RUN / "downloads").glob("*"))
        print("files saved:", saved)

        page.click("button.seg.big:has-text('Studio')")
        page.wait_for_selector(".lrow")
        page.click(".lrow-btn >> nth=2")
        page.wait_for_timeout(600)
        shot("6-studio-single")
        page.click(".lrow >> nth=0 >> input[type=checkbox]")
        page.click(".lrow >> nth=1 >> input[type=checkbox]")
        page.click(".lrow >> nth=3 >> input[type=checkbox]")
        page.wait_for_timeout(300)
        shot("7-studio-batch")

        page.click("[aria-label='Settings']")
        page.wait_for_selector("[aria-label='Settings'][role='dialog']")
        shot("8-settings")
        page.click("[role='dialog'] .seg:has-text('Teal')")
        page.click("[role='dialog'] .seg:has-text('Dark')")
        page.click("[role='dialog'] .seg:has-text('Large')")
        page.click("[role='dialog'] button:has-text('Done')")
        page.wait_for_timeout(300)
        shot("9-studio-teal-dark-large")
        page.click("button.seg.big:has-text('Table')")
        page.wait_for_timeout(300)
        shot("10-table-teal-dark-large")

        # channel paging
        page.fill("#mzv-links", "https://www.youtube.com/@QuietHours")
        page.click("button:has-text('Fetch')")
        page.wait_for_selector("button:has-text('Load 50 more')", timeout=15000)
        shot("11-channel-first-15")
        page.click("button:has-text('Load 50 more')")
        page.wait_for_function("document.querySelectorAll('.tgrid.row').length >= 65", timeout=15000)

        # long list: 315 videos, then time "select all" and a bulk quality change
        for n in range(115, 316, 50):
            page.click("button:has-text('Load 50 more')")
            page.wait_for_function(f"document.querySelectorAll('.tgrid.row').length >= {n}", timeout=20000)
        rows = page.eval_on_selector_all(".tgrid.row", "els => els.length")
        t0 = time.perf_counter()
        page.click(".tgrid.head input[type=checkbox]")
        page.wait_for_function(f"document.querySelectorAll('.tgrid.row.is-sel').length === {rows}")
        select_ms = (time.perf_counter() - t0) * 1000
        t0 = time.perf_counter()
        page.click("button.pick[aria-label^='Quality to apply']")
        page.click(".pop .qrow:has(span:text-is('320 kbps'))")
        page.click("button:has-text('Apply')")
        page.wait_for_function(f"[...document.querySelectorAll('.tgrid.row .pick span')].filter(s => s.textContent === 'MP3 · 320 kbps').length === {rows}")
        bulk_ms = (time.perf_counter() - t0) * 1000
        print(f"long list: {rows} rows · select all {select_ms:.0f} ms · set 320 kbps for all {bulk_ms:.0f} ms")
        page.click(".tgrid.head input[type=checkbox]")

        # every colour, light and dark, in both layouts
        for layout in ("Table", "Studio"):
            page.click(f"button.seg.big:has-text('{layout}')")
            for theme in ("light", "dark"):
                for palette in ("Blue", "Violet", "Teal"):
                    page.click(f"[aria-label='{palette} colours']")
                    want_dark = theme == "dark"
                    if (page.get_attribute(".app", "data-theme") == "dark") != want_dark:
                        page.click("[aria-label^='Switch to']")
                    page.wait_for_timeout(150)
                    shot(f"m-{layout.lower()}-{palette.lower()}-{theme}")
        ctx.close()
    server.should_exit = True
    print("rows after Load more:", rows)
    print("screenshots:", ", ".join(shots))
    print("browser errors:", len(errors))
    for e in errors[:20]:
        print("  ", e)
    # Demo videos don't exist on YouTube, so the embedded player's 404s and origin warnings are expected.
    expected = ("Failed to load resource", "postMessage", "powerPreference")  # from YouTube's embedded player
    real = [e for e in errors if not any(x in e for x in expected)]
    print("unexpected errors:", len(real))
    return 1 if real else 0


if __name__ == "__main__":
    raise SystemExit(main())
