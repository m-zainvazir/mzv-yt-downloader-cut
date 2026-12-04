"""The current list (PLAN §5, §7).

- resolve(): pasted links -> a new list (each fetch replaces the list).
- Playlists are listed in full; channels list the newest 15, then 50 per load_more().
- Detail workers fill in qualities, subtitle tracks, chapters and the lyrics check, a few at a time.
- The user's choices per video live here too, so every open tab and a reopened app see the same list.
- Saved to data/list.json (restored when Settings -> "When the app opens" is "Last list").
"""
from __future__ import annotations

import json
import logging
import os
import queue
import re
import threading
import time
from typing import Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .config import DATA_DIR
from .links import TAB_LABEL, Link, split_links
from .youtube import friendly_error

log = logging.getLogger("listing")

LIST_FILE = DATA_DIR / "list.json"
FIRST_PAGE, NEXT_PAGE = 15, 50
DETAIL_WORKERS = 3
DETAIL_SPACING = 0.4        # seconds each worker waits between videos (gentle on YouTube)
RATE_LIMIT_PAUSE = 30.0     # seconds to wait after YouTube says "too many requests"
BATCH = 50                  # list entries per "added" event
MP3_RATES = ("320", "256", "192", "160", "128", "96", "64")
MP4_KEY = re.compile(r"^\d{3,4}p(60)?$")
SUB_FORMATS = ("srt", "vtt", "ass", "lrc")


# ---------------------------------------------------------------- choices

class TrimChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    mode: Literal["fast", "precise"] = "precise"


class SubsPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    langs: list[str] | None = Field(None, max_length=60)
    fmt: Literal["srt", "vtt", "ass", "lrc"] | None = None
    with_video: Literal["off", "embed", "burn"] | None = None


class ChoicePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["mp3", "mp4"] | None = None
    q: str | None = None
    trim: TrimChoice | None = None
    subs: SubsPatch | None = None
    lyrics_on: bool | None = None
    lyrics_lang: str | None = Field(None, max_length=20)
    artwork: bool | None = None
    compat_h264: bool | None = None


class PatchError(ValueError):
    pass


def default_choice(settings: Any) -> dict:
    return {"kind": settings.default_kind, "q": settings.default_q, "trim": None, "compat_h264": False,
            "subs": {"langs": [], "fmt": "srt", "with_video": "off"}, "lyrics_on": False, "lyrics_lang": None,
            "artwork": True}


def apply_choice(item: dict, raw_patch: dict) -> None:
    """Validate and apply one patch to an item's choice. Raises PatchError."""
    try:
        p = ChoicePatch.model_validate(raw_patch)
    except ValidationError as exc:
        raise PatchError(exc.errors()[0].get("msg", "invalid change")) from exc
    choice = dict(item["choice"])
    fields = p.model_fields_set
    if "kind" in fields and p.kind:
        choice["kind"] = p.kind
    if "q" in fields and p.q is not None:
        choice["q"] = p.q
    if choice["kind"] == "mp3" and choice["q"] not in MP3_RATES:
        if "q" in fields:
            raise PatchError(f"MP3 bitrate must be one of {', '.join(MP3_RATES)}")
        choice["q"] = "128"
    if choice["kind"] == "mp4" and not MP4_KEY.match(choice["q"]):
        if "q" in fields:
            raise PatchError("MP4 quality must look like 1080p or 1080p60")
        choice["q"] = (item.get("qualities") or [{"key": "720p"}])[0]["key"] if item.get("qualities") else "720p"
    if "trim" in fields:
        if p.trim is None:
            choice["trim"] = None
        else:
            dur = item.get("duration")
            if p.trim.end <= p.trim.start:
                raise PatchError("The end must be after the start")
            if dur and p.trim.end > dur + 0.5:
                raise PatchError("The end is past the end of the video")
            full = p.trim.start <= 0 and dur and p.trim.end >= dur - 0.5
            choice["trim"] = None if full else p.trim.model_dump()
    if "subs" in fields and p.subs is not None:
        subs = dict(choice["subs"])
        for k, v in p.subs.model_dump(exclude_unset=True).items():
            if v is not None:
                subs[k] = v
        choice["subs"] = subs
    if "lyrics_lang" in fields:
        lang = p.lyrics_lang
        if lang and not any(t["lang"] == lang for t in item.get("tracks") or []):
            raise PatchError("That language isn’t available for this video")
        choice["lyrics_lang"] = lang or None
    for flag in ("lyrics_on", "artwork", "compat_h264"):
        if flag in fields and getattr(p, flag) is not None:
            choice[flag] = getattr(p, flag)
    item["choice"] = choice


def new_item(entry: dict, source: dict | None, settings: Any) -> dict:
    vid = entry["id"]
    unavailable = entry.get("unavailable")
    return {
        "id": vid,
        "url": f"https://www.youtube.com/watch?v={vid}",
        "title": entry.get("title") or "",
        "channel": entry.get("channel") or "",
        "duration": entry.get("duration"),
        "upload_date": None,
        "thumbnail": entry.get("thumbnail", f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg"),
        "status": "unavailable" if unavailable else "listed",
        "reason": unavailable,
        "source": source,
        "is_short": bool(entry.get("is_short")),
        "live_status": entry.get("live_status"),
        "language": None,
        "qualities": [],
        "max_height": None,
        "fps60": False,
        "tracks": [],
        "chapters": [],
        "lyrics": None,
        "music_only": False,
        "choice": default_choice(settings),
    }


def apply_details(item: dict, d: dict) -> None:
    for key in ("duration", "upload_date", "live_status", "language", "qualities", "max_height", "fps60",
                "tracks", "chapters", "lyrics"):
        item[key] = d.get(key, item.get(key))
    item["music_only"] = bool(d.get("music_only"))
    item["is_short"] = item["is_short"] or bool(d.get("is_short"))
    if d.get("title"):
        item["title"] = d["title"]
    if d.get("channel"):
        item["channel"] = d["channel"]
    live = item.get("live_status")
    if live == "is_live":
        item["status"], item["reason"] = "unavailable", "Live right now. It can be downloaded once the stream has ended."
    elif live == "is_upcoming":
        item["status"], item["reason"] = "unavailable", "Hasn’t started yet."
    elif live == "post_live":
        item["status"], item["reason"] = "unavailable", "The stream just ended and YouTube is still processing it. Try again later."
    elif not item["qualities"]:
        item["status"], item["reason"] = "unavailable", "YouTube didn’t offer any downloadable formats for this video."
    else:
        item["status"], item["reason"] = "ready", None
    subs = item["choice"]["subs"]
    if not subs["langs"] and item["tracks"]:
        first = next((t for t in item["tracks"] if "uploaded" in t["kinds"]), None) or \
            next((t for t in item["tracks"] if "auto" in t["kinds"]), None)
        if first:
            item["choice"]["subs"] = {**subs, "langs": [first["lang"]]}


# ---------------------------------------------------------------- manager

class ListManager:
    def __init__(self, backend: Callable[[], Any], bus: Any, settings: Callable[[], Any], *,
                 workers: int = DETAIL_WORKERS, spacing: float = DETAIL_SPACING, path=LIST_FILE):
        self._backend = backend
        self._bus = bus
        self._settings = settings
        self._workers = workers
        self._spacing = spacing
        self._path = path
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._queue: queue.Queue = queue.Queue()
        self._threads: list[threading.Thread] = []
        self._save_timer: threading.Timer | None = None
        self.youtube: Any = None  # YouTubeHealth: told when YouTube refuses or answers
        self._gen = 0
        self._items: dict[str, dict] = {}
        self._order: list[str] = []
        self._sources: list[dict] = []
        self._own_folder = False
        self._resolving = False
        self._next_sid = 1
        self._demo_thumbs = False  # demo videos have no YouTube thumbnails
        self._boards: dict[str, dict] = {}  # storyboards, sent only when the trim editor asks

    def _explain(self, message: str) -> str:
        return self.youtube.explain(message) if self.youtube else friendly_error(message)

    # ---- lifecycle
    def start(self) -> None:
        self.restore()
        for i in range(self._workers):
            t = threading.Thread(target=self._worker, name=f"details-{i + 1}", daemon=True)
            t.start()
            self._threads.append(t)

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            if self._save_timer:
                self._save_timer.cancel()
        self._save_now()

    # ---- reading
    def _meta_locked(self) -> dict:
        items = [self._items[i] for i in self._order]
        checked = sum(1 for it in items if it["status"] not in ("listed", "checking"))
        return {
            "gen": self._gen,
            "title": self._title_locked(),
            "resolving": self._resolving,
            "own_folder": self._own_folder,
            "sources": [dict(s) for s in self._sources],
            "counts": {"total": len(items), "unavailable": sum(1 for it in items if it["status"] == "unavailable"),
                       "checked": checked},
        }

    def _title_locked(self) -> str:
        names = [s["title"] for s in self._sources if s["kind"] in ("playlist", "channel") and s.get("title")]
        if not names:
            return "Your links"
        if len(names) == 1:
            return names[0]
        if len(names) == 2:
            return f"{names[0]} + {names[1]}"
        return f"{names[0]} + {len(names) - 1} more"

    def meta(self) -> dict:
        with self._lock:
            return self._meta_locked()

    def snapshot(self) -> dict:
        with self._lock:
            return {**self._meta_locked(), "items": [self._items[i] for i in self._order]}

    def storyboard(self, video_id: str) -> dict | None:
        with self._lock:
            return self._boards.get(video_id)

    def remember_storyboard(self, video_id: str, board: dict | None) -> None:
        if board:
            with self._lock:
                self._boards[video_id] = board

    def item(self, video_id: str) -> dict | None:
        with self._lock:
            it = self._items.get(video_id)
            return json.loads(json.dumps(it)) if it else None

    # ---- publishing (call with the lock held so events go out in order)
    def _pub_meta(self) -> None:
        self._bus.publish("meta", self._meta_locked())

    def _pub_items(self, ids: list[str]) -> None:
        items = [self._items[i] for i in ids if i in self._items]
        if items:
            self._bus.publish("items", {"gen": self._gen, "items": items})

    # ---- resolving
    def resolve(self, text: str, mix: dict[str, str] | None = None, tabs: dict[str, str] | None = None) -> dict:
        links = [l for l in split_links(text) if l.type != "bad"]
        if not links:
            raise PatchError("Paste a YouTube video, playlist, Shorts or channel link first.")
        with self._lock:
            self._gen += 1
            gen = self._gen
            self._items.clear()
            self._order.clear()
            self._sources.clear()
            self._own_folder = bool(self._settings().new_playlist_folder)
            self._resolving = True
            self._bus.publish("list", {**self._meta_locked(), "items": []})
        threading.Thread(target=self._resolve_run, args=(gen, links, mix or {}, tabs or {}),
                         name="resolve", daemon=True).start()
        return self.meta()

    def _resolve_run(self, gen: int, links: list[Link], mix: dict, tabs: dict) -> None:
        backend = self._backend()
        try:
            for link in links:
                if gen != self._gen or self._stop.is_set():
                    return
                as_video = link.type in ("video", "short", "live") or (link.type == "mixed" and mix.get(link.raw, "video") == "video")
                if as_video:
                    entry = {"id": link.video_id, "is_short": link.type == "short"}
                    if self._demo_thumbs:
                        entry["thumbnail"] = ""
                    self._add_entries(gen, [entry], None)
                elif link.type in ("playlist", "mixed"):
                    self._list_source(gen, backend, "playlist", link.playlist_url)
                elif link.type == "channel":
                    tab = tabs.get(link.raw) or link.tab or "videos"
                    if tab not in TAB_LABEL:
                        tab = "videos"
                    self._list_source(gen, backend, "channel", link.channel_tab_url(tab), tab=tab, count=FIRST_PAGE)
        except Exception:
            log.exception("Resolve failed")
        finally:
            with self._lock:
                if gen == self._gen:
                    self._resolving = False
                    self._pub_meta()
            self._schedule_save()

    def _list_source(self, gen: int, backend: Any, kind: str, url: str, *, tab: str | None = None,
                     count: int | None = None, start: int = 0, sid: int | None = None) -> None:
        with self._lock:
            if gen != self._gen:
                return
            if sid is None:
                src = {"sid": self._next_sid, "kind": kind, "url": url, "tab": tab, "title": "", "folder": "",
                       "shown": 0, "total": None, "has_more": False, "loading": True, "error": None}
                self._next_sid += 1
                self._sources.append(src)
            else:
                src = next(s for s in self._sources if s["sid"] == sid)
                src["loading"] = True
            self._pub_meta()
        got = 0
        batch: list[dict] = []
        try:
            for what, data in backend.iter_listing(url, start, count):
                if gen != self._gen or self._stop.is_set():
                    return
                if what == "meta":
                    with self._lock:
                        name = data.get("channel") or data.get("title") or ""
                        if kind == "channel":
                            name = data.get("channel") or re.sub(r"\s+-\s+\w+$", "", data.get("title") or "")
                            src["title"] = f"{name} · {TAB_LABEL.get(tab or 'videos', 'Videos')}"
                            src["folder"] = name
                        else:
                            src["title"] = data.get("title") or "Playlist"
                            src["folder"] = src["title"]
                        src["total"] = data.get("total")
                        self._pub_meta()
                    continue
                got += 1
                batch.append(data)
                if len(batch) >= BATCH:
                    self._add_entries(gen, batch, src)
                    batch = []
            if batch:
                self._add_entries(gen, batch, src)
            if self.youtube:
                self.youtube.worked()
            with self._lock:
                src["shown"] = start + got
                total = src.get("total")
                src["has_more"] = kind == "channel" and count is not None and got >= count and (total is None or src["shown"] < total)
        except Exception as exc:
            log.warning("Listing %s failed: %s", url, exc)
            if self.youtube:
                self.youtube.failed(str(exc))
            with self._lock:
                src["error"] = self._explain(str(exc))
                self._bus.publish("notice", {"level": "error", "text": src["error"]})
        finally:
            with self._lock:
                src["loading"] = False
                if gen == self._gen:
                    self._pub_meta()

    def _add_entries(self, gen: int, entries: list[dict], src: dict | None) -> None:
        settings = self._settings()
        source = {"sid": src["sid"], "kind": src["kind"], "folder": src["folder"]} if src else None
        added = []
        with self._lock:
            if gen != self._gen:
                return
            for e in entries:
                if not e.get("id") or e["id"] in self._items:
                    continue
                item = new_item(e, source, settings)
                self._items[item["id"]] = item
                self._order.append(item["id"])
                added.append(item)
                if item["status"] == "listed":
                    self._queue.put((gen, item["id"]))
            if added:
                self._bus.publish("added", {"gen": gen, "items": added})
                self._pub_meta()
        if added:
            self._schedule_save()

    def load_more(self, sid: int | None = None) -> dict:
        with self._lock:
            src = next((s for s in self._sources if s["kind"] == "channel" and s["has_more"] and not s["loading"]
                        and (sid is None or s["sid"] == sid)), None)
            if not src:
                raise PatchError("There’s nothing more to load.")
            gen = self._gen
            args = (gen, self._backend(), "channel", src["url"])
            kwargs = {"tab": src["tab"], "count": NEXT_PAGE, "start": src["shown"], "sid": src["sid"]}
            src["loading"] = True
            self._pub_meta()
        threading.Thread(target=self._list_source, args=args, kwargs=kwargs, name="load-more", daemon=True).start()
        return self.meta()

    def clear(self) -> dict:
        with self._lock:
            self._gen += 1
            self._items.clear()
            self._order.clear()
            self._sources.clear()
            self._resolving = False
            self._bus.publish("list", {**self._meta_locked(), "items": []})
        self._schedule_save()
        return self.meta()

    # ---- choices
    def patch(self, changes: list[dict]) -> list[dict]:
        with self._lock:
            staged: dict[str, dict] = {}
            for ch in changes:
                vid = ch.get("id")
                if vid not in self._items:
                    raise PatchError(f"Unknown video: {vid}")
                item = staged.get(vid) or json.loads(json.dumps(self._items[vid]))
                apply_choice(item, ch.get("patch") or {})
                staged[vid] = item
            for vid, item in staged.items():
                self._items[vid]["choice"] = item["choice"]
            self._pub_items(list(staged))
            out = [self._items[v] for v in staged]
        self._schedule_save()
        return out

    def set_own_folder(self, on: bool) -> dict:
        with self._lock:
            self._own_folder = bool(on)
            self._pub_meta()
        self._schedule_save()
        return self.meta()

    def recheck(self, video_id: str) -> None:
        with self._lock:
            item = self._items.get(video_id)
            if not item:
                raise PatchError(f"Unknown video: {video_id}")
            item["status"], item["reason"] = "listed", None
            self._queue.put((self._gen, video_id))
            self._pub_items([video_id])

    # ---- details workers
    def _worker(self) -> None:
        while not self._stop.is_set():
            try:
                gen, vid = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue
            with self._lock:
                item = self._items.get(vid)
                if gen != self._gen or not item or item["status"] != "listed":
                    continue
                item["status"] = "checking"
                self._pub_items([vid])
            try:
                details = self._backend().details(vid)
                error = None
            except Exception as exc:  # yt-dlp raises DownloadError/ExtractorError with readable text
                details, error = None, str(exc)
            if error and ("429" in error or "too many requests" in error.lower()):
                log.warning("Rate limited on %s; pausing %ss", vid, RATE_LIMIT_PAUSE)
                with self._lock:
                    if gen == self._gen and vid in self._items:
                        self._items[vid]["status"] = "listed"
                        self._queue.put((gen, vid))
                        self._pub_items([vid])
                self._stop.wait(RATE_LIMIT_PAUSE)
                continue
            with self._lock:
                item = self._items.get(vid)
                if gen == self._gen and item:
                    if details:
                        apply_details(item, details)
                        if details.get("storyboard"):
                            if len(self._boards) > 300:
                                self._boards.pop(next(iter(self._boards)))
                            self._boards[vid] = details["storyboard"]
                    else:
                        item["status"], item["reason"] = "unavailable", self._explain(error or "")
                        if self.youtube:
                            self.youtube.failed(error or "")
                    self._pub_items([vid])
                    self._pub_meta()
            self._schedule_save()
            if self._spacing:
                self._stop.wait(self._spacing)

    # ---- saving and restoring
    def _schedule_save(self) -> None:
        with self._lock:
            if self._save_timer:
                self._save_timer.cancel()
            self._save_timer = threading.Timer(1.0, self._save_now)
            self._save_timer.daemon = True
            self._save_timer.start()

    def _save_now(self) -> None:
        with self._lock:
            data = {"version": 1, "own_folder": self._own_folder, "next_sid": self._next_sid,
                    "sources": [{**s, "loading": False} for s in self._sources],
                    "items": [self._items[i] for i in self._order]}
            text = json.dumps(data, ensure_ascii=False)
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_suffix(".tmp")
            tmp.write_text(text, encoding="utf-8")
            os.replace(tmp, self._path)
        except OSError as exc:
            log.warning("Couldn't save the list: %s", exc)

    def restore(self) -> None:
        if self._settings().on_open != "last":
            return
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        with self._lock:
            self._gen += 1
            self._own_folder = bool(data.get("own_folder"))
            self._next_sid = int(data.get("next_sid") or 1)
            self._sources = [s for s in data.get("sources") or [] if isinstance(s, dict)]
            for item in data.get("items") or []:
                if not isinstance(item, dict) or not item.get("id") or item["id"] in self._items:
                    continue
                self._items[item["id"]] = item
                self._order.append(item["id"])
                if item.get("status") in ("listed", "checking"):
                    item["status"] = "listed"
                    self._queue.put((self._gen, item["id"]))
