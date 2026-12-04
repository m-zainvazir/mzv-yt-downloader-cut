"""UI smoke run of the SERVER profile (PLAN §18): log-in page, log in, a download arriving in the browser, log out.

Demo engine + headless Chrome (the PC's own, via Playwright). Everything it writes stays in data/ui-run-server
and data/ui-shots. Usage: .venv\\Scripts\\python.exe scripts\\ui_server_smoke.py [--headed]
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
RUN = ROOT / "data" / "ui-run-server"
SHOTS = ROOT / "data" / "ui-shots"
shutil.rmtree(RUN, ignore_errors=True)
(RUN / "tmp").mkdir(parents=True, exist_ok=True)
SHOTS.mkdir(parents=True, exist_ok=True)
os.environ.update({"MZV_DATA_DIR": str(RUN / "data"), "MZV_DEMO_DELAY": "0.05", "MZV_NO_NOTIFY": "1",
                   "TEMP": str(RUN / "tmp"), "TMP": str(RUN / "tmp")})
sys.path.insert(0, str(ROOT))

import uvicorn  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

from engine.config import ensure_dirs  # noqa: E402
from engine.deploy import Deploy  # noqa: E402
from engine.server import create_app  # noqa: E402
from engine.users import Users  # noqa: E402

DEMO = "https://www.youtube.com/playlist?list=PLdemo42StudyMix"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main() -> int:
    ensure_dirs()
    users = Users()
    users.add("zain", "admin-password", admin=True)
    users.add("anna", "anna-password")
    users.close()
    port = free_port()
    base = f"http://localhost:{port}"
    deploy = Deploy(profile="server", auth="accounts", delivery="browser", host="127.0.0.1", port=port, public_url=base)
    app = create_app("s" * 43, port, demo=True, deploy=deploy)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", lifespan="on"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)

    errors: list[str] = []
    shots: list[str] = []
    checks: list[str] = []
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(str(RUN / "profile"), channel="chrome", headless="--headed" not in sys.argv,
                                                   viewport={"width": 1440, "height": 1000}, accept_downloads=True)
        page = ctx.new_page()
        page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type in ("error", "warning") else None)
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))

        def shot(name: str) -> None:
            path = SHOTS / f"server-{name}.png"
            page.screenshot(path=str(path), full_page=False)
            shots.append(path.name)

        page.goto(base + "/")
        page.wait_for_url("**/login")
        shot("1-login")
        checks.append("opening the app goes to the log-in page")

        page.fill("#n", "anna")
        page.fill("#p", "not-her-password")
        page.click("#b")
        page.wait_for_selector("#msg:has-text('Wrong username or password')")
        shot("2-wrong-password")
        checks.append("a wrong password is refused with a message")

        page.fill("#p", "anna-password")
        page.click("#b")
        page.wait_for_selector(".topbar")
        checks.append("logging in opens the app")

        page.wait_for_selector("button[aria-haspopup=menu]:has-text('anna')")
        page.click("button[aria-label=Settings]")
        page.wait_for_selector("[role=dialog][aria-label=Settings]")
        assert page.locator("[role=tablist]").count() == 0, "a member sees no Settings tabs"
        assert page.locator("text=To this browser’s download folder").count() == 1
        shot("3-member-settings")
        page.click("[role=dialog][aria-label=Settings] button[aria-label='Close settings']")
        checks.append("a member's Settings has no tabs and says files come to the browser")

        page.fill("#mzv-links", DEMO)
        page.click("button:has-text('Fetch')")
        page.wait_for_function("document.querySelectorAll('.tgrid.row').length >= 5", timeout=15000)
        page.wait_for_function("!document.body.innerText.includes('checking subtitles')", timeout=15000)
        shot("4-list")
        with page.expect_download(timeout=60000) as dl:
            page.click(".tgrid.row >> nth=1 >> button:has-text('Download')")
        target = RUN / "received" / dl.value.suggested_filename
        dl.value.save_as(str(target))
        assert target.stat().st_size > 1000, target
        checks.append(f"the finished file arrives in the browser ({dl.value.suggested_filename})")

        app.state.health.failed("Sign in to confirm you’re not a bot")
        page.wait_for_selector("text=YouTube is blocking this server right now")
        assert page.locator("text=If it lasts all day").count() == 1  # the member's wording
        shot("5-blocked")
        app.state.health.failed("HTTP Error 429: Too Many Requests")
        page.wait_for_selector("text=YouTube is limiting this server right now")
        app.state.health.worked()
        page.wait_for_selector("text=YouTube is limiting this server right now", state="detached")
        checks.append("the YouTube-blocked banner comes and goes with YouTube (bot check and rate limit)")

        # a download that finishes while no tab is open waits for a Save click
        ids = [it["id"] for it in page.request.get(base + "/api/list").json()["items"] if it["status"] != "unavailable"]
        page.goto("about:blank")
        job_id = page.request.post(base + "/api/jobs", data={"ids": [ids[2]]}).json()["jobs"][0]["id"]
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            job = [j for j in page.request.get(base + "/api/jobs").json()["jobs"] if j["id"] == job_id][0]
            if job["status"] in ("done", "failed"):
                break
            time.sleep(0.2)
        assert job["status"] == "done" and job["waiting"], job
        page.goto(base + "/")
        page.wait_for_selector(".toast:has-text('finished while this tab was closed')")
        page.click(".toast button:has-text('Open Downloads')")
        page.wait_for_selector("text=1 file finished while this tab was closed.")
        shot("6-waiting")
        with page.expect_download(timeout=30000) as dl:
            page.click("aside button:has-text('Save it')")
        assert dl.value.suggested_filename
        page.wait_for_selector("aside >> text=Saved by this browser")
        page.click("aside button[aria-label='Close downloads']")
        checks.append("a file that finished with the tab closed waits, then saves with one click")

        page.click("button[aria-haspopup=menu]")
        shot("7-menu")
        page.click("[role=menuitem]:has-text('Change password')")
        page.fill("#pw-old", "anna-password")
        page.fill("#pw-new", "anna-new-password")
        page.click("[aria-label='Change password'] button:has-text('Change password')")
        page.wait_for_selector("text=Password changed.")
        page.click("[aria-label='Change password'] button:has-text('Done')")
        page.click("button[aria-haspopup=menu]")
        page.click("[role=menuitem]:has-text('Log out')")
        page.wait_for_url("**/login")
        checks.append("the name menu changes the password and logs out")

        page.fill("#n", "zain")
        page.fill("#p", "admin-password")
        page.click("#b")
        page.wait_for_selector(".topbar")
        page.click("button[aria-label=Settings]")
        page.click("[role=tab]:has-text('Server')")
        page.wait_for_selector("text=Files waiting on the server")
        shot("8-admin-server")
        page.click("[role=tab]:has-text('People')")
        page.fill("#np-n", "sara")
        page.click("button:has-text('Make one')")
        assert len(page.input_value("#np-p")) == 14
        page.click("form button:has-text('Add')")
        page.wait_for_selector("text=Added sara.")
        shot("9-admin-people")
        page.click("div:has(> div > span > span:text-is('sara')) >> button:has-text('Remove')")
        page.click("[role=alertdialog] button:has-text('Remove')")
        page.wait_for_selector("text=sara was removed.")
        checks.append("the admin sees Settings tabs, the server's state, and adds and removes a person")

        # the session ends (e.g. the admin logs her out): the open page goes back to log-in by itself
        page.goto(base + "/logout")
        page.wait_for_url("**/login")
        page.goto(base + "/")
        page.wait_for_url("**/login")
        checks.append("after logging out, the app needs a log-in again")
        ctx.close()
    server.should_exit = True

    for c in checks:
        print("ok:", c)
    print("screenshots:", ", ".join(shots))
    # Demo videos don't exist on YouTube, so the embedded player's 404s and origin warnings are expected.
    expected = ("Failed to load resource", "postMessage", "powerPreference")
    real = [e for e in errors if not any(x in e for x in expected)]
    for e in real[:20]:
        print("  ", e)
    print("unexpected errors:", len(real))
    return 1 if real else 0


if __name__ == "__main__":
    raise SystemExit(main())
