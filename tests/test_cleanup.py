"""C5 (PLAN §18): files waiting on a server are deleted after keep_hours, and the outbox has a size limit."""
from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from engine.config import COOKIE_NAME
from engine.deploy import Deploy
from engine.jobs import OUTBOX, WAITING_FOR_SPACE
from engine.server import create_app
from engine.settings import SettingsStore

SECRET = "k" * 43
PUBLIC = "https://mzv-yt.duckdns.org"
SERVER = Deploy(profile="server", auth="local", delivery="browser", host="0.0.0.0", port=8080, public_url=PUBLIC)
DEMO_TEXT = "https://www.youtube.com/playlist?list=PLdemo42StudyMix"


@pytest.fixture()
def server():
    app = create_app(SECRET, 8080, demo=True, deploy=SERVER)
    with TestClient(app, base_url=PUBLIC) as c:
        c.cookies.set(COOKIE_NAME, SECRET)
        c.put("/api/settings", json={"parallel": 2})
        c.post("/api/resolve", json={"text": DEMO_TEXT})
        deadline = time.monotonic() + 10
        while c.get("/api/list").json()["resolving"] and time.monotonic() < deadline:
            time.sleep(0.05)
        yield c


def start(c: TestClient, item: str) -> str:
    r = c.post("/api/jobs", json={"ids": [item]})
    assert r.status_code == 200, r.text
    return r.json()["jobs"][0]["id"]


def job(c: TestClient, job_id: str) -> dict:
    return [j for j in c.get("/api/jobs").json()["jobs"] if j["id"] == job_id][0]


def wait(c: TestClient, job_id: str, until=("done", "failed"), timeout=60) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        j = job(c, job_id)
        if j["status"] in until:
            return j
        time.sleep(0.1)
    raise AssertionError(job(c, job_id))


def test_a_server_starts_with_one_download_at_once(tmp_path):
    assert SettingsStore(tmp_path / "a.json", defaults={"parallel": 1}).get().parallel == 1
    assert SettingsStore(tmp_path / "b.json").get().parallel == 2  # the desktop default is unchanged
    (tmp_path / "c.json").write_text('{"parallel": 3}', encoding="utf-8")
    assert SettingsStore(tmp_path / "c.json", defaults={"parallel": 1}).get().parallel == 3  # the admin's choice wins
    desktop = create_app(SECRET, 47815, demo=True, deploy=Deploy())
    assert desktop.state.jobs.disk_limit is None and desktop.state.jobs.housekeep_every is None
    app = create_app(SECRET, 8080, demo=True, deploy=SERVER)
    assert app.state.settings._defaults == {"parallel": 1}
    assert app.state.jobs.disk_limit == 20_000_000_000 and app.state.jobs.housekeep_every == 300


def test_waiting_files_are_deleted_after_keep_hours(server):
    jid = start(server, "demoVideo02")
    assert wait(server, jid)["waiting"]
    jobs = server.app.state.jobs
    jobs.housekeep(now=time.time() + 23 * 3600)  # not yet
    assert job(server, jid)["waiting"] and (OUTBOX / jid).is_dir()
    jobs.housekeep(now=time.time() + 25 * 3600)
    j = job(server, jid)
    assert j["expired"] and not j["waiting"] and not (OUTBOX / jid).exists()
    assert server.post(f"/api/deliveries/{jid}/claim").status_code == 409
    assert server.get(f"/api/files/{jid}/0").status_code == 404


def test_a_full_outbox_deletes_saved_files_first_then_waits(server):
    jobs = server.app.state.jobs
    saved = start(server, "demoVideo02")
    wait(server, saved)
    assert server.post(f"/api/deliveries/{saved}/claim").status_code == 200  # a browser took it
    waiting = start(server, "demoVideo04")
    wait(server, waiting)

    jobs.disk_limit = 1  # one byte: the outbox is "full"
    jobs._space_checked = -1e9
    later = start(server, "demoVideo05")
    deadline = time.monotonic() + 10
    while job(server, later)["stage"] != WAITING_FOR_SPACE:
        assert time.monotonic() < deadline, job(server, later)
        time.sleep(0.1)
    assert job(server, later)["status"] == "queued"
    assert job(server, saved)["expired"] and not (OUTBOX / saved).exists()  # already saved: deleted to make room
    assert job(server, waiting)["waiting"] and (OUTBOX / waiting).is_dir()  # nobody saved it yet: kept

    jobs.disk_limit = 20_000_000_000  # space again: the waiting download goes ahead
    jobs._space_checked = -1e9
    assert wait(server, later)["status"] == "done"
