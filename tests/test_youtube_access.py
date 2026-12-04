"""C6 (PLAN §18): getting through to YouTube from a server.

The proxy switch (MZV_YT_PROXY), the PO-token helper (MZV_POT_URL), block messages worded for a server,
and yt-dlp updates kept in data/pylib.
"""
from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from importlib.metadata import PackageNotFoundError, version

from engine import pylib, updater
from engine.config import COOKIE_NAME
from engine.deploy import Deploy, DeployError, load
from engine.health import YouTubeHealth
from engine.server import create_app, make_backend
from engine.settings import SettingsStore
from engine.youtube import SERVER_BLOCKED, block_reason, friendly_error

try:
    PLUGIN = version(updater.POT_PLUGIN)  # only installed in the server image
except PackageNotFoundError:
    PLUGIN = None

SECRET = "y" * 43
PUBLIC = "https://mzv-yt.duckdns.org"
SERVER = Deploy(profile="server", auth="local", delivery="browser", host="0.0.0.0", port=8080, public_url=PUBLIC)
DEMO_TEXT = "https://www.youtube.com/playlist?list=PLdemo42StudyMix"
BOT = "ERROR: [youtube] demoVideo02: Sign in to confirm you’re not a bot. This helps protect our community."
RATE = "ERROR: [youtube] demoVideo02: HTTP Error 429: Too Many Requests"


# ---------------------------------------------------------------- settings

def test_proxy_and_helper_settings():
    d = load({"MZV_PROFILE": "server", "MZV_PUBLIC_URL": PUBLIC, "MZV_YT_PROXY": "socks5://warp:1080",
              "MZV_POT_URL": "http://bgutil:4416/"})
    assert d.yt_proxy == "socks5://warp:1080" and d.pot_url == "http://bgutil:4416"
    assert load({}).pot_url is None and load({}).yt_proxy is None
    with pytest.raises(DeployError, match="MZV_POT_URL"):
        load({"MZV_POT_URL": "bgutil:4416"})
    with pytest.raises(DeployError, match="MZV_YT_PROXY"):
        load({"MZV_YT_PROXY": "warp:1080"})


def test_youtube_traffic_uses_the_proxy_and_the_helper(tmp_path):
    settings = SettingsStore(tmp_path / "s.json")
    desktop = make_backend(False, settings, Deploy())()._opts()
    assert "proxy" not in desktop and "extractor_args" not in desktop  # the desktop app is unchanged
    d = Deploy(profile="server", yt_proxy="socks5://warp:1080", pot_url="http://bgutil:4416")
    backend = make_backend(False, settings, d)()
    opts = backend._opts(skip_download=False)
    assert opts["proxy"] == "socks5://warp:1080"
    assert opts["extractor_args"] == {"youtubepot-bgutilhttp": {"base_url": ["http://bgutil:4416"]}}


# ---------------------------------------------------------------- block messages

def test_block_reasons_and_wording():
    assert block_reason(BOT) == "bot" and block_reason(RATE) == "rate"
    assert block_reason("HTTP Error 404: Not Found") is None and block_reason("Video unavailable") is None
    assert "cookies.txt" in friendly_error(BOT) and "limiting requests" in friendly_error(RATE)  # desktop: as before
    assert friendly_error(BOT, server=True) == SERVER_BLOCKED["bot"]
    assert friendly_error(RATE, server=True) == SERVER_BLOCKED["rate"]
    assert "private" in friendly_error("Private video", server=True)  # only blocks are worded differently
    socks = ("\x1b[0;31mERROR:\x1b[0m [youtube] x: Unable to download API page: SocksHTTPSConnection(host='www.youtube"
             ".com', port=443): Failed to establish a new connection")
    assert "through its proxy" in friendly_error(socks, server=True)
    assert "\x1b" not in friendly_error("\x1b[0;31mERROR:\x1b[0m [youtube] abcdefghijk: odd")
    assert friendly_error("\x1b[0;31mERROR:\x1b[0m [youtube] abcdefghijk: odd") == "Couldn’t read this video: odd"


class Bus:
    def __init__(self):
        self.events = []

    def publish(self, kind, data, **_):
        self.events.append((kind, data))


def test_health_remembers_why():
    bus = Bus()
    health = YouTubeHealth(bus, server=True)
    health.failed(RATE)
    assert health.public()["reason"] == "rate" and len(bus.events) == 1
    since = health.public()["since"]
    health.failed(RATE)  # the same again: no new event
    health.failed(BOT)  # now the bot check: same block, new reason
    assert health.public() == {"blocked": True, "since": since, "reason": "bot"} and len(bus.events) == 2
    health.worked()
    assert health.public() == {"blocked": False, "since": None, "reason": None}
    assert health.explain(BOT) == SERVER_BLOCKED["bot"]
    assert "cookies.txt" in YouTubeHealth(bus).explain(BOT)


@pytest.fixture()
def server():
    app = create_app(SECRET, 8080, demo=True, deploy=SERVER)
    with TestClient(app, base_url=PUBLIC) as c:
        c.cookies.set(COOKIE_NAME, SECRET)
        c.post("/api/resolve", json={"text": DEMO_TEXT})
        deadline = time.monotonic() + 10
        while c.get("/api/list").json()["resolving"] and time.monotonic() < deadline:
            time.sleep(0.05)
        yield c


def test_a_limited_server_says_so_on_the_download(server, monkeypatch):
    import engine.demo as demo
    from yt_dlp.utils import DownloadError

    def refuse(self, *a, **k):
        raise DownloadError(RATE)

    monkeypatch.setattr(demo.DemoBackend, "fetch_media", refuse)
    jid = server.post("/api/jobs", json={"ids": ["demoVideo02"]}).json()["jobs"][0]["id"]
    deadline = time.monotonic() + 20
    while (j := [j for j in server.get("/api/jobs").json()["jobs"] if j["id"] == jid][0])["status"] != "failed":
        assert time.monotonic() < deadline, j
        time.sleep(0.1)
    assert j["error"] == SERVER_BLOCKED["rate"]
    assert server.app.state.health.public()["reason"] == "rate"
    assert server.get("/api/engine").json()["server"]["youtube"]["reason"] == "rate"


# ---------------------------------------------------------------- the PO-token helper in Settings → Server

class Ping(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        body = json.dumps({"server_uptime": 12.3, "version": "1.2.2"}).encode()
        self.send_response(200 if self.path == "/ping" else 404)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def test_settings_show_whether_the_helper_answers():
    helper = ThreadingHTTPServer(("127.0.0.1", 0), Ping)
    threading.Thread(target=helper.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{helper.server_address[1]}"
        for pot_url, reachable in ((url, True), ("http://127.0.0.1:9", False)):
            d = Deploy(profile="server", auth="local", delivery="browser", public_url=PUBLIC, pot_url=pot_url)
            with TestClient(create_app(SECRET, 8080, demo=True, deploy=d), base_url=PUBLIC) as c:
                c.cookies.set(COOKIE_NAME, SECRET)
                pot = c.get("/api/engine").json()["server"]["pot"]
            assert pot["reachable"] is reachable and pot["plugin"] == PLUGIN
            assert pot["version"] == ("1.2.2" if reachable else None)
    finally:
        helper.shutdown()
    with TestClient(create_app(SECRET, 8080, demo=True, deploy=SERVER), base_url=PUBLIC) as c:
        c.cookies.set(COOKIE_NAME, SECRET)
        assert c.get("/api/engine").json()["server"]["pot"] is None  # no helper set: no row


# ---------------------------------------------------------------- yt-dlp updates in data/pylib

def stage(root, version: str) -> None:
    (root / "yt_dlp").mkdir(parents=True)
    info = root / f"yt_dlp-{version}.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: yt-dlp\nVersion: {version}\n", encoding="utf-8")


@pytest.fixture()
def clean_import(monkeypatch):
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.delitem(sys.modules, "yt_dlp", raising=False)  # as at start-up, before anything imports it


def test_a_newer_saved_yt_dlp_is_used(tmp_path, clean_import):
    root = tmp_path / "pylib"
    stage(root, "2099.01.01")
    (tmp_path / "pylib.old").mkdir()  # left over from the last update
    assert pylib.activate(root) == "2099.01.01"
    assert sys.path[0] == str(root) and not (tmp_path / "pylib.old").exists()


def test_an_older_saved_yt_dlp_is_removed(tmp_path, clean_import):
    root = tmp_path / "pylib"
    stage(root, "2000.01.01")  # the image was rebuilt with a newer yt-dlp since
    assert pylib.activate(root) is None
    assert str(root) not in sys.path and not root.exists()
    assert pylib.activate(tmp_path / "nothing") is None


def test_too_late_once_yt_dlp_is_imported(tmp_path, monkeypatch):
    import yt_dlp  # noqa: F401

    monkeypatch.setattr(sys, "path", list(sys.path))
    root = tmp_path / "pylib"
    stage(root, "2099.01.01")
    assert pylib.activate(root) is None and str(root) not in sys.path and root.exists()


def test_update_installs_into_pylib_and_swaps_only_when_pip_works(tmp_path, monkeypatch):
    root = tmp_path / "pylib"
    stage(root, "2026.01.01")
    calls = []

    def fake_pip(cmd, ok=True, **_):
        calls.append(cmd)
        target = cmd[cmd.index("--target") + 1]
        if ok:
            stage(__import__("pathlib").Path(target), "2026.12.01")
        return subprocess.CompletedProcess(cmd, 0 if ok else 1, "", "" if ok else "network down")

    monkeypatch.setattr(pylib.subprocess, "run", lambda cmd, **k: fake_pip(cmd, ok=False))
    ok, out = updater.upgrade(target=root)
    assert not ok and "network down" in out
    assert pylib.staged_version(root) == "2026.01.01" and not (tmp_path / "pylib.new").exists()  # untouched

    monkeypatch.setattr(pylib.subprocess, "run", lambda cmd, **k: fake_pip(cmd))
    ok, _ = updater.upgrade(pre=True, target=root)
    assert ok and pylib.staged_version(root) == "2026.12.01"
    assert pylib.staged_version(tmp_path / "pylib.old") == "2026.01.01"  # removed at the next start
    cmd = calls[-1]
    assert cmd[:3] == [sys.executable, "-m", "pip"] and "--pre" in cmd and updater.PACKAGE in cmd
    assert (updater.POT_PLUGIN in cmd) == bool(PLUGIN)  # only updated where it's installed (the server image)


def test_update_now_on_a_server_targets_pylib(monkeypatch):
    seen = []

    def fake(pre=False, force=False, target=None):
        seen.append(target)
        return {"updated": False, "version": "2026.11.02", "latest": "2026.11.02", "message": "Newest."}

    monkeypatch.setattr(updater, "check_and_update", fake)
    for deploy, target in ((SERVER, pylib.PYLIB), (Deploy(), None)):
        c = TestClient(create_app(SECRET, 8080 if target else 47815, demo=False, deploy=deploy),
                       base_url=PUBLIC if target else "http://127.0.0.1:47815")
        c.cookies.set(COOKIE_NAME, SECRET)
        assert c.post("/api/engine/update", json={"pre": False}).status_code == 200
        assert seen[-1] == target
