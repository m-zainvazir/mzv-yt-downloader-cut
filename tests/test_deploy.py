"""C1 (PLAN §18): deployment settings, and the server profile switching off the Windows-only parts."""
from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from engine.config import COOKIE_NAME
from engine.deploy import Deploy, DeployError, load
from engine.server import create_app

SECRET = "c" * 43
PUBLIC = "https://mzv-yt.duckdns.org"
DEMO_TEXT = "https://www.youtube.com/playlist?list=PLdemo42StudyMix"


# ---------------------------------------------------------------- reading MZV_* settings

def test_no_settings_is_the_desktop_app():
    d = load({})
    assert (d.profile, d.auth, d.delivery, d.host, d.port) == ("desktop", "local", "folder", "127.0.0.1", 47815)
    assert d.desktop and d.yt_proxy is None and d.keep_hours == 24 and d.disk_limit_gb == 20
    assert d.public()["features"] == {"pickers": True, "open_folder": True, "fonts": True, "browsers": True,
                                      "notify": True}


def test_server_defaults():
    d = load({"MZV_PROFILE": "server", "MZV_PUBLIC_URL": PUBLIC})
    assert (d.auth, d.delivery, d.host, d.port) == ("accounts", "browser", "0.0.0.0", 8080)
    assert d.secure_cookies and not d.desktop
    assert d.is_trusted_proxy("172.18.0.5") and not d.is_trusted_proxy("203.0.113.9")


def test_header_log_in_needs_its_header_name():
    with pytest.raises(DeployError, match="MZV_AUTH_HEADER"):
        load({"MZV_PROFILE": "server", "MZV_PUBLIC_URL": PUBLIC, "MZV_AUTH": "header"})
    d = load({"MZV_PROFILE": "server", "MZV_PUBLIC_URL": PUBLIC, "MZV_AUTH": "header",
              "MZV_AUTH_HEADER": "Tailscale-User-Login", "MZV_TRUSTED_PROXIES": "100.64.0.0/10"})
    assert d.auth_header == "Tailscale-User-Login" and d.is_trusted_proxy("100.101.1.2")
    assert not d.is_trusted_proxy("127.0.0.1")
    with pytest.raises(DeployError, match="isn't an IP address"):
        load({"MZV_TRUSTED_PROXIES": "my-proxy"})


@pytest.mark.parametrize("env, message", [
    ({"MZV_PROFILE": "cloud"}, "MZV_PROFILE='cloud' isn't valid"),
    ({"MZV_AUTH": "pin"}, "MZV_AUTH='pin' isn't valid"),
    ({"MZV_PORT": "abc"}, "isn't a number"),
    ({"MZV_PORT": "70000"}, "65535 or less"),
    ({"MZV_KEEP_HOURS": "0"}, "more than 0"),
    ({"MZV_HOST": "0.0.0.0"}, "only listens on this PC"),
    ({"MZV_YT_PROXY": "myhome:1080"}, "socks5://"),
    ({"MZV_PUBLIC_URL": "mzv-yt.duckdns.org"}, "should look like https://"),
    ({"MZV_PROFILE": "server", "MZV_AUTH": "local", "MZV_PUBLIC_URL": PUBLIC}, "only works with the desktop shortcut"),
    ({"MZV_PROFILE": "server", "MZV_DELIVERY": "folder", "MZV_PUBLIC_URL": PUBLIC}, "MZV_DELIVERY=browser"),
    ({"MZV_PROFILE": "server"}, "Set MZV_PUBLIC_URL"),
])
def test_wrong_settings_explain_themselves(env, message):
    with pytest.raises(DeployError, match=message.replace("(", r"\(").replace("?", r"\?")):
        load(env)


def test_values_are_read_and_tidied():
    d = load({"MZV_PROFILE": "Desktop", "MZV_DELIVERY": "browser", "MZV_PORT": "5000",
              "MZV_PUBLIC_URL": "https://Example.org/", "MZV_ALLOWED_HOSTS": "a.lan:5000, b.lan",
              "MZV_YT_PROXY": "socks5://100.64.0.2:1080", "MZV_KEEP_HOURS": "6", "MZV_DISK_LIMIT_GB": "2.5"})
    assert d.delivery == "browser" and d.port == 5000 and d.public_url == "https://Example.org"
    assert d.allowed_hosts() == {"127.0.0.1:5000", "localhost:5000", "example.org", "a.lan:5000", "b.lan"}
    assert "https://example.org" in d.allowed_origins() and "http://b.lan" in d.allowed_origins()
    assert d.yt_proxy == "socks5://100.64.0.2:1080" and d.keep_hours == 6 and d.disk_limit_gb == 2.5


# ---------------------------------------------------------------- the server profile

# These C1 tests use the desktop key on a server profile; log-in itself is tested in tests/test_login.py.
SERVER = Deploy(profile="server", auth="local", delivery="browser", host="0.0.0.0", port=8080, public_url=PUBLIC)


@pytest.fixture()
def server():
    app = create_app(SECRET, 8080, demo=True, deploy=SERVER)
    with TestClient(app, base_url=PUBLIC) as c:
        c.cookies.set(COOKIE_NAME, SECRET)
        yield c


def test_public_address_is_allowed_and_others_are_not(server):
    assert server.get("/api/ping").status_code == 200
    assert server.get("/api/ping", headers={"host": "evil.example"}).status_code == 403
    assert server.get("/api/ping", headers={"host": "localhost:8080"}).status_code == 200  # Docker health check
    r = server.post("/api/list/clear", headers={"origin": "https://evil.example"})
    assert r.status_code == 403
    assert server.post("/api/list/clear", headers={"origin": PUBLIC}).status_code == 200


def test_engine_info_tells_the_page_what_it_can_show(server):
    d = server.get("/api/engine").json()["deploy"]
    assert d["profile"] == "server" and d["delivery"] == "browser"
    assert not any(d["features"].values())


@pytest.mark.parametrize("method, path, body", [
    ("post", "/api/pick-folder", {}),
    ("post", "/api/pick-file", {"what": "cookies"}),
    ("get", "/api/browsers", None),
    ("post", "/api/open-folder", {"path": "C:\\"}),
])
def test_windows_helpers_are_off_on_a_server(server, method, path, body):
    r = getattr(server, method)(path, **({"json": body} if body is not None else {}))
    assert r.status_code == 404 and "desktop app" in r.json()["error"]


def test_installed_fonts_are_not_listed_on_a_server(server):
    assert server.get("/api/fonts").json() == {"fonts": []}


def test_server_downloads_go_to_the_browser_whatever_settings_say(server):
    server.put("/api/settings", json={"save": "folder", "folder": "D:\\never-used"})
    server.post("/api/resolve", json={"text": DEMO_TEXT})
    deadline = time.monotonic() + 10
    while server.get("/api/list").json()["resolving"] and time.monotonic() < deadline:
        time.sleep(0.05)
    r = server.post("/api/jobs", json={"ids": ["demoVideo02"]})
    assert r.status_code == 200 and "comes to this browser" in r.json()["message"]
    job_id = r.json()["jobs"][0]["id"]
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        (job,) = [j for j in server.get("/api/jobs").json()["jobs"] if j["id"] == job_id]
        if job["status"] in ("done", "failed"):
            break
        time.sleep(0.1)
    assert job["status"] == "done", job["error"]
    assert job["via_browser"] and job["waiting"] and job["expires"] > time.time() + 23 * 3600
    assert job["dest_dir"] == "" and all("/" not in f and "\\" not in f for f in job["files"])  # no server paths
    assert (app_jobs := server.app.state.jobs) and "outbox" in app_jobs._jobs[job_id]["dest_dir"]
    files = server.post(f"/api/deliveries/{job_id}/claim").json()["files"]
    (job,) = [j for j in server.get("/api/jobs").json()["jobs"] if j["id"] == job_id]
    assert not job["waiting"]  # handed to a tab
    got = server.get(files[0]["url"])
    assert got.status_code == 200 and "attachment" in got.headers["content-disposition"]


def test_desktop_is_unchanged():
    app = create_app(SECRET, 47815, demo=True, deploy=Deploy())
    with TestClient(app, base_url="http://127.0.0.1:47815") as c:
        c.cookies.set(COOKIE_NAME, SECRET)
        assert c.get("/api/ping", headers={"host": "mzv-yt.duckdns.org"}).status_code == 403
        assert all(c.get("/api/engine").json()["deploy"]["features"].values())
