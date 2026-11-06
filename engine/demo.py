"""Demo backend (MZV_DEMO=1): fake videos, no network. Used by automated tests of both layouts.

The data mirrors the mockup: a "Study Mix" playlist, the "Quiet Hours" channel and a few single videos.
"""
from __future__ import annotations

import hashlib
import os
import time
from typing import Iterator

from .youtube import LADDER, quality_key

DELAY = float(os.environ.get("MZV_DEMO_DELAY", "0.15"))
BITRATE = {2160: 14, 1440: 7, 1080: 2.8, 720: 1.5, 480: 0.8, 360: 0.5, 240: 0.3, 144: 0.15}  # Mbit/s

TALK = [("en", "English", ["uploaded", "auto"]), ("es", "Spanish", ["uploaded"]), ("fr", "French", ["uploaded"]),
        ("hi", "Hindi", ["translated"]), ("ur", "Urdu", ["translated"]), ("ar", "Arabic", ["translated"])]
LYRIC = [("en", "English", ["uploaded"])]
AUTO_ONLY = [("en", "English", ["auto"]), ("hi", "Hindi", ["translated"])]
MUSIC_ONLY = [("en", "English", ["auto"])]

VIDEOS = {
    "demoVideo01": ("Rainy Window — Lo-fi Beats to Study To", "Quiet Hours", 240, 1080, True, 20260912, MUSIC_ONLY, None),
    "demoVideo02": ("Midnight Tram — Chillhop Mix", "Quiet Hours", 233, 1080, False, 20260830, [], None),
    "demoVideo03": ("How Jet Engines Actually Work", "Plain Mechanics", 761, 2160, False, 20261002, TALK, "uploaded"),
    "demoVideo04": ("Neon Hearts (Official Audio)", "Mira Vale - Topic", 204, 1080, False, 20260718, [], None),
    "demoVideo05": ("Learn Python Decorators in 9 Minutes", "Code Desk", 552, 1080, False, 20261021, TALK[:3], "uploaded"),
    "demoVideo06": ("Ocean Drift — Ambient Piano", "Quiet Hours", 158, 720, False, 20260605, [], None),
    "demoVideo07": ("Night Market Street Food Tour", "Wander Plates", 1085, 2160, True, 20260927, AUTO_ONLY, "auto"),
    "demoVideo08": ("Canyon Flight — 4K Drone Footage", "Skyline Films", 357, 2160, True, 20260514, [], None),
    "demoVideo09": ("Paper Planes — Acoustic Session (Live)", "Room 7 Sessions", 211, 720, False, 20260409, LYRIC, "uploaded"),
    "demoVideo10": ("Desk Setup Tour 2026", "Code Desk", 466, 1440, True, 20261029, TALK[:2], "uploaded"),
}
CHAPTERS = {
    "demoVideo03": [("Intro", 0), ("Intake & compression", 72), ("Combustion", 255), ("Turbine & exhaust", 430), ("Why it’s efficient", 610)],
    "demoVideo07": [("Intro", 0), ("Dumplings", 95), ("Grill alley", 380), ("Desserts", 720), ("Verdict", 980)],
}
PRIVATE_ID = "demoPrivat1"
PLAYLISTS = {"PLdemo42StudyMix": ("Study Mix", "Quiet Hours", [f"demoVideo{i:02d}" for i in range(1, 8)] + [PRIVATE_ID] + [f"demoVideo{i:02d}" for i in range(8, 11)])}
CHANNEL = {"name": "Quiet Hours", "id": "UCdemoQuietHours000000ab", "totals": {"videos": 1284, "shorts": 212, "streams": 37}}
TAB_PREFIX = {"videos": "qv", "shorts": "qh", "streams": "ql"}
MOODS = ["Rainy Window", "Midnight Tram", "Ocean Drift", "Paper Lanterns", "Slow Sunday", "City Lights", "Warm Coffee", "Night Bus", "Snow Day", "Golden Hour"]


def _pause(scale: float = 1.0) -> None:
    if DELAY > 0:
        time.sleep(DELAY * scale)


def _channel_video(tab: str, i: int) -> dict:
    total = CHANNEL["totals"][tab]
    n = total - i
    mood = MOODS[i % len(MOODS)]
    if tab == "shorts":
        title, dur = f"{mood} — 30-second loop #{n}", 20 + (i * 7) % 40
    elif tab == "streams":
        title, dur = f"Live: late-night {mood.lower()} stream #{n}", 5400 + (i * 613) % 3600
    else:
        title, dur = f"{mood} — Lo-fi Session #{n}", 150 + (i * 97) % 180
    vid = f"{TAB_PREFIX[tab]}{n:09d}"
    return {"id": vid, "title": title, "channel": CHANNEL["name"], "duration": dur, "is_short": tab == "shorts",
            "live_status": "was_live" if tab == "streams" else None, "unavailable": None, "thumbnail": ""}


def _generic(video_id: str) -> tuple:
    h = int(hashlib.sha1(video_id.encode()).hexdigest(), 16)
    return (f"Demo video {video_id}", "Demo Channel", 120 + h % 900, [720, 1080, 1440][h % 3], bool(h % 2),
            20260101 + h % 300, [], None)


class DemoBackend:
    def __init__(self, settings_getter=None):
        self._settings = settings_getter

    def iter_listing(self, url: str, start: int = 0, count: int | None = None) -> Iterator[tuple[str, dict]]:
        _pause(2)
        stop = None if count is None else start + count
        if "list=" in url:
            list_id = url.split("list=")[1].split("&")[0]
            title, channel, ids = PLAYLISTS.get(list_id, (f"Demo playlist {list_id[:8]}", "Demo Channel", [f"demo{list_id[-3:]}{i:04d}"[:11] for i in range(5)]))
            yield "meta", {"id": list_id, "title": title, "channel": channel, "total": len(ids)}
            for vid in ids[start:stop]:
                if vid == PRIVATE_ID:
                    yield "entry", {"id": vid, "title": "[Private video]", "channel": "", "duration": None, "is_short": False,
                                    "live_status": None, "unavailable": "This video is private, so it will be skipped.", "thumbnail": ""}
                    continue
                v = VIDEOS.get(vid) or _generic(vid)
                yield "entry", {"id": vid, "title": v[0], "channel": v[1], "duration": v[2], "is_short": False, "live_status": None, "unavailable": None, "thumbnail": ""}
            return
        tab = url.rstrip("/").rsplit("/", 1)[-1]
        tab = tab if tab in CHANNEL["totals"] else "videos"
        total = CHANNEL["totals"][tab]
        yield "meta", {"id": CHANNEL["id"], "title": f"{CHANNEL['name']} - {tab.title()}", "channel": CHANNEL["name"], "total": total}
        for i in range(start, min(stop if stop is not None else total, total)):
            yield "entry", _channel_video(tab, i)

    def details(self, video_id: str) -> dict:
        _pause()
        by_prefix = {p: t for t, p in TAB_PREFIX.items()}
        if video_id in VIDEOS:
            title, channel, dur, max_h, fps60, up, tracks, lyr = VIDEOS[video_id]
        elif video_id[:2] in by_prefix and video_id[2:].isdigit():
            tab = by_prefix[video_id[:2]]
            n = int(video_id[2:])
            v = _channel_video(tab, CHANNEL["totals"][tab] - n)
            title, channel, dur, max_h, fps60, up, tracks, lyr = v["title"], v["channel"], v["duration"], 1080, False, 20261105, [], None
        else:
            title, channel, dur, max_h, fps60, up, tracks, lyr = _generic(video_id)
        qualities = []
        for h in sorted((x for x in LADDER if x <= max_h and x >= 144), reverse=True):
            hi = fps60 and h >= 720
            qualities.append({"key": quality_key(h, 60 if hi else 30), "height": h, "fps60": hi, "h264": h <= 1080,
                              "size": int(((BITRATE.get(h, 1) * (1.5 if hi else 1)) + 0.13) * dur / 8 * 1_000_000)})
        track_list = [{"lang": c, "name": n, "kinds": list(k), "auto_key": f"{c}-orig" if "auto" in k else (c if "translated" in k else None)}
                      for c, n, k in tracks]
        chapters = []
        marks = CHAPTERS.get(video_id, [])
        for i, (name, start) in enumerate(marks):
            end = marks[i + 1][1] if i + 1 < len(marks) else dur
            chapters.append({"title": name, "start": float(start), "end": float(end)})
        lyrics = {"source": lyr, "lang": "en"} if lyr else None
        return {
            "title": title, "channel": channel, "duration": dur, "upload_date": up, "live_status": None,
            "language": "en" if tracks else None, "qualities": qualities, "max_height": max_h, "fps60": fps60,
            "tracks": track_list, "chapters": chapters, "is_short": False, "lyrics": lyrics,
            "music_only": tracks is MUSIC_ONLY,
        }

    def storyboard(self, video_id: str):
        return None

    # ---- downloading (makes small real files with FFmpeg so the whole pipeline runs offline)
    def fetch_media(self, item: dict, subs_needed: dict, tmp, progress, cancel) -> dict:
        from .media import Cancelled, ffmpeg_exe, run_ffmpeg

        exe = ffmpeg_exe(None)
        c = item["choice"]
        trim = c.get("trim")
        full = float(item.get("duration") or 60)
        length = (trim["end"] - trim["start"]) if trim else full
        secs = max(1.0, min(3.0, length))
        progress(planned={"demo": 1000.0}, stage="Cutting" if trim else "Downloading")
        for i in range(8):
            if cancel.is_set():
                raise Cancelled()
            _pause(0.6)
            progress(fid="demo", downloaded=(i + 1) * 125.0, speed=6.5e6, eta=(7 - i) * DELAY * 0.6)
        if c["kind"] == "mp3":
            out = tmp / "media.mp3"
            run_ffmpeg(exe, ["-f", "lavfi", "-i", f"sine=frequency=440:duration={secs}", "-c:a", "libmp3lame",
                             "-b:a", f"{c['q']}k", str(out)], cancel=cancel)
        else:
            out = tmp / "media.mp4"
            run_ffmpeg(exe, ["-f", "lavfi", "-i", f"testsrc2=size=640x360:rate=30:duration={secs}",
                             "-f", "lavfi", "-i", f"sine=duration={secs}", "-c:v", "libx264", "-preset", "ultrafast",
                             "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(out)], cancel=cancel)
        thumb = None
        if c.get("artwork"):
            thumb = tmp / "media.jpg"
            run_ffmpeg(exe, ["-f", "lavfi", "-i", "color=c=0x5746d6:s=640x360:d=0.1", "-frames:v", "1", str(thumb)])
        subs = {lang: {"path": self._write_vtt(tmp, key, lang, full), "auto": auto} for lang, (key, auto) in subs_needed.items()}
        return {"media": out, "thumb": thumb, "subs": subs, "h264": True, "key": c["q"]}

    def fetch_subs(self, item: dict, subs_needed: dict, tmp, cancel) -> dict:
        _pause(2)
        full = float(item.get("duration") or 60)
        return {lang: {"path": self._write_vtt(tmp, key, lang, full), "auto": auto} for lang, (key, auto) in subs_needed.items()}

    @staticmethod
    def _write_vtt(tmp, key: str, lang: str, duration: float):
        def stamp(s: float) -> str:
            ms = int(s * 1000)
            return f"{ms // 3600000:02d}:{(ms // 60000) % 60:02d}:{(ms // 1000) % 60:02d}.{ms % 1000:03d}"
        lines = ["WEBVTT", ""]
        t, n = 0.0, 1
        while t < duration:
            lines += [f"{stamp(t)} --> {stamp(min(duration, t + 3.5))}", f"Demo line {n} in {lang}, sung softly", ""]
            t += 4.0
            n += 1
        path = tmp / f"media.{key}.vtt"
        path.write_text("\n".join(lines), encoding="utf-8")
        return path
