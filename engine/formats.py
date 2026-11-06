"""Picking YouTube's exact streams for a chosen quality (PLAN §7).

MP4 up to 1080p: H.264 video + AAC audio (plays everywhere). Above 1080p YouTube only has VP9/AV1.
If the video lacks the chosen quality, the same height at the other frame rate is used, else the
closest below.
"""
from __future__ import annotations

import re

from .youtube import _LABEL_RE, quality_key, snap_height


def _video_key(f: dict) -> tuple[int, bool] | None:
    note = str(f.get("format_note") or "")
    if f.get("vcodec") in (None, "none") or note == "storyboard" or "premium" in note.lower():
        return None
    m = _LABEL_RE.match(note)
    if m:
        return snap_height(int(m.group(1))), (float(m.group(2)) if m.group(2) else float(f.get("fps") or 30)) > 30
    w, h = f.get("width"), f.get("height")
    if not h:
        return None
    return snap_height(min(w or h, h)), float(f.get("fps") or 30) > 30


def _size(f: dict) -> float:
    return f.get("filesize") or f.get("filesize_approx") or (f.get("tbr") or 0)


def best_audio(formats: list[dict]) -> dict | None:
    audio = [f for f in formats if f.get("vcodec") == "none" and f.get("acodec") not in (None, "none")]
    if not audio:
        return None
    # The original-language track first (not a dub), then AAC (it goes into MP4 everywhere),
    # then the normal mix over the "drc" (dynamic-range-compressed) variant, then bitrate.
    def rank(f: dict) -> tuple:
        note = str(f.get("format_note") or "").lower()
        pref = f.get("language_preference")
        original = "original" in note or pref is None or pref >= 0
        return (original, str(f.get("acodec", "")).startswith("mp4a"), "drc" not in str(f.get("format_id")),
                not str(f.get("protocol") or "").startswith("m3u8"), f.get("abr") or f.get("tbr") or 0)
    return max(audio, key=rank)


def pick_video(formats: list[dict], key: str) -> dict | None:
    m = re.match(r"^(\d{3,4})p(60)?$", key)
    if not m:
        return None
    want_h, want_60 = int(m.group(1)), bool(m.group(2))
    cands = [(k, f) for f in formats if (k := _video_key(f))]
    if not cands:
        return None
    heights = sorted({k[0] for k, _ in cands}, reverse=True)
    if want_h in heights:
        h = want_h
    else:
        below = [x for x in heights if x < want_h]
        h = below[0] if below else heights[-1]
    at_h = [(k, f) for k, f in cands if k[0] == h]
    same_fps = [(k, f) for k, f in at_h if k[1] == want_60]
    pool = same_fps or at_h
    prefer_h264 = h <= 1080

    def rank(kf) -> tuple:
        _k, f = kf
        h264 = str(f.get("vcodec", "")).startswith("avc1")
        direct = not str(f.get("protocol") or "").startswith("m3u8")
        video_only = f.get("acodec") in (None, "none")
        return (h264 if prefer_h264 else not h264, direct, video_only, _size(f))
    return max(pool, key=rank)[1]


def choose(formats: list[dict], kind: str, key: str) -> tuple[str, dict]:
    """Returns (yt-dlp format string, {"video": fmt|None, "audio": fmt|None, "key": actual quality key})."""
    audio = best_audio(formats)
    if kind == "mp3":
        return (audio["format_id"] if audio else "bestaudio/best"), {"video": None, "audio": audio, "key": None}
    video = pick_video(formats, key)
    if not video:
        return "bestvideo*+bestaudio/best", {"video": None, "audio": audio, "key": None}
    k = _video_key(video)
    actual = quality_key(k[0], 60 if k[1] else 30)
    if video.get("acodec") not in (None, "none") or not audio:
        return video["format_id"], {"video": video, "audio": None, "key": actual}
    return f"{video['format_id']}+{audio['format_id']}", {"video": video, "audio": audio, "key": actual}
