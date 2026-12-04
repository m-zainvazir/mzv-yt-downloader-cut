"""C7 (PLAN §18): the real server set-up (deploy/), tested on this PC in Docker.

Starts the Compose project "mzv-test": the app image, the PO-token helper and Caddy on https://localhost:8443
(Caddy's own test certificate, demo videos, no DuckDNS). Then checks it in Chrome and from inside the
container, and finally removes the project's containers, network and volumes (--keep leaves it running).

Usage:  .venv\\Scripts\\python.exe scripts\\docker_smoke.py [--keep] [--headed] [--no-update]
Needs Docker Desktop and the image built first:
  docker buildx build --builder mzv-builder --load -t mzv-yt-downloader:local -f deploy/Dockerfile .
Only touches things named mzv-test; other Docker projects are left alone. Screenshots go to data/ui-shots.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
RUN = ROOT / "data" / "ui-run-docker"
SHOTS = ROOT / "data" / "ui-shots"
BASE = "https://localhost:8443"
DEMO = "https://www.youtube.com/playlist?list=PLdemo42StudyMix"
ENV = dict(os.environ, MZV_DOMAIN="localhost", HTTP_PORT="8088", HTTPS_PORT="8443", COMPOSE_PROFILES="caddy",
           MSYS_NO_PATHCONV="1")
COMPOSE = ["docker", "compose", "-p", "mzv-test", "-f", str(ROOT / "deploy" / "compose.yaml"),
           "-f", str(ROOT / "deploy" / "compose.test.yaml")]
VIDEO = "https://www.youtube.com/watch?v=jNQXAC9IVRw"  # "Me at the zoo": short, always up


def sh(args: list[str], stdin: str | None = None, check: bool = True, timeout: float = 600) -> str:
    proc = subprocess.run(args, input=stdin, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          env=ENV, timeout=timeout)
    if check and proc.returncode != 0:
        raise RuntimeError(f"{' '.join(args[-4:])} failed:\n{proc.stdout[-1500:]}\n{proc.stderr[-1500:]}")
    return proc.stdout


def compose(*args: str, **kw) -> str:
    return sh(COMPOSE + list(args), **kw)


def in_app(code: str, timeout: float = 600) -> str:
    return compose("exec", "-T", "app", "python", "-c", code, timeout=timeout)


def app_state() -> tuple[int, str]:
    cid = compose("ps", "-q", "app").strip()
    out = sh(["docker", "inspect", "-f", "{{.RestartCount}} {{.State.StartedAt}} {{.State.Health.Status}}", cid]).split()
    return int(out[0]), out[1] + " " + out[2]


def wait_healthy(timeout: float = 120) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if app_state()[1].endswith("healthy") and not app_state()[1].endswith("unhealthy"):
                return
        except (RuntimeError, IndexError, ValueError):
            pass
        time.sleep(1)
    raise AssertionError("the app didn't become healthy:\n" + compose("logs", "--tail", "60", "app", check=False))


def http_status(url: str) -> tuple[int, str]:
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None

    try:
        with urllib.request.build_opener(NoRedirect).open(url, timeout=10) as r:
            return r.status, r.headers.get("Location", "")
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Location", "")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    shutil.rmtree(RUN, ignore_errors=True)
    RUN.mkdir(parents=True)
    SHOTS.mkdir(parents=True, exist_ok=True)
    checks: list[str] = []
    notes: list[str] = []
    errors: list[str] = []
    compose("down", "-v", check=False)
    try:
        compose("up", "-d", "--no-build", "--wait", "--wait-timeout", "180", timeout=900)
        wait_healthy()
        checks.append("the stack starts (app, PO-token helper, Caddy) and the app reports healthy")

        compose("exec", "-T", "app", "python", "-m", "engine.users", "add", "zain", "--admin", "--password-stdin",
                stdin="admin-password-1\n")
        compose("exec", "-T", "app", "python", "-m", "engine.users", "add", "anna", "--password-stdin",
                stdin="anna-password-1\n")
        assert "zain" in compose("exec", "-T", "app", "python", "-m", "engine.users", "list")
        checks.append("accounts are added from the command line (python -m engine.users add … --password-stdin)")

        status, location = http_status("http://localhost:8088/")
        assert status in (301, 308) and location.startswith("https://"), (status, location)
        checks.append(f"plain HTTP is sent to HTTPS ({status})")

        with sync_playwright() as p:
            ctx = p.chromium.launch_persistent_context(
                str(RUN / "profile"), channel="chrome", headless="--headed" not in sys.argv, ignore_https_errors=True,
                viewport={"width": 1440, "height": 1000}, accept_downloads=True)
            page = ctx.new_page()
            page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
            page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)

            def shot(name: str) -> None:
                page.screenshot(path=str(SHOTS / f"docker-{name}.png"))

            page.goto(BASE + "/")
            page.wait_for_url("**/login")
            page.fill("#n", "zain")
            page.fill("#p", "admin-password-1")
            page.click("#b")
            page.wait_for_selector(".topbar")
            cookie = [c for c in ctx.cookies() if c["name"] == "mzv_session"][0]
            assert cookie["secure"] and cookie["httpOnly"], cookie
            shot("1-app")
            checks.append("log-in works through Caddy over HTTPS, with a Secure, HttpOnly session cookie")

            page.fill("#mzv-links", DEMO)
            page.click("button:has-text('Fetch')")
            page.wait_for_function("document.querySelectorAll('.tgrid.row').length >= 5", timeout=30000)
            page.wait_for_function("!document.body.innerText.includes('checking subtitles')", timeout=30000)
            with page.expect_download(timeout=120000) as dl:
                page.click(".tgrid.row >> nth=1 >> button:has-text('Download')")
            target = RUN / "received" / dl.value.suggested_filename
            dl.value.save_as(str(target))
            assert target.stat().st_size > 1000, target
            checks.append(f"a download is made in the container (FFmpeg) and arrives in the browser "
                          f"({dl.value.suggested_filename}, {target.stat().st_size // 1024} KB)")

            page.click("button[aria-label=Settings]")
            page.click("[role=tab]:has-text('Server')")
            page.wait_for_selector("text=PO-token helper")
            page.wait_for_selector("text=Deno ")
            helper = page.locator("div.srow:has-text('PO-token helper') .tag").inner_text()
            runtimes = page.locator(".note.mono:has-text('yt-dlp')").inner_text()
            shot("2-server-settings")
            assert helper.startswith("Answering"), helper
            checks.append(f"Settings → Server: PO-token helper “{helper}”; {runtimes}")
            page.click("[role=dialog][aria-label=Settings] button[aria-label='Close settings']")

            # Restart from the app = the engine exits; Docker's restart policy starts it again.
            before = app_state()[0]
            r = page.request.post(BASE + "/api/engine/restart")
            assert r.ok, r.text()
            deadline = time.monotonic() + 90
            while app_state()[0] == before:
                assert time.monotonic() < deadline, "Docker didn't restart the app"
                time.sleep(1)
            wait_healthy()
            page.reload()
            page.wait_for_selector(".topbar")  # still logged in: sessions live in /data
            checks.append("“Restart” exits the engine, Docker starts it again, and people stay logged in")

            # A new container (e.g. after an image rebuild) keeps accounts, lists and history: they're in /data.
            compose("up", "-d", "--no-build", "--force-recreate", "--wait", "app", timeout=600)
            wait_healthy()
            page.reload()
            page.wait_for_selector(".topbar")
            assert page.request.get(BASE + "/api/history").json()["items"], "history survived"
            checks.append("a recreated container keeps accounts, sessions and history (the data volume)")

            page.click("button[aria-haspopup=menu]")
            page.click("[role=menuitem]:has-text('Log out')")
            page.wait_for_url("**/login")
            page.fill("#n", "anna")
            page.fill("#p", "anna-password-1")
            page.click("#b")
            page.wait_for_selector(".topbar")
            page.click("button[aria-label=Settings]")
            page.wait_for_selector("[role=dialog][aria-label=Settings]")
            assert page.locator("[role=tablist]").count() == 0
            assert page.request.post(BASE + "/api/engine/restart").status == 403
            checks.append("a member logs in, gets the member Settings, and can't restart the server")
            ctx.close()

        if "--no-update" not in sys.argv:
            # "Update now" on a server: yt-dlp (+ the plugin) into /data/pylib, used after the restart, kept by a
            # new container. Demo mode skips the button, so the same function is called directly here.
            image_ver = in_app("import yt_dlp.version as v; print(v.__version__)").strip()
            result = json.loads(in_app("import json; from engine import updater, pylib; "
                                       "print(json.dumps(updater.check_and_update(pre=True, force=True, target=pylib.PYLIB)))"
                                       ).strip().splitlines()[-1])
            assert result["updated"], result
            compose("restart", "app", timeout=300)
            wait_healthy()
            compose("up", "-d", "--no-build", "--force-recreate", "--wait", "app", timeout=600)
            wait_healthy()
            logs = compose("logs", "app")
            running = in_app("import sys; from engine import pylib; pylib.activate(); import yt_dlp.version as v; "
                             "print(v.__version__, v.__file__)").strip()
            assert "Using yt-dlp" in logs and "/data/pylib/" in running, (running, logs[-800:])
            checks.append(f"“Update now” saves yt-dlp in /data/pylib and a new container uses it "
                          f"({image_ver} → {running.split()[0]})")

        # Real YouTube from inside the container (not demo): Deno + the PO-token helper. Reported, not required:
        # whether YouTube answers depends on this PC's connection today.
        probe = in_app(f"""
import json
from yt_dlp import YoutubeDL
lines = []
class Log:
    def debug(self, m): lines.append(m)
    info = warning = error = debug
opts = {{"quiet": True, "verbose": True, "logger": Log(), "skip_download": True,
        "js_runtimes": {{"deno": {{"path": "/usr/local/bin/deno"}}}},
        "extractor_args": {{"youtubepot-bgutilhttp": {{"base_url": ["http://bgutil:4416"]}}}}}}
try:
    info = YoutubeDL(opts).extract_info("{VIDEO}", download=False)
    result = "worked: " + info["title"] + f" ({{len(info['formats'])}} formats)"
except Exception as e:
    result = "failed: " + str(e).splitlines()[0][:160]
pot = [l for l in lines if "bgutil" in l.lower() or "[pot" in l.lower()]
print(json.dumps({{"result": result, "pot": pot[:6]}}))
""", timeout=300).strip().splitlines()[-1]
        probe = json.loads(probe)
        notes.append(f"real YouTube from the container: {probe['result']}")
        notes.extend(f"  {line[:150]}" for line in probe["pot"])

        tracebacks = compose("logs", "app").count("Traceback")
        notes.append(f"tracebacks in the app's log: {tracebacks}")
    finally:
        if "--keep" not in sys.argv:
            compose("down", "-v", check=False, timeout=300)

    for c in checks:
        print("ok:", c)
    for n in notes:
        print("note:", n)
    real = [e for e in errors if not any(x in e for x in ("Failed to load resource", "postMessage"))]
    for e in real[:20]:
        print("  ", e)
    print("unexpected errors:", len(real))
    return 1 if real else 0


if __name__ == "__main__":
    raise SystemExit(main())
