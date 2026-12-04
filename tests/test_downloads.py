"""M5: naming, subtitle processing, format choice, and whole downloads on the demo backend (real FFmpeg)."""
from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from engine import tools
from engine.config import COOKIE_NAME, DATA_DIR
from engine.formats import choose
from engine.naming import base_name, plan_paths, sanitize
from engine.server import create_app
from engine.subs import clean_auto, cut, export, has_words, to_lrc
import pysubs2

PORT = 47815
SECRET = "d" * 43
DEMO_TEXT = "https://www.youtube.com/playlist?list=PLdemo42StudyMix"
OUT = DATA_DIR / "downloads"


# ---------------------------------------------------------------- naming

def test_sanitize_and_base_name():
    assert sanitize('What? A "Test": Part 1/2 | *Live*') == "What？ A ”Test”꞉ Part 1⁄2 ∣ ＊Live＊"
    assert sanitize("CON") == "_CON"
    assert sanitize("  dots... ") == "dots"
    assert base_name("Neon Hearts (Official Audio)", "Mira Vale - Topic") == "Neon Hearts (Official Audio) - Mira Vale"
    assert len(sanitize("x" * 400)) == 150


def test_plan_paths_rules(tmp_path):
    (tmp_path / "Song - Ch.mp3").write_text("x")
    base, paths = plan_paths(tmp_path, "Song - Ch", [".mp3", ".lrc"], "number")
    assert base == "Song - Ch (2)" and paths[".lrc"].name == "Song - Ch (2).lrc"
    assert plan_paths(tmp_path, "Song - Ch", [".mp3"], "replace")[0] == "Song - Ch"
    assert plan_paths(tmp_path, "Song - Ch", [".mp3"], "skip")[0] is None
    # the .lrc alone being taken also moves the pair to (2)
    (tmp_path / "Other - Ch.lrc").write_text("x")
    assert plan_paths(tmp_path, "Other - Ch", [".mp3", ".lrc"], "number")[0] == "Other - Ch (2)"


# ---------------------------------------------------------------- subtitles

AUTO_VTT = """WEBVTT
Kind: captions
Language: en

00:00:01.000 --> 00:00:03.000
we're<00:00:01.500><c> no</c><c> strangers</c>

00:00:03.000 --> 00:00:03.010
we're no strangers

00:00:03.010 --> 00:00:05.000
we're no strangers
to love<00:00:04.000><c> you</c>

00:00:05.000 --> 00:00:05.010
to love you

00:00:05.010 --> 00:00:08.000
to love you
know the rules
"""


def test_clean_auto_rolling_captions():
    subs = clean_auto(pysubs2.SSAFile.from_string(AUTO_VTT))
    assert [e.text for e in subs] == ["we're no strangers", "to love you", "know the rules"]
    assert subs[0].start == 1000 and subs[-1].end == 8000


def test_cut_retimes_to_clip():
    subs = clean_auto(pysubs2.SSAFile.from_string(AUTO_VTT))
    clip = cut(subs, 4.0, 7.0)
    assert [(e.start, e.end, e.text) for e in clip] == [(0, 1000, "to love you"), (1010, 3000, "know the rules")]


def test_lrc_and_formats():
    subs = clean_auto(pysubs2.SSAFile.from_string(AUTO_VTT))
    lrc = to_lrc(subs, "Song", "Artist")
    assert lrc.splitlines()[:3] == ["[ti:Song]", "[ar:Artist]", "[00:01.00]we're no strangers"]
    assert "00:00:01,000 --> 00:00:03,000" in export(subs, "srt")
    assert export(subs, "vtt").startswith("WEBVTT")
    assert "[Script Info]" in export(subs, "ass")
    music = pysubs2.SSAFile.from_string("WEBVTT\n\n00:00:00.000 --> 00:00:04.000\n[Music]\n")
    assert has_words(music) is False and has_words(subs) is True
    notes = pysubs2.SSAFile.from_string("WEBVTT\n\n00:00:01.000 --> 00:00:03.000\n♪ Never gonna give you up ♪\n")
    assert to_lrc(notes).strip() == "[00:01.00]Never gonna give you up"


# ---------------------------------------------------------------- format choice

def vf(fid, note, vcodec, size, fps=30, h=1080, w=1920, protocol="https"):
    return {"format_id": fid, "format_note": note, "vcodec": vcodec, "acodec": "none", "filesize": size, "fps": fps,
            "height": h, "width": w, "protocol": protocol, "ext": "mp4"}


AUDIO = [{"format_id": "251", "vcodec": "none", "acodec": "opus", "abr": 130, "ext": "webm"},
         {"format_id": "140", "vcodec": "none", "acodec": "mp4a.40.2", "abr": 129, "ext": "m4a"},
         {"format_id": "140-drc", "vcodec": "none", "acodec": "mp4a.40.2", "abr": 129, "ext": "m4a"}]


def test_choose_prefers_h264_up_to_1080p():
    formats = [vf("248", "1080p", "vp09.00.40.08", 60e6), vf("137", "1080p", "avc1.640028", 50e6),
               vf("400", "1440p", "av01.0.12M.08", 120e6, h=1440, w=2560), *AUDIO]
    assert choose(formats, "mp4", "1080p")[0] == "137+140"
    assert choose(formats, "mp4", "1440p")[0] == "400+140"
    assert choose(formats, "mp3", "128")[0] == "140"


def test_choose_falls_back():
    formats = [vf("299", "1080p60", "avc1.64002a", 80e6, fps=60), vf("298", "720p60", "avc1.4d4020", 40e6, fps=60, h=720, w=1280), *AUDIO]
    fmt, picked = choose(formats, "mp4", "1080p")       # same height, other frame rate
    assert fmt == "299+140" and picked["key"] == "1080p60"
    fmt, picked = choose(formats, "mp4", "2160p")       # closest below
    assert picked["key"] == "1080p60"
    fmt, picked = choose(formats, "mp4", "480p")        # nothing below -> lowest
    assert picked["key"] == "720p60"


# ---------------------------------------------------------------- whole downloads (demo backend, real FFmpeg)

def ffprobe(path: Path) -> dict:
    exe = tools.find_ffmpeg_dir() / f"ffprobe{tools.EXE}"
    out = subprocess.run([str(exe), "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


@pytest.fixture()
def client():
    app = create_app(SECRET, PORT, demo=True)
    with TestClient(app, base_url=f"http://127.0.0.1:{PORT}") as c:
        c.cookies.set(COOKIE_NAME, SECRET)
        c.put("/api/settings", json={"save": "folder", "folder": str(OUT), "if_exists": "number", "parallel": 2,
                                     "lyrics_as": "lrc", "new_playlist_folder": False})
        c.post("/api/resolve", json={"text": DEMO_TEXT})
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            d = c.get("/api/list").json()
            if not d["resolving"] and d["counts"]["total"] and d["counts"]["checked"] == d["counts"]["total"]:
                break
            time.sleep(0.05)
        yield c


def run_jobs(client, ids, path="/api/jobs", timeout=60) -> list[dict]:
    r = client.post(path, json={"ids": ids})
    assert r.status_code == 200, r.text
    mine = {j["id"] for j in r.json()["jobs"]}
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        jobs = [j for j in client.get("/api/jobs").json()["jobs"] if j["id"] in mine]
        if jobs and all(j["status"] in ("done", "failed", "skipped") for j in jobs):
            return jobs
        time.sleep(0.1)
    raise AssertionError(f"jobs didn't finish: {client.get('/api/jobs').json()}")


def test_mp3_with_artwork_and_lyrics(client):
    client.patch("/api/items", json={"changes": [{"id": "demoVideo09", "patch": {"lyrics_on": True, "q": "192"}}]})
    (job,) = run_jobs(client, ["demoVideo09"])
    assert job["status"] == "done", job["error"]
    mp3, lrc = (Path(f) for f in job["files"])
    assert mp3.name == "Paper Planes — Acoustic Session (Live) - Room 7 Sessions.mp3" and lrc.suffix == ".lrc"
    from mutagen.id3 import ID3
    tags = ID3(str(mp3))
    assert str(tags["TIT2"]) == "Paper Planes — Acoustic Session (Live)" and str(tags["TALB"]) == "Study Mix"
    assert tags.getall("APIC") and not tags.getall("USLT")  # lyrics go to the .lrc only (Settings: .lrc file)
    assert ffprobe(mp3)["streams"][0]["bit_rate"] == "192000"
    assert lrc.read_text(encoding="utf-8").splitlines()[2].startswith("[00:00.00]Demo line 1 in en")
    hist = client.get("/api/history").json()["items"]
    assert hist[0]["video_id"] == "demoVideo09"


def test_lyrics_inside_mp3_and_number_rule(client):
    client.put("/api/settings", json={"lyrics_as": "mp3"})
    client.patch("/api/items", json={"changes": [{"id": "demoVideo07", "patch": {"lyrics_on": True}}]})
    first = run_jobs(client, ["demoVideo07"])[0]
    second = run_jobs(client, ["demoVideo07"])[0]
    assert Path(second["files"][0]).name == Path(first["files"][0]).stem + " (2).mp3"
    from mutagen.id3 import ID3
    tags = ID3(first["files"][0])
    assert tags.getall("USLT") and tags.getall("SYLT") and len(first["files"]) == 1


def test_pick_lyrics_language(client):
    bad = client.patch("/api/items", json={"changes": [{"id": "demoVideo03", "patch": {"lyrics_lang": "xx"}}]})
    assert bad.status_code == 400
    client.patch("/api/items", json={"changes": [{"id": "demoVideo03", "patch": {"lyrics_on": True, "lyrics_lang": "es"}}]})
    (job,) = run_jobs(client, ["demoVideo03"])
    lrc = next(Path(f) for f in job["files"] if f.endswith(".lrc"))
    assert "Demo line 1 in es" in lrc.read_text(encoding="utf-8")


def test_mp4_trim_embed_subs_and_cover(client):
    client.patch("/api/items", json={"changes": [{"id": "demoVideo03", "patch": {
        "kind": "mp4", "q": "1080p", "trim": {"start": 72, "end": 74.5, "mode": "precise"},
        "subs": {"langs": ["en", "es"], "with_video": "embed"}}}]})
    (job,) = run_jobs(client, ["demoVideo03"])
    assert job["status"] == "done", job["error"]
    assert "00:01:12–00:01:14" in job["desc"] and "subtitles embedded" in job["desc"]
    info = ffprobe(Path(job["files"][0]))
    kinds = [s["codec_type"] for s in info["streams"]]
    assert kinds.count("subtitle") == 2 and kinds.count("video") >= 1
    langs = sorted(s.get("tags", {}).get("language") for s in info["streams"] if s["codec_type"] == "subtitle")
    assert langs == ["eng", "spa"]
    from mutagen.mp4 import MP4
    assert MP4(job["files"][0]).get("covr")


def test_burn_in(client):
    client.patch("/api/items", json={"changes": [{"id": "demoVideo05", "patch": {
        "kind": "mp4", "q": "720p", "subs": {"langs": ["en"], "with_video": "burn"}}}]})
    (job,) = run_jobs(client, ["demoVideo05"])
    assert job["status"] == "done", job["error"]
    info = ffprobe(Path(job["files"][0]))
    assert not [s for s in info["streams"] if s["codec_type"] == "subtitle"]  # drawn onto the picture instead


def test_subtitles_download_now_trimmed(client):
    client.patch("/api/items", json={"changes": [{"id": "demoVideo10", "patch": {
        "trim": {"start": 10, "end": 30}, "subs": {"langs": ["en", "es"], "fmt": "srt"}}}]})
    (job,) = run_jobs(client, ["demoVideo10"], path="/api/jobs/subtitles")
    assert job["status"] == "done", job["error"]
    names = sorted(Path(f).name for f in job["files"])
    assert names == ["Desk Setup Tour 2026 - Code Desk.en.srt", "Desk Setup Tour 2026 - Code Desk.es.srt"]
    first = Path(job["files"][0]).read_text(encoding="utf-8")
    assert first.splitlines()[1] == "00:00:00,000 --> 00:00:01,500"  # cue 12-15.5 s, re-timed to the clip


def test_own_folder_and_skip_rule(client):
    client.post("/api/list/own-folder", json={"on": True})
    client.put("/api/settings", json={"if_exists": "skip"})
    a = run_jobs(client, ["demoVideo06"])[0]
    assert Path(a["files"][0]).parent.name == "Study Mix"
    b = run_jobs(client, ["demoVideo06"])[0]
    assert b["status"] == "skipped"
    client.post("/api/list/own-folder", json={"on": False})
    client.put("/api/settings", json={"if_exists": "number"})


def test_chrome_delivery_claimed_once(client):
    client.put("/api/settings", json={"save": "chrome"})
    (job,) = run_jobs(client, ["demoVideo02"])
    assert "outbox" in job["dest_dir"]
    files = client.post(f"/api/deliveries/{job['id']}/claim").json()["files"]
    assert client.post(f"/api/deliveries/{job['id']}/claim").status_code == 409
    r = client.get(files[0]["url"])
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"] and len(r.content) > 1000
    client.put("/api/settings", json={"save": "folder"})


def test_cancel_queued_and_running(client, monkeypatch):
    import engine.demo as demo
    monkeypatch.setattr(demo, "DELAY", 0.3)  # each demo download now takes ~1.5 s
    client.put("/api/settings", json={"parallel": 1})
    jobs = client.post("/api/jobs", json={"ids": ["demoVideo01", "demoVideo02", "demoVideo04"]}).json()["jobs"]
    by_item = {j["item_id"]: j["id"] for j in jobs}
    time.sleep(0.4)
    states = {j["id"]: j["status"] for j in client.get("/api/jobs").json()["jobs"]}
    assert states[by_item["demoVideo01"]] == "active" and states[by_item["demoVideo04"]] == "queued"
    assert client.post(f"/api/jobs/{by_item['demoVideo04']}/cancel").json()["ok"] is True
    assert by_item["demoVideo04"] not in {j["id"] for j in client.get("/api/jobs").json()["jobs"]}
    assert client.post(f"/api/jobs/{by_item['demoVideo01']}/cancel").json()["ok"] is True
    deadline = time.monotonic() + 5
    while by_item["demoVideo01"] in {j["id"] for j in client.get("/api/jobs").json()["jobs"]}:
        assert time.monotonic() < deadline, "running job wasn't cancelled"
        time.sleep(0.1)
    deadline = time.monotonic() + 10
    while True:  # the middle one still finishes normally
        st = {j["id"]: j["status"] for j in client.get("/api/jobs").json()["jobs"]}
        if st.get(by_item["demoVideo02"]) == "done":
            break
        assert time.monotonic() < deadline
        time.sleep(0.1)
    client.put("/api/settings", json={"parallel": 2})


BOT = "ERROR: [youtube] demoVideo10: Sign in to confirm you’re not a bot. This helps protect our community."


def bot_then_ok(monkeypatch, method: str, failures: int) -> list[int]:
    """Make the demo backend answer YouTube's "not a bot" check the first `failures` times."""
    import engine.demo as demo
    from yt_dlp.utils import DownloadError

    real = getattr(demo.DemoBackend, method)
    calls = []

    def fake(self, *a, **k):
        calls.append(1)
        if len(calls) <= failures:
            raise DownloadError(BOT)
        return real(self, *a, **k)

    monkeypatch.setattr(demo.DemoBackend, method, fake)
    return calls


def test_bot_check_waits_then_retries_once(client, monkeypatch):
    import engine.jobs as jobs
    monkeypatch.setattr(jobs, "BOT_RETRY_WAIT", 2)
    calls = bot_then_ok(monkeypatch, "fetch_subs", failures=1)
    client.patch("/api/items", json={"changes": [{"id": "demoVideo10", "patch": {"subs": {"langs": ["en"], "fmt": "srt"}}}]})
    r = client.post("/api/jobs/subtitles", json={"ids": ["demoVideo10"]})
    jid = r.json()["jobs"][0]["id"]
    deadline = time.monotonic() + 5
    while True:  # the countdown shows while it waits
        j = next(j for j in client.get("/api/jobs").json()["jobs"] if j["id"] == jid)
        if "trying again in" in (j["stage"] or ""):
            break
        assert time.monotonic() < deadline, j
        time.sleep(0.05)
    deadline = time.monotonic() + 10
    while j["status"] not in ("done", "failed"):
        assert time.monotonic() < deadline, j
        time.sleep(0.1)
        j = next(j for j in client.get("/api/jobs").json()["jobs"] if j["id"] == jid)
    assert j["status"] == "done", j["error"]
    assert len(calls) == 2 and [Path(f).suffix for f in j["files"]] == [".srt"]


def test_bot_check_twice_fails_then_try_again_repeats_the_same_job(client, monkeypatch):
    import engine.jobs as jobs
    monkeypatch.setattr(jobs, "BOT_RETRY_WAIT", 0)
    calls = bot_then_ok(monkeypatch, "fetch_subs", failures=2)
    client.patch("/api/items", json={"changes": [{"id": "demoVideo10", "patch": {"subs": {"langs": ["en"], "fmt": "vtt"}}}]})
    (job,) = run_jobs(client, ["demoVideo10"], path="/api/jobs/subtitles")
    assert job["status"] == "failed" and "not a bot" in job["error"] and len(calls) == 2  # one automatic retry only
    # Choices changed since: Try again still repeats the original subtitle-only job, not a video download.
    client.patch("/api/items", json={"changes": [{"id": "demoVideo10", "patch": {"subs": {"langs": ["en"], "fmt": "srt"}}}]})
    assert client.post(f"/api/jobs/{job['id']}/retry").json()["ok"] is True
    deadline = time.monotonic() + 10
    while True:
        j = next(j for j in client.get("/api/jobs").json()["jobs"] if j["id"] == job["id"])
        if j["status"] in ("done", "failed"):
            break
        assert time.monotonic() < deadline, j
        time.sleep(0.1)
    assert j["status"] == "done", j["error"]
    assert j["kind"] == "subtitles" and [Path(f).suffix for f in j["files"]] == [".vtt"]
    assert client.post(f"/api/jobs/{job['id']}/retry").status_code == 400  # only failed jobs


def test_other_errors_are_not_retried(client, monkeypatch):
    import engine.demo as demo
    from yt_dlp.utils import DownloadError
    calls = []

    def private(self, *a, **k):
        calls.append(1)
        raise DownloadError("ERROR: [youtube] demoVideo01: Private video")

    monkeypatch.setattr(demo.DemoBackend, "fetch_media", private)
    (job,) = run_jobs(client, ["demoVideo01"])
    assert job["status"] == "failed" and len(calls) == 1 and "private" in job["error"]


def test_cancel_during_the_bot_pause(client, monkeypatch):
    import engine.jobs as jobs
    monkeypatch.setattr(jobs, "BOT_RETRY_WAIT", 30)
    calls = bot_then_ok(monkeypatch, "fetch_media", failures=5)
    jid = client.post("/api/jobs", json={"ids": ["demoVideo02"]}).json()["jobs"][0]["id"]
    deadline = time.monotonic() + 5
    while "trying again in" not in (next((j for j in client.get("/api/jobs").json()["jobs"] if j["id"] == jid), {}).get("stage") or ""):
        assert time.monotonic() < deadline
        time.sleep(0.05)
    assert client.post(f"/api/jobs/{jid}/cancel").json()["ok"] is True
    deadline = time.monotonic() + 3
    while jid in {j["id"] for j in client.get("/api/jobs").json()["jobs"]}:
        assert time.monotonic() < deadline, "the pause didn't stop on Cancel"
        time.sleep(0.05)
    assert len(calls) == 1
