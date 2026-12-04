"""C3 (PLAN §18): accounts, log-in sessions, the admin's user management and header log-in."""
from __future__ import annotations

import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from engine import users as users_mod
from engine.auth import SESSION_COOKIE, client_ip
from engine.config import DATA_DIR
from engine.deploy import Deploy
from engine.server import create_app
from engine.users import LoginLimiter, UserError, Users, check_password, hash_password
from engine.workspaces import user_dir

PUBLIC = "https://mzv-yt.duckdns.org"
SECRET = "l" * 43
ACCOUNTS = Deploy(profile="server", auth="accounts", delivery="browser", host="0.0.0.0", port=8080, public_url=PUBLIC,
                  trusted_proxies=("127.0.0.1/32",))
HEADER = Deploy(profile="server", auth="header", delivery="browser", host="0.0.0.0", port=8080, public_url=PUBLIC,
                auth_header="Tailscale-User-Login", trusted_proxies=("127.0.0.1/32",))
DEMO_TEXT = "https://www.youtube.com/playlist?list=PLdemo42StudyMix"


def fresh_users() -> Users:
    (DATA_DIR / "users.db").unlink(missing_ok=True)
    return Users()


# ---------------------------------------------------------------- accounts store

def test_passwords_are_hashed_and_checked():
    stored = hash_password("correct horse")
    assert stored.startswith("scrypt$") and "correct horse" not in stored
    assert check_password("correct horse", stored) and not check_password("wrong", stored)
    assert hash_password("same") != hash_password("same")  # salted
    assert not check_password("x", "garbage")


def test_accounts_rules(tmp_path):
    u = Users(tmp_path / "users.db")
    admin = u.add("Zain", "a-long-password", admin=True)
    assert admin == {**admin, "id": "me", "name": "zain", "admin": True}  # first admin takes over the owner's data
    anna = u.add("anna@example.com", "another-password")
    assert anna["id"] == "anna" and not anna["admin"]
    assert u.add("anna", "third-password")["id"] == "anna-2"
    for bad_name in ("a", "Has Space", "x" * 40, "../etc"):
        with pytest.raises(UserError):
            u.add(bad_name, "a-long-password")
    with pytest.raises(UserError, match="at least 8"):
        u.add("ben", "short")
    with pytest.raises(UserError, match="already"):
        u.add("ZAIN", "a-long-password")
    assert u.verify("ZAIN ", "a-long-password")["id"] == "me"
    assert u.verify("zain", "nope") is None and u.verify("nobody", "a-long-password") is None
    with pytest.raises(UserError, match="at least one admin"):
        u.update("me", admin=False)
    with pytest.raises(UserError, match="at least one admin"):
        u.remove("me")
    u.update("anna", disabled=True)
    assert u.verify("anna@example.com", "another-password") is None
    u.close()


def test_sessions(tmp_path):
    u = Users(tmp_path / "users.db")
    u.add("zain", "a-long-password", admin=True)
    u.add("anna", "another-password")
    token = u.new_session("anna")
    assert u.session_user(token) == "anna" and u.session_user("made-up") is None and u.session_user(None) is None
    u.update("anna", password="brand-new-password")  # a new password logs out everywhere
    assert u.session_user(token) is None
    token = u.new_session("anna")
    u.update("anna", disabled=True)
    assert u.session_user(token) is None
    token = u.new_session("me")
    u.end_session(token)
    assert u.session_user(token) is None
    u.close()


def test_login_limiter():
    lim = LoginLimiter(tries=3, window=60)
    for _ in range(3):
        assert lim.wait_seconds("ip:1") == 0
        lim.failed("ip:1", "name:zain")
    assert 0 < lim.wait_seconds("ip:1") <= 61 and lim.wait_seconds("name:zain") > 0
    assert lim.wait_seconds("ip:2") == 0
    lim.succeeded("ip:1")
    assert lim.wait_seconds("ip:1") == 0


def test_real_address_behind_the_proxy():
    def req(peer, xff=None):
        return SimpleNamespace(client=SimpleNamespace(host=peer), headers={"x-forwarded-for": xff} if xff else {})
    d = Deploy(trusted_proxies=("172.16.0.0/12",))
    assert client_ip(req("172.18.0.2", "203.0.113.7"), d) == "203.0.113.7"
    assert client_ip(req("172.18.0.2", "1.1.1.1, 203.0.113.7"), d) == "203.0.113.7"  # left part is client-supplied
    assert client_ip(req("198.51.100.4", "203.0.113.7"), d) == "198.51.100.4"  # not via the proxy: ignore the header


def test_command_line(monkeypatch, capsys):
    fresh_users().close()
    answers = iter(["a-long-password", "a-long-password"])
    monkeypatch.setattr(users_mod.getpass, "getpass", lambda _prompt="": next(answers))
    assert users_mod.main(["add", "Zain", "--admin"]) == 0
    assert users_mod.main(["list"]) == 0
    out = capsys.readouterr().out
    assert "Added zain (admin)." in out and "zain  (id me, admin)" in out
    assert users_mod.main(["remove", "zain"]) == 1  # the last admin stays
    assert "at least one admin" in capsys.readouterr().err


# ---------------------------------------------------------------- the server with accounts

@pytest.fixture()
def server():
    u = fresh_users()
    u.add("zain", "admin-password", admin=True)
    u.add("anna", "anna-password")
    u.close()
    app = create_app(SECRET, 8080, demo=True, deploy=ACCOUNTS)
    with TestClient(app, base_url=PUBLIC, follow_redirects=False) as c:
        yield c


def log_in(c: TestClient, name: str, password: str) -> TestClient:
    r = c.post("/api/login", json={"name": name, "password": password})
    assert r.status_code == 200, r.text
    return c


def test_nothing_works_until_you_log_in(server):
    assert server.get("/").headers["location"] == "/login"
    assert server.get("/api/list").json() == {"error": "login"}
    page = server.get("/login")
    assert page.status_code == 200 and 'id="f"' in page.text
    assert server.post("/api/launch-code").status_code == 401  # the desktop key route is gone too


def test_log_in_and_out(server):
    r = server.post("/api/login", json={"name": "zain", "password": "wrong-password"})
    assert r.status_code == 401 and r.json()["error"] == "Wrong username or password."
    r = server.post("/api/login", json={"name": "Zain", "password": "admin-password"})
    cookie = r.headers["set-cookie"].lower()
    assert all(x in cookie for x in (SESSION_COOKIE, "httponly", "secure", "samesite=lax"))
    assert server.get("/").status_code == 200
    assert server.get("/api/me").json() == {"id": "me", "name": "zain", "admin": True, "auth": "accounts"}
    assert server.get("/login").headers["location"] == "/"
    r = server.get("/api/me")
    assert r.headers["x-frame-options"] == "DENY" and r.headers["x-content-type-options"] == "nosniff"
    assert server.post("/api/logout").status_code == 200
    assert server.get("/api/me").status_code == 401


def test_too_many_wrong_passwords_wait(server):
    for _ in range(10):
        assert server.post("/api/login", json={"name": "anna", "password": "guess-guess"}).status_code == 401
    r = server.post("/api/login", json={"name": "anna", "password": "anna-password"})
    assert r.status_code == 429 and "Try again in 15 minutes" in r.json()["error"]


def test_only_admins_manage_users_and_the_server(server):
    log_in(server, "anna", "anna-password")
    assert server.get("/api/users").status_code == 403
    assert server.post("/api/users", json={"name": "eve", "password": "eve-password"}).status_code == 403
    assert server.put("/api/settings", json={"parallel": 4}).status_code == 403
    assert server.post("/api/engine/restart").status_code == 403
    assert server.post("/api/engine/update", json={}).status_code == 403
    info = server.get("/api/engine").json()
    assert "data_dir" not in info and "ffmpeg_dir" not in info
    assert server.put("/api/settings", json={"palette": "teal"}).status_code == 200  # personal ones are fine


def test_admin_adds_changes_and_removes_people(server):
    log_in(server, "zain", "admin-password")
    r = server.post("/api/users", json={"name": "ben", "password": "ben-password"})
    assert r.status_code == 200 and r.json()["user"]["id"] == "ben"
    assert server.post("/api/users", json={"name": "ben", "password": "ben-password"}).json()["error"].startswith("There's already")
    assert {u["name"] for u in server.get("/api/users").json()["users"]} == {"zain", "anna", "ben"}
    assert server.patch("/api/users/me", json={"admin": False}).status_code == 400  # last admin

    ben = TestClient(server.app, base_url=PUBLIC, follow_redirects=False)
    log_in(ben, "ben", "ben-password")
    ben.put("/api/settings", json={"palette": "blue"})
    ben.post("/api/resolve", json={"text": DEMO_TEXT})
    time.sleep(1.5)
    assert user_dir("ben").is_dir()

    assert server.patch("/api/users/ben", json={"disabled": True}).status_code == 200
    assert ben.get("/api/me").status_code == 401
    assert server.patch("/api/users/ben", json={"disabled": False, "password": "ben-new-password"}).status_code == 200
    log_in(ben, "ben", "ben-new-password")
    assert server.delete("/api/users/ben").status_code == 200
    assert ben.get("/api/me").status_code == 401
    assert not user_dir("ben").exists()
    assert "ben" not in {u["name"] for u in server.get("/api/users").json()["users"]}


def test_change_my_password(server):
    log_in(server, "anna", "anna-password")
    other = TestClient(server.app, base_url=PUBLIC, follow_redirects=False)
    log_in(other, "anna", "anna-password")
    r = server.post("/api/me/password", json={"old": "nope-nope", "new": "anna-new-password"})
    assert r.status_code == 400
    r = server.post("/api/me/password", json={"old": "anna-password", "new": "anna-new-password"})
    assert r.status_code == 200
    assert server.get("/api/me").status_code == 200  # this device stays logged in
    assert other.get("/api/me").status_code == 401  # others are logged out


def test_people_only_see_their_own_things_after_logging_in(server):
    log_in(server, "zain", "admin-password")
    anna = log_in(TestClient(server.app, base_url=PUBLIC, follow_redirects=False), "anna", "anna-password")
    server.post("/api/list/clear")
    anna.post("/api/resolve", json={"text": DEMO_TEXT})
    deadline = time.monotonic() + 10
    while anna.get("/api/list").json()["resolving"] and time.monotonic() < deadline:
        time.sleep(0.05)
    assert anna.get("/api/list").json()["counts"]["total"] > 0
    assert server.get("/api/list").json()["counts"]["total"] == 0


# ---------------------------------------------------------------- header log-in (Tailscale / Cloudflare Access)

@pytest.fixture()
def header_app():
    u = fresh_users()
    u.add("zain@example.com", "unused-password", admin=True)
    u.close()
    app = create_app(SECRET, 8080, demo=True, deploy=HEADER)
    yield app
    app.state.users.close()  # no lifespan ran (no `with TestClient`), so close the accounts file here


def test_header_log_in_trusts_only_the_proxy(header_app):
    via_proxy = TestClient(header_app, base_url=PUBLIC, client=("127.0.0.1", 40000), follow_redirects=False)
    direct = TestClient(header_app, base_url=PUBLIC, client=("203.0.113.9", 40000), follow_redirects=False)
    me = {"Tailscale-User-Login": "zain@example.com"}
    assert via_proxy.get("/api/me", headers=me).json()["admin"] is True
    assert direct.get("/api/me", headers=me).status_code == 401  # a forged header from elsewhere counts for nothing
    stranger = via_proxy.get("/", headers={"Tailscale-User-Login": "eve@example.com"})
    assert stranger.status_code == 403 and "eve@example.com" in stranger.text
    r = via_proxy.post("/api/users", json={"name": "anna@example.com"}, headers=me)  # no password needed
    assert r.status_code == 200
    assert via_proxy.get("/api/me", headers={"Tailscale-User-Login": "Anna@Example.com"}).json()["id"] == "anna"
    assert via_proxy.post("/api/login", json={"name": "x", "password": "y"}, headers=me).status_code == 404


# ---------------------------------------------------------------- C4: server screens' engine side

COOKIES = "# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t1999999999\tPREF\tf6=40000000\n"


def test_cookies_are_uploaded_by_the_admin_only(server):
    log_in(server, "anna", "anna-password")
    assert server.post("/api/cookies", json={"text": COOKIES}).status_code == 403
    log_in(server, "zain", "admin-password")
    r = server.post("/api/cookies", json={"text": "hello, not cookies"})
    assert r.status_code == 400 and "cookies.txt" in r.json()["error"]
    r = server.post("/api/cookies", json={"text": COOKIES.replace("\n", "\r\n")})
    assert r.status_code == 200 and r.json()["cookies_file"].endswith("cookies.txt")
    assert (DATA_DIR / "cookies.txt").read_text(encoding="utf-8") == COOKIES
    assert server.get("/api/engine").json()["server"]["cookies_uploaded"]
    assert server.delete("/api/cookies").json()["cookies_file"] is None
    assert not (DATA_DIR / "cookies.txt").exists()


def test_server_details_are_for_the_admin(server):
    log_in(server, "zain", "admin-password")
    info = server.get("/api/engine").json()["server"]
    assert info["disk_limit_gb"] == 20 and info["keep_hours"] == 24 and info["connection"] == "direct"
    assert info["youtube"] == {"blocked": False, "since": None, "reason": None} and info["pot"] is None
    log_in(server, "anna", "anna-password")
    assert "server" not in server.get("/api/engine").json()


def test_youtube_block_comes_and_goes(server):
    health = server.app.state.health
    health.failed("HTTP Error 404: Not Found")  # an ordinary failure isn't a block
    assert health.public()["blocked"] is False
    health.failed("Sign in to confirm you’re not a bot. Use --cookies-from-browser")
    assert health.public()["blocked"] is True and health.public()["since"]
    log_in(server, "zain", "admin-password")
    assert server.get("/api/engine").json()["server"]["youtube"]["blocked"] is True
    health.worked()
    assert health.public() == {"blocked": False, "since": None, "reason": None}
