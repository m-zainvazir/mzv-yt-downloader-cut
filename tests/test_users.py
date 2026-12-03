"""C2 (PLAN §18): each person has their own list, downloads, history and personal settings.

Log-in arrives in C3, so these tests say who is asking with a test-only header.
"""
from __future__ import annotations

import asyncio
import json
import sqlite3
import threading
import time

import pytest
from fastapi.testclient import TestClient

from engine.config import COOKIE_NAME, DATA_DIR
from engine.deploy import Deploy
from engine.events import EventBus
from engine.history import History
from engine.server import create_app
from engine.settings import SettingsStore, UserSettings
from engine.workspaces import check_id, user_dir

SECRET = "u" * 43
PORT = 47815
DEMO_TEXT = "https://www.youtube.com/playlist?list=PLdemo42StudyMix"
ANNA, BEN = {"x-test-user": "anna"}, {"x-test-user": "ben"}


@pytest.fixture()
def app_client():
    app = create_app(SECRET, PORT, demo=True, deploy=Deploy(delivery="browser"),
                     identify=lambda r: r.headers.get("x-test-user", "me"))
    with TestClient(app, base_url=f"http://127.0.0.1:{PORT}") as c:
        c.cookies.set(COOKIE_NAME, SECRET)
        yield c


def fetch(c, headers, text=DEMO_TEXT):
    c.post("/api/resolve", json={"text": text}, headers=headers)
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        d = c.get("/api/list", headers=headers).json()
        if not d["resolving"] and d["counts"]["total"] and d["counts"]["checked"] == d["counts"]["total"]:
            return d
        time.sleep(0.05)
    raise AssertionError("list didn't finish")


def finish(c, headers, job_id):
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        jobs = {j["id"]: j for j in c.get("/api/jobs", headers=headers).json()["jobs"]}
        if jobs[job_id]["status"] in ("done", "failed"):
            return jobs[job_id]
        time.sleep(0.1)
    raise AssertionError("job didn't finish")


def test_user_ids_are_safe_folder_names():
    assert check_id("anna") == "anna" and check_id("ben-2_x") == "ben-2_x"
    for bad in ("", "Anna", "../me", "a b", "x" * 41, "-x"):
        with pytest.raises(ValueError):
            check_id(bad)


def test_each_person_has_their_own_list(app_client):
    c = app_client
    c.post("/api/list/clear", headers=BEN)
    anna = fetch(c, ANNA)
    assert anna["counts"]["total"] > 0
    assert c.get("/api/list", headers=BEN).json()["counts"]["total"] == 0
    c.post("/api/list/clear", headers=BEN)
    assert c.get("/api/list", headers=ANNA).json()["counts"]["total"] == anna["counts"]["total"]
    time.sleep(1.3)  # the list is saved a second after a change
    assert (user_dir("anna") / "list.json").is_file()


def test_downloads_belong_to_whoever_started_them(app_client):
    c = app_client
    fetch(c, ANNA)
    r = c.post("/api/jobs", json={"ids": ["demoVideo02"]}, headers=ANNA)
    job_id = r.json()["jobs"][0]["id"]
    assert job_id not in {j["id"] for j in c.get("/api/jobs", headers=BEN).json()["jobs"]}
    assert c.post(f"/api/jobs/{job_id}/cancel", headers=BEN).json() == {"ok": False}
    job = finish(c, ANNA, job_id)
    assert job["status"] == "done", job["error"]
    # Ben can neither take Anna's files nor fetch them by address
    assert c.post(f"/api/deliveries/{job_id}/claim", headers=BEN).status_code == 409
    assert c.get(f"/api/files/{job_id}/0", headers=BEN).status_code == 404
    files = c.post(f"/api/deliveries/{job_id}/claim", headers=ANNA).json()["files"]
    assert c.get(files[0]["url"], headers=ANNA).status_code == 200
    # history is Anna's alone, and Ben clearing his doesn't touch hers
    assert job_id in {h["id"] for h in c.get("/api/history", headers=ANNA).json()["items"]}
    assert job_id not in {h["id"] for h in c.get("/api/history", headers=BEN).json()["items"]}
    c.delete("/api/history", headers=BEN)
    c.delete(f"/api/history/{job_id}", headers=BEN)
    assert job_id in {h["id"] for h in c.get("/api/history", headers=ANNA).json()["items"]}
    assert c.post(f"/api/history/{job_id}/again", headers=BEN).status_code == 400


def test_downloads_finished_is_sent_once_and_only_to_its_owner(app_client):
    c = app_client
    sent: list[tuple] = []
    bus = c.app.state.bus
    real = bus.publish
    bus.publish = lambda event, data, user=None: (sent.append((event, user)), real(event, data, user))[-1]
    try:
        fetch(c, BEN)
        r = c.post("/api/jobs", json={"ids": ["demoVideo03"]}, headers=BEN)
        finish(c, BEN, r.json()["jobs"][0]["id"])
        deadline = time.monotonic() + 5
        while ("batch_done", "ben") not in sent and time.monotonic() < deadline:
            time.sleep(0.05)
    finally:
        bus.publish = real
    assert [s for s in sent if s[0] == "batch_done"] == [("batch_done", "ben")]
    assert all(user == "ben" for event, user in sent if event in ("jobs", "deliver", "history"))


def test_personal_settings_are_personal_and_server_ones_need_an_admin(app_client):
    c = app_client
    assert c.put("/api/settings", json={"palette": "teal", "default_q": "320"}, headers=ANNA).status_code == 200
    assert c.get("/api/settings", headers=ANNA).json()["palette"] == "teal"
    assert c.get("/api/settings", headers=BEN).json()["palette"] == "violet"  # a new person starts from the defaults
    r = c.put("/api/settings", json={"parallel": 3}, headers=BEN)
    assert r.status_code == 403 and "admin" in r.json()["error"]
    r = c.put("/api/settings", json={"palette": "blue", "parallel": 3}, headers=BEN)
    assert r.status_code == 403  # nothing of a refused change is saved
    assert c.get("/api/settings", headers=BEN).json()["palette"] != "blue"
    assert c.put("/api/settings", json={"parallel": 3}).status_code == 200  # the owner is the admin (until C3)
    assert c.get("/api/settings", headers=ANNA).json()["parallel"] == 3
    c.put("/api/settings", json={"parallel": 2})


def test_user_settings_split(tmp_path):
    base = SettingsStore(tmp_path / "settings.json")
    owner = UserSettings(base)
    anna = UserSettings(base, SettingsStore(tmp_path / "anna" / "settings.json"))
    owner.update({"palette": "blue", "parallel": 4}, admin=True)
    anna.update({"palette": "teal"}, admin=False)
    assert owner.get().palette == "blue" and anna.get().palette == "teal"
    assert anna.get().parallel == 4  # server-wide values come from the base file
    with pytest.raises(ValueError):
        anna.update({"palette": "pink"}, admin=False)
    assert anna.get().palette == "teal"


def test_old_history_becomes_the_owners(tmp_path):
    path = tmp_path / "history.db"
    db = sqlite3.connect(str(path))
    db.execute("""CREATE TABLE downloads (id TEXT PRIMARY KEY, video_id TEXT, title TEXT, channel TEXT, kind TEXT,
                  descr TEXT, path TEXT, files TEXT, thumbnail TEXT, finished REAL, snapshot TEXT)""")
    db.execute("INSERT INTO downloads VALUES ('j1','v1','Old song','Ch','media','MP3','p','[]','',1.0,'{}')")
    db.commit()
    db.close()
    h = History(path)
    assert [r["id"] for r in h.list("me")] == ["j1"] and h.list("anna") == []
    h.add({"id": "j2", "video_id": "v2", "title": "New", "kind": "media", "desc": "", "path": "", "finished": 2.0},
          user="anna")
    assert [r["id"] for r in h.list("anna")] == ["j2"] and [r["id"] for r in h.list()] == ["j1"]
    h.close()


def test_events_reach_only_their_user():
    async def run():
        bus = EventBus()
        bus.attach(asyncio.get_running_loop())
        anna = bus.stream(lambda: [], user="anna")
        ben = bus.stream(lambda: [], user="ben")
        await anna.__anext__()
        await ben.__anext__()  # both subscribed
        threading.Thread(target=lambda: (bus.channel("anna").publish("jobs", {"to": "anna"}),
                                         bus.publish("notice", {"to": "all"}))).start()
        got_anna = [await asyncio.wait_for(anna.__anext__(), 2) for _ in range(2)]
        got_ben = await asyncio.wait_for(ben.__anext__(), 2)
        counts = (bus.listeners_of("anna"), bus.listeners)
        await anna.aclose()
        await ben.aclose()
        return got_anna, got_ben, counts

    got_anna, got_ben, counts = asyncio.run(run())
    assert '"to":"anna"' in got_anna[0] and '"to":"all"' in got_anna[1]
    assert '"to":"all"' in got_ben
    assert counts == (1, 2)


def test_desktop_owner_keeps_the_old_files():
    """The desktop app's single user reads and writes data/settings.json and data/list.json as before."""
    app = create_app(SECRET, PORT, demo=True, deploy=Deploy())
    with TestClient(app, base_url=f"http://127.0.0.1:{PORT}") as c:
        c.cookies.set(COOKIE_NAME, SECRET)
        c.put("/api/settings", json={"text_size": "large"})
        assert json.loads((DATA_DIR / "settings.json").read_text())["text_size"] == "large"
        c.put("/api/settings", json={"text_size": "normal"})
    assert not (user_dir("me")).exists()
