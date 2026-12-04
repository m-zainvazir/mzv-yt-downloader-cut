"""Talking to YouTube through yt-dlp: listing playlists/channels and reading one video's details.

The parse_* helpers are pure functions (no network) so they can be unit-tested.
"""
from __future__ import annotations

import itertools
import logging
import re
from pathlib import Path
from typing import Any, Callable, Iterator

from . import tools
from .config import CACHE_DIR

log = logging.getLogger("youtube")

LADDER = [144, 240, 360, 480, 720, 1080, 1440, 2160, 4320]
STANDARD_KEYS = ["1080p60", "1080p", "720p60", "720p", "480p", "360p", "240p", "144p"]
_LABEL_RE = re.compile(r"^(\d{3,4})p(\d{2,3})?")
_SOUND_TAG_RE = re.compile(r"\[[^\]]*\]|\([^)]*\)|♪|♫|&gt;&gt;|>>")
_WORD_RE = re.compile(r"[^\W\d_]{2,}", re.UNICODE)
MIN_LYRIC_WORDS = 6


class YtLogger:
    def debug(self, msg: str) -> None:
        if msg.startswith("[debug] "):
            return

    def info(self, msg: str) -> None:
        pass

    def warning(self, msg: str) -> None:
        log.warning(msg)

    def error(self, msg: str) -> None:
        log.error(msg)


# ---------------------------------------------------------------- pure helpers

def snap_height(h: int) -> int:
    return min(LADDER, key=lambda x: abs(x - h))


def quality_key(height: int, fps: float | None) -> str:
    return f"{height}p{'60' if (fps or 30) > 30 else ''}"


def parse_qualities(formats: list[dict], duration: float | None) -> list[dict]:
    """One entry per YouTube quality the video has, best first, with an estimated MP4 size (video + audio)."""
    dur = duration or 0
    best_audio = 0.0
    for f in formats:
        if f.get("vcodec") == "none" and f.get("acodec") not in (None, "none"):
            size = f.get("filesize") or f.get("filesize_approx") or ((f.get("tbr") or 0) * dur * 125)
            if (f.get("ext") == "m4a") and size > best_audio:
                best_audio = size
    found: dict[str, dict] = {}
    for f in formats:
        note = str(f.get("format_note") or "")
        if f.get("vcodec") in (None, "none") or note == "storyboard" or "premium" in note.lower():
            continue  # Premium formats need a YouTube Premium account
        m = _LABEL_RE.match(f.get("format_note") or "")
        if m:
            height = snap_height(int(m.group(1)))
            fps = float(m.group(2)) if m.group(2) else float(f.get("fps") or 30)
        else:
            w, h = f.get("width"), f.get("height")
            if not h:
                continue
            height = snap_height(min(w or h, h))
            fps = float(f.get("fps") or 30)
        key = quality_key(height, fps)
        h264 = str(f.get("vcodec", "")).startswith("avc1")
        direct = not str(f.get("protocol") or "").startswith("m3u8")
        size = f.get("filesize") or f.get("filesize_approx") or ((f.get("tbr") or 0) * dur * 125)
        # The estimate uses the stream we'd pick: H.264 first (up to 1080p), direct over HLS, then the biggest.
        rank = (h264, direct, size)
        cur = found.get(key)
        if cur is None or rank > cur["_rank"]:
            found[key] = {"key": key, "height": height, "fps60": fps > 30, "h264": h264 or bool(cur and cur["h264"]),
                          "_rank": rank, "_v": size}
        elif h264:
            cur["h264"] = True
    out = []
    for q in sorted(found.values(), key=lambda q: (q["height"], q["fps60"]), reverse=True):
        q.pop("_rank")
        q["size"] = int(q.pop("_v") + best_audio) or None
        out.append(q)
    return out


def _track_name(fmts: list[dict], code: str) -> str:
    name = (fmts[0].get("name") if fmts else None) or code
    return re.sub(r"\s*\((auto-generated|Original)\)\s*$", "", name, flags=re.I).strip() or code


def original_language(info: dict) -> str | None:
    auto = info.get("automatic_captions") or {}
    for key in auto:
        if key.endswith("-orig"):
            return key[: -len("-orig")]
    return info.get("language")


def parse_tracks(info: dict) -> list[dict]:
    """Subtitle languages: uploaded, auto-generated (original language) and auto-translated."""
    subs = {k: v for k, v in (info.get("subtitles") or {}).items() if k != "live_chat" and v}
    auto = info.get("automatic_captions") or {}
    orig = original_language(info)
    tracks: dict[str, dict] = {}
    for code, fmts in subs.items():
        tracks[code] = {"lang": code, "name": _track_name(fmts, code), "kinds": ["uploaded"], "auto_key": None}
    if orig:
        key = f"{orig}-orig" if f"{orig}-orig" in auto else (orig if orig in auto else None)
        if key:
            t = tracks.setdefault(orig, {"lang": orig, "name": _track_name(auto[key], orig), "kinds": [], "auto_key": None})
            t["kinds"].append("auto")
            t["auto_key"] = key
    for code, fmts in auto.items():
        if code.endswith("-orig") or code in tracks or not fmts:
            continue
        tracks[code] = {"lang": code, "name": _track_name(fmts, code), "kinds": ["translated"], "auto_key": code}
    order = {"uploaded": 0, "auto": 1, "translated": 2}
    return sorted(tracks.values(), key=lambda t: (order[t["kinds"][0]], t["lang"] != orig, t["name"]))


def parse_chapters(info: dict) -> list[dict]:
    out = []
    for c in info.get("chapters") or []:
        try:
            out.append({"title": c.get("title") or "", "start": float(c["start_time"]), "end": float(c.get("end_time") or 0)})
        except (KeyError, TypeError, ValueError):
            continue
    return out


def caption_has_words(text: str) -> bool:
    """True if a caption file holds real words, not just "[Music]"-style sound tags."""
    lines = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line.startswith(("WEBVTT", "Kind:", "Language:", "NOTE")) or "-->" in line or line.isdigit():
            continue
        lines.append(re.sub(r"<[^>]+>", "", line))
    words = _WORD_RE.findall(_SOUND_TAG_RE.sub(" ", " ".join(lines)))
    return len(set(w.lower() for w in words)) >= MIN_LYRIC_WORDS


def pick_lyrics(tracks: list[dict], orig: str | None) -> tuple[str, dict] | None:
    """Which track becomes the lyrics: uploaded in the song's language first, then auto-generated.

    Returns ("uploaded" | "auto", track) or None. The auto track still needs caption_has_words().
    """
    uploaded = [t for t in tracks if "uploaded" in t["kinds"]]
    if orig:
        for t in uploaded:
            if t["lang"] == orig or t["lang"].split("-")[0] == orig.split("-")[0]:
                return "uploaded", t
    elif uploaded:
        return "uploaded", uploaded[0]
    for t in tracks:
        if "auto" in t["kinds"]:
            return "auto", t
    return None


def upload_date_int(value: Any) -> int | None:
    try:
        return int(value) if value else None
    except (TypeError, ValueError):
        return None


def is_bot_check(message: str) -> bool:
    """YouTube's "Sign in to confirm you're not a bot": usually clears by itself after a short pause."""
    m = (message or "").lower()
    return "not a bot" in m or ("confirm you" in m and "bot" in m)


def is_rate_limited(message: str) -> bool:
    """HTTP 429 / "Too Many Requests": YouTube slows this address down for a while."""
    m = (message or "").lower()
    return "http error 429" in m or "too many requests" in m or "rate-limited" in m or "rate limited" in m


def block_reason(message: str) -> str | None:
    """"bot" or "rate" when YouTube is refusing this address (not this one video), else None."""
    if is_bot_check(message):
        return "bot"
    if is_rate_limited(message):
        return "rate"
    return None


SERVER_BLOCKED = {  # on a server the people using it can't add cookies; the banner above the list explains
    "bot": "YouTube is blocking this server right now. See the message above the list.",
    "rate": "YouTube is limiting this server right now. See the message above the list.",
}


ANSI = re.compile(r"\x1b\[[0-9;]*m")  # yt-dlp colours "ERROR:" when it thinks it writes to a terminal


def is_proxy_failure(message: str) -> bool:
    m = (message or "").lower()
    return "proxyerror" in m or "socks" in m or "tunnel connection failed" in m


def friendly_error(message: str, server: bool = False) -> str:
    message = ANSI.sub("", message or "")
    m = message.lower()
    if "private video" in m:
        return "This video is private, so it will be skipped."
    if is_proxy_failure(m):  # only possible with MZV_YT_PROXY, i.e. on a server
        return "The server can’t reach YouTube through its proxy. Tell the person who runs this server."
    if server and block_reason(m):
        return SERVER_BLOCKED[block_reason(m)]
    if is_bot_check(m):
        return "YouTube asked to confirm you’re not a bot. Add a cookies.txt in Settings, or try again later."
    if "confirm your age" in m or "age-restricted" in m or "inappropriate for some users" in m:
        return "Age-restricted. Add a cookies.txt in Settings to download it."
    if "members-only" in m or "join this channel" in m:
        return "Members-only video."
    if "premiere" in m or "live event will begin" in m or "is_upcoming" in m:
        return "Hasn’t started yet."
    if "not available in your country" in m or "geo" in m and "restrict" in m:
        return "Not available in your country."
    if "429" in m or "too many requests" in m:
        return "YouTube is limiting requests. Try again in a few minutes."
    if "unavailable" in m or "removed" in m or "terminated" in m or "deleted" in m:
        return "This video is unavailable (removed or blocked)."
    short = re.sub(r"^error:\s*(\[[^\]]+\]\s*)?([\w-]{11}:\s*)?", "", message.strip(), flags=re.I)
    return "Couldn’t read this video: " + (short[:160] or "unknown error")


def flat_entry(e: dict, fallback_channel: str | None) -> dict | None:
    vid = e.get("id")
    if not vid or not re.fullmatch(r"[A-Za-z0-9_-]{11}", str(vid)):
        return None
    title = e.get("title") or ""
    reason = None
    if title in ("[Private video]", "[Deleted video]") or e.get("availability") in ("private", "needs_auth", "subscriber_only", "premium_only"):
        reason = "This video is private, so it will be skipped." if "Private" in title or e.get("availability") == "private" else (
            "This video was deleted." if "Deleted" in title else "This video needs a sign-in, so it will be skipped.")
    return {
        "id": vid,
        "title": title,
        "channel": e.get("channel") or e.get("uploader") or fallback_channel or "",
        "duration": e.get("duration"),
        "is_short": "/shorts/" in str(e.get("url") or ""),
        "live_status": e.get("live_status"),
        "unavailable": reason,
    }


# ---------------------------------------------------------------- backend

class YouTubeBackend:
    """Real backend. Every call opens its own YoutubeDL (thread-safe use from worker threads)."""

    def __init__(self, settings_getter: Callable[[], Any], proxy: str | None = None, pot_url: str | None = None):
        self._settings = settings_getter
        self._proxy = proxy  # MZV_YT_PROXY: all YouTube traffic (pages, video, subtitles) goes through it
        self._pot_url = pot_url  # MZV_POT_URL: the bgutil PO-token helper (server only, PLAN §18 C6)

    def _opts(self, **extra: Any) -> dict:
        s = self._settings()
        opts: dict[str, Any] = {
            "quiet": True, "no_warnings": True, "noprogress": True, "skip_download": True,
            "cachedir": str(CACHE_DIR / "yt-dlp"), "logger": YtLogger(),
            "socket_timeout": 20, "retries": 3, "extractor_retries": 2,
        }
        js = tools.find_js_runtime()
        if js:
            opts["js_runtimes"] = {js[0]: {"path": str(js[1])}}
        ff = tools.find_ffmpeg_dir(getattr(s, "ffmpeg_dir", None))
        if ff:
            opts["ffmpeg_location"] = str(ff)
        cookies = getattr(s, "cookies_file", None)
        if cookies:
            opts["cookiefile"] = cookies
        if self._proxy:
            opts["proxy"] = self._proxy
        if self._pot_url:
            opts["extractor_args"] = {"youtubepot-bgutilhttp": {"base_url": [self._pot_url]}}
        opts.update(extra)
        return opts

    def iter_listing(self, url: str, start: int = 0, count: int | None = None) -> Iterator[tuple[str, dict]]:
        """Yields ("meta", {...}) once, then ("entry", {...}) per video, reading pages lazily."""
        from yt_dlp import YoutubeDL

        with YoutubeDL(self._opts(extract_flat="in_playlist")) as ydl:
            info = ydl.extract_info(url, download=False, process=False)
            hops = 0
            while info and info.get("_type") in ("url", "url_transparent") and hops < 3:
                info = ydl.extract_info(info["url"], download=False, process=False)
                hops += 1
            info = info or {}
            channel = info.get("channel") or info.get("uploader")
            yield "meta", {"id": info.get("id"), "title": info.get("title") or "", "channel": channel,
                           "total": info.get("playlist_count")}
            entries = info.get("entries") or []
            stop = None if count is None else start + count
            for e in itertools.islice(entries, start, stop):
                if isinstance(e, dict):
                    item = flat_entry(e, channel)
                    if item:
                        yield "entry", item

    def details(self, video_id: str) -> dict:
        """Full details for one video, including the lyrics check."""
        from yt_dlp import YoutubeDL

        with YoutubeDL(self._opts()) as ydl:
            info = ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=False, process=False)
            out = parse_details(info)
            choice = pick_lyrics(out["tracks"], out["language"])
            out["lyrics"] = None
            if choice:
                source, track = choice
                if source == "uploaded":
                    out["lyrics"] = {"source": "uploaded", "lang": track["lang"]}
                else:
                    text = self._caption_text(ydl, info, track["auto_key"])
                    out["lyrics"] = {"source": "auto", "lang": track["lang"]} if caption_has_words(text) else None
                    out["music_only"] = out["lyrics"] is None and text is not None
            return out

    def storyboard(self, video_id: str) -> dict | None:
        from yt_dlp import YoutubeDL

        with YoutubeDL(self._opts()) as ydl:
            info = ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=False, process=False)
        return parse_storyboards(info)

    # ---- downloading (M5)
    def fetch_media(self, item: dict, subs_needed: dict, tmp: Path, progress: Callable[..., None], cancel) -> dict:
        """Download one video's media (+ thumbnail and needed subtitles) into tmp. Trims via yt-dlp's ranges."""
        from yt_dlp import YoutubeDL
        from yt_dlp.utils import DownloadCancelled, download_range_func

        from . import formats, media

        c = item["choice"]

        def hook(d: dict) -> None:
            if cancel.is_set():
                raise DownloadCancelled()
            fid = (d.get("info_dict") or {}).get("format_id")
            if d.get("status") == "downloading":
                progress(fid=fid, downloaded=d.get("downloaded_bytes") or 0,
                         total=d.get("total_bytes") or d.get("total_bytes_estimate"), speed=d.get("speed"), eta=d.get("eta"))
            elif d.get("status") == "finished":
                progress(fid=fid, finished=True)

        def pp_hook(d: dict) -> None:
            if cancel.is_set():
                raise DownloadCancelled()
            if d.get("status") == "started":
                name = d.get("postprocessor") or ""
                progress(stage={"ExtractAudio": "Converting to MP3", "Merger": "Joining video and audio"}.get(
                    name.replace("FFmpeg", ""), "Processing"))

        keys = {key: (lang, auto) for lang, (key, auto) in subs_needed.items()}
        opts = self._opts(skip_download=False, noplaylist=True, overwrites=True, concurrent_fragment_downloads=4,
                          outtmpl={"default": "media.%(ext)s"}, paths={"home": str(tmp), "temp": str(tmp)},
                          progress_hooks=[hook], postprocessor_hooks=[pp_hook], writethumbnail=bool(c.get("artwork")))
        if keys:
            opts.update(writesubtitles=True, writeautomaticsub=True, subtitlesformat="vtt/srt/best",
                        subtitleslangs=[re.escape(k) for k in keys])
        if c["kind"] == "mp3":
            opts["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": c["q"]}]
        else:
            opts["merge_output_format"] = "mp4"
        trim = c.get("trim")
        reencoded = False
        if trim:
            opts["download_ranges"] = download_range_func(None, [(float(trim["start"]), float(trim["end"]))])
            if c["kind"] == "mp4" and trim.get("mode", "precise") == "precise":
                opts["force_keyframes_at_cuts"] = True
                opts["external_downloader_args"] = {"ffmpeg_o": media.precise_cut_args(media.ffmpeg_exe(self._settings().ffmpeg_dir))}
                reencoded = True

        with YoutubeDL(opts) as ydl:
            raw = ydl.extract_info(item["url"], download=False, process=False)
            fmt, picked = formats.choose(raw.get("formats") or [], c["kind"], c["q"])
            ydl.params["format"] = fmt
            ydl.format_selector = ydl.build_format_selector(fmt)
            planned = {f["format_id"]: (f.get("filesize") or f.get("filesize_approx")) for f in (picked["video"], picked["audio"]) if f}
            progress(planned=planned, stage="Cutting" if trim else "Downloading")
            info = ydl.process_ie_result(raw, download=True)

        reqs = info.get("requested_downloads") or []
        media_path = Path(reqs[0]["filepath"]) if reqs and reqs[0].get("filepath") else None
        if not media_path or not media_path.exists():
            media_path = next((p for p in tmp.glob("media.*") if p.suffix.lower() in (".mp3", ".mp4", ".m4a", ".webm", ".mkv")), None)
        if not media_path:
            raise RuntimeError("The download finished but no file was found.")
        thumb = next((p for ext in ("jpg", "jpeg", "webp", "png") for p in tmp.glob(f"media.{ext}")), None)
        subs = {}
        for key, (lang, auto) in keys.items():
            for ext in ("vtt", "srt"):
                p = tmp / f"media.{key}.{ext}"
                if p.exists():
                    subs[lang] = {"path": p, "auto": auto}
                    break
        h264 = reencoded or str((picked.get("video") or {}).get("vcodec", "")).startswith("avc1")
        return {"media": media_path, "thumb": thumb, "subs": subs, "h264": h264, "key": picked.get("key")}

    def fetch_subs(self, item: dict, subs_needed: dict, tmp: Path, cancel) -> dict:
        """Just the subtitle files ("Download now")."""
        from yt_dlp import YoutubeDL

        keys = {key: (lang, auto) for lang, (key, auto) in subs_needed.items()}
        if not keys:
            return {}
        opts = self._opts(skip_download=True, noplaylist=True, writesubtitles=True, writeautomaticsub=True,
                          subtitlesformat="vtt/srt/best", subtitleslangs=[re.escape(k) for k in keys],
                          outtmpl={"default": "media.%(ext)s"}, paths={"home": str(tmp), "temp": str(tmp)})
        with YoutubeDL(opts) as ydl:
            ydl.extract_info(item["url"], download=True)
        out = {}
        for key, (lang, auto) in keys.items():
            for ext in ("vtt", "srt"):
                p = tmp / f"media.{key}.{ext}"
                if p.exists():
                    out[lang] = {"path": p, "auto": auto}
                    break
        return out

    @staticmethod
    def _caption_text(ydl, info: dict, key: str | None) -> str | None:
        fmts = (info.get("automatic_captions") or {}).get(key or "") or []
        f = next((f for f in fmts if f.get("ext") == "vtt"), None)
        if not f or not f.get("url"):
            return None
        try:
            return ydl.urlopen(f["url"]).read().decode("utf-8", "replace")
        except Exception as exc:  # network trouble: treat as unknown, not "no lyrics"
            log.warning("Caption fetch failed for %s: %s", info.get("id"), exc)
            return None


def parse_storyboards(info: dict) -> dict | None:
    """YouTube's preview sprite sheets: {"small": sheet (~160 px frames), "large": sheet (~320 px)} or None.

    sheet = {"w", "h", "cols", "rows", "fps", "frags": [{"url", "duration"}]}
    """
    sheets = []
    for f in info.get("formats") or []:
        if f.get("format_note") != "storyboard" or not f.get("fragments") or not f.get("columns"):
            continue
        frags = [{"url": fr["url"], "duration": float(fr.get("duration") or 0)} for fr in f["fragments"] if fr.get("url")]
        if frags:
            sheets.append({"w": f.get("width") or 0, "h": f.get("height") or 0, "cols": f["columns"], "rows": f.get("rows") or 1,
                           "fps": float(f.get("fps") or 0.5), "frags": frags})
    if not sheets:
        return None
    small = min(sheets, key=lambda s: abs(s["w"] - 160))
    large = max((s for s in sheets if s["w"] <= 320), key=lambda s: s["w"], default=small)
    return {"small": small, "large": large}


def parse_details(info: dict) -> dict:
    live = info.get("live_status")
    formats = info.get("formats") or []
    qualities = parse_qualities(formats, info.get("duration"))
    tracks = parse_tracks(info)
    return {
        "title": info.get("title") or "",
        "channel": info.get("channel") or info.get("uploader") or "",
        "duration": info.get("duration"),
        "upload_date": upload_date_int(info.get("upload_date")),
        "live_status": live,
        "language": original_language(info),
        "qualities": qualities,
        "max_height": max((q["height"] for q in qualities), default=None),
        "fps60": any(q["fps60"] for q in qualities),
        "tracks": tracks,
        "chapters": parse_chapters(info),
        "is_short": bool(info.get("width") and info.get("height") and info["height"] > info["width"]),
        "storyboard": parse_storyboards(info),  # kept by the engine, sent only when the trim editor asks
    }
