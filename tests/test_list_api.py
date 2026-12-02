"""M1: the list API end to end on the demo backend (no network)."""
from __future__ import annotations

import asyncio
import threading
import time

import pytest
from fastapi.testclient import TestClient

from engine.config import COOKIE_NAME
from engine.events import EventBus
from engine.server import create_app

PORT = 47815
SECRET = "k" * 43
DEMO_TEXT = ("https://www.youtube.com/playlist?list=PLdemo42StudyMix\n"
             "https://www.youtube.com/watch?v=demoExtra01&list=PLdemo77Travel\n")
CHANNEL = "https://www.youtube.com/@QuietHours"


def make_client() -> TestClient:
    app = create_app(SECRET, PORT, demo=True)
    c = TestClient(app, base_url=f"http://127.0.0.1:{PORT}")
    c.cookies.set(COOKIE_NAME, SECRET)
    return c


@pytest.fixture()
def client():
    with make_client() as c:
        c.post("/api/list/clear")
        yield c


def wait_checked(client, total=None, timeout=10.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        d = client.get("/api/list").json()
        c = d["counts"]
        if not d["resolving"] and c["total"] and c["checked"] == c["total"] and (total is None or c["total"] == total):
            return d
        time.sleep(0.05)
    raise AssertionError(f"list never finished: {client.get('/api/list').json()['counts']}")


def by_id(d: dict) -> dict:
    return {it["id"]: it for it in d["items"]}


def test_playlist_plus_single_video(client):
    r = client.post("/api/resolve", json={"text": DEMO_TEXT})
    assert r.status_code == 200
    d = wait_checked(client, total=12)
    items = by_id(d)
    assert d["title"] == "Study Mix"
    assert items["demoPrivat1"]["status"] == "unavailable"
    assert items["demoExtra01"]["source"] is None  # "This video" is the default for video-in-playlist links
    assert items["demoVideo01"]["source"]["folder"] == "Study Mix"
    assert items["demoVideo07"]["lyrics"] == {"source": "auto", "lang": "en"}
    assert items["demoVideo01"]["lyrics"] is None and items["demoVideo01"]["music_only"] is True
    assert items["demoVideo09"]["lyrics"]["source"] == "uploaded"
    assert [q["key"] for q in items["demoVideo08"]["qualities"]][:2] == ["2160p60", "1440p60"]
    assert items["demoVideo03"]["choice"]["subs"]["langs"] == ["en"]  # first uploaded language picked
    assert items["demoVideo03"]["choice"]["kind"] == "mp3" and items["demoVideo03"]["choice"]["q"] == "128"
    assert len(items["demoVideo03"]["chapters"]) == 5


def test_mixed_link_as_whole_playlist(client):
    link = "https://www.youtube.com/watch?v=demoVideo05&list=PLdemo42StudyMix"
    client.post("/api/resolve", json={"text": link, "mix": {link: "playlist"}})
    d = wait_checked(client, total=11)
    assert d["title"] == "Study Mix"


def test_channel_first_15_then_50(client):
    client.post("/api/resolve", json={"text": CHANNEL})
    d = wait_checked(client, total=15)
    (src,) = d["sources"]
    assert src["title"] == "Quiet Hours · Videos" and src["folder"] == "Quiet Hours"
    assert src["shown"] == 15 and src["has_more"] and src["total"] == 1284
    client.post("/api/list/more", json={})
    d = wait_checked(client, total=65)
    assert d["sources"][0]["shown"] == 65
    first_ids = [it["id"] for it in d["items"][:2]]
    assert first_ids == ["qv000001284", "qv000001283"]  # newest first, order kept


def test_channel_live_tab_runs_out(client):
    client.post("/api/resolve", json={"text": CHANNEL, "tabs": {CHANNEL: "live"}})
    d = wait_checked(client, total=15)
    assert d["sources"][0]["title"] == "Quiet Hours · Live"
    client.post("/api/list/more", json={})
    d = wait_checked(client, total=37)
    assert d["sources"][0]["has_more"] is False
    assert client.post("/api/list/more", json={}).status_code == 400


def test_each_fetch_replaces_the_list(client):
    client.post("/api/resolve", json={"text": CHANNEL})
    wait_checked(client, total=15)
    client.post("/api/resolve", json={"text": "https://youtu.be/demoVideo09"})
    d = wait_checked(client, total=1)
    assert d["title"] == "Your links" and d["items"][0]["id"] == "demoVideo09"


def test_patch_choices(client):
    client.post("/api/resolve", json={"text": DEMO_TEXT})
    wait_checked(client, total=12)
    r = client.patch("/api/items", json={"changes": [
        {"id": "demoVideo03", "patch": {"kind": "mp4", "q": "1080p", "trim": {"start": 72, "end": 255, "mode": "precise"},
                                         "subs": {"langs": ["en", "es"], "with_video": "embed"}}},
        {"id": "demoVideo09", "patch": {"lyrics_on": True, "q": "320"}},
    ]})
    assert r.status_code == 200
    items = by_id(client.get("/api/list").json())
    c3 = items["demoVideo03"]["choice"]
    assert c3["kind"] == "mp4" and c3["q"] == "1080p" and c3["trim"]["end"] == 255
    assert c3["subs"] == {"langs": ["en", "es"], "fmt": "srt", "with_video": "embed"}
    assert items["demoVideo09"]["choice"]["lyrics_on"] is True and items["demoVideo09"]["choice"]["q"] == "320"
    # whole-video trim is stored as "no trim"
    client.patch("/api/items", json={"changes": [{"id": "demoVideo03", "patch": {"trim": {"start": 0, "end": 761}}}]})
    assert by_id(client.get("/api/list").json())["demoVideo03"]["choice"]["trim"] is None


@pytest.mark.parametrize("patch, message", [
    ({"kind": "mp3", "q": "60"}, "MP3 bitrate"),
    ({"kind": "mp4", "q": "huge"}, "MP4 quality"),
    ({"trim": {"start": 50, "end": 40}}, "after the start"),
    ({"trim": {"start": 0, "end": 9999}}, "past the end"),
    ({"subs": {"with_video": "sideways"}}, ""),
    ({"colour": "red"}, ""),
])
def test_patch_rejects_bad_values(client, patch, message):
    client.post("/api/resolve", json={"text": "https://youtu.be/demoVideo03"})
    wait_checked(client, total=1)
    r = client.patch("/api/items", json={"changes": [{"id": "demoVideo03", "patch": patch}]})
    assert r.status_code == 400
    assert message in r.json()["error"]


def test_own_folder_follows_settings_default(client):
    client.put("/api/settings", json={"new_playlist_folder": True})
    client.post("/api/resolve", json={"text": DEMO_TEXT})
    assert client.get("/api/list").json()["own_folder"] is True
    client.post("/api/list/own-folder", json={"on": False})
    assert client.get("/api/list").json()["own_folder"] is False
    client.put("/api/settings", json={"new_playlist_folder": False})


def test_settings_roundtrip_and_validation(client):
    from engine.settings import Settings
    d = Settings()  # factory defaults (other tests change the saved settings)
    assert d.save == "folder" and d.folder == r"D:\Downloads\YouTube" and d.lyrics_as == "lrc" and d.parallel == 2
    assert d.new_playlist_folder is False and d.on_open == "last" and d.palette == "violet" and d.font == "Inter"
    assert client.put("/api/settings", json={"palette": "teal", "text_size": "large"}).json()["palette"] == "teal"
    assert client.put("/api/settings", json={"parallel": 9}).status_code == 400
    assert client.put("/api/settings", json={"nonsense": 1}).status_code == 400
    assert client.get("/api/settings").json()["text_size"] == "large"
    client.put("/api/settings", json={"palette": "violet", "text_size": "normal"})


def test_list_is_restored_when_reopened():
    with make_client() as c:
        c.post("/api/resolve", json={"text": DEMO_TEXT})
        wait_checked(c, total=12)
        c.patch("/api/items", json={"changes": [{"id": "demoVideo09", "patch": {"lyrics_on": True}}]})
    with make_client() as c2:  # new engine instance, same data folder
        d = c2.get("/api/list").json()
        assert d["counts"]["total"] == 12 and d["title"] == "Study Mix"
        assert by_id(d)["demoVideo09"]["choice"]["lyrics_on"] is True
        c2.put("/api/settings", json={"on_open": "blank"})
    with make_client() as c3:
        assert c3.get("/api/list").json()["counts"]["total"] == 0
        c3.put("/api/settings", json={"on_open": "last"})


def test_event_bus_delivers_from_threads():
    async def run():
        bus = EventBus()
        bus.attach(asyncio.get_running_loop())
        stream = bus.stream(lambda: [("hello", {"n": 0})])
        assert (await stream.__anext__()).startswith("retry: ")
        first = await stream.__anext__()
        threading.Thread(target=lambda: bus.publish("items", {"n": 1})).start()
        second = await asyncio.wait_for(stream.__anext__(), 2)
        await stream.aclose()
        return first, second

    first, second = asyncio.run(run())
    assert first.startswith("event: hello") and '"n":0' in first
    assert second.startswith("event: items") and '"n":1' in second


def test_event_bus_close_ends_streams():
    """A stopping engine must let go of open tabs, or shutdown hangs and the tab never finds the new engine."""
    async def run():
        bus = EventBus()
        bus.attach(asyncio.get_running_loop())
        stream = bus.stream(lambda: [("hello", {})])
        await stream.__anext__()  # retry
        await stream.__anext__()  # hello
        threading.Thread(target=bus.close).start()
        with pytest.raises(StopAsyncIteration):
            await asyncio.wait_for(stream.__anext__(), 2)
        later = [x async for x in bus.stream(lambda: [("hello", {})])]
        return bus.listeners, later

    listeners, later = asyncio.run(run())
    assert listeners == 0 and later == []
