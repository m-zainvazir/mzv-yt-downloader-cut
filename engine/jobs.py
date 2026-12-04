"""The download queue (PLAN §5 Job, §7 Queue, §9 save options).

- Each job holds a snapshot of the video and its choices at click time, so changing the list later
  doesn't change a running download.
- "Downloads at once" (1-4) is read live from Settings.
- Save options: B "folder" (default), C "ask" (folder chosen when you click), A "chrome" (files wait in
  data/outbox until an open tab hands them to Chrome).
- Downloads keep going when the tab closes; the engine runs on its own.
- One queue for everyone (PLAN §18, C2): "downloads at once" is server-wide, but every job belongs to
  a user, who alone sees it, cancels it and receives its files. A "batch" is per user.
"""
from __future__ import annotations

import copy
import logging
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from .config import DATA_DIR, TEMP_DIR
from .history import OWNER
from .media import Cancelled
from .naming import sanitize
from .pipeline import AlreadySaved, finish_media, finish_subtitles, needed_subs
from .youtube import friendly_error, is_bot_check

log = logging.getLogger("jobs")

OUTBOX = DATA_DIR / "outbox"
MAX_WORKERS = 4
PUBLISH_EVERY = 0.3  # seconds between progress updates to the page
KEEP_FINISHED = 300  # finished jobs kept in memory (rows show "Saved")
BOT_RETRY_WAIT = 60  # seconds to wait before the one automatic retry after YouTube's "not a bot" check
MIN_FREE = 1_000_000_000  # server: always leave this much disk free for downloads in progress
SPACE_CHECK_EVERY = 5.0  # seconds between looks at how full the outbox is
WAITING_FOR_SPACE = "Waiting for space on the server"


def folder_size(path: Path) -> int:
    total = 0
    if path.is_dir():
        for f in path.rglob("*"):
            try:
                total += f.stat().st_size if f.is_file() else 0
            except OSError:
                pass
    return total


def q_label(c: dict) -> str:
    if c["kind"] == "mp3":
        return f"MP3 · {c['q']} kbps"
    h = int(c["q"].split("p")[0])
    tag = {4320: " (8K)", 2160: " (4K)", 1440: " (2K)"}.get(h, "")
    return f"MP4 · {h}p{' 60fps' if c['q'].endswith('p60') else ''}{tag}"


def hms(t: float) -> str:
    t = int(round(t))
    return f"{t // 3600:02d}:{(t % 3600) // 60:02d}:{t % 60:02d}"


def describe(item: dict, kind: str) -> str:
    c = item["choice"]
    trim = c.get("trim")
    if kind == "subtitles":
        n = len(c["subs"]["langs"])
        return f"{n} subtitle file{'s' if n != 1 else ''} · .{c['subs']['fmt']}" + (" · trimmed part only, re-timed" if trim else "")
    parts = [q_label(c)]
    if trim:
        parts.append(f"{hms(trim['start'])}–{hms(trim['end'])}")
    if c["kind"] == "mp4" and c["subs"]["with_video"] != "off" and c["subs"]["langs"] and item.get("tracks"):
        parts.append("subtitles burned in" if c["subs"]["with_video"] == "burn" else "subtitles embedded")
    if c["kind"] == "mp3" and c.get("lyrics_on") and item.get("lyrics"):
        parts.append("lyrics (auto-generated)" if item["lyrics"]["source"] == "auto" else "lyrics")
    if c.get("artwork"):
        parts.append("artwork")
    return " · ".join(parts)


class JobManager:
    def __init__(self, backend: Callable[[], Any], bus: Any, settings: Callable[[], Any], history: Any,
                 user_settings: Callable[[str], Any] | None = None):
        """settings: the server-wide view (downloads at once). user_settings(user): that person's view."""
        self._backend = backend
        self._bus = bus
        self._settings = settings
        self._for = user_settings or (lambda _user: settings())
        self._history = history
        self._lock = threading.RLock()
        self._wake = threading.Condition(self._lock)
        self._stop = threading.Event()
        self._jobs: dict[str, dict] = {}
        self._order: list[str] = []
        self._cancel: dict[str, threading.Event] = {}
        self._deliveries: dict[str, list[dict]] = {}
        self._threads: list[threading.Thread] = []
        self._last_pub = 0.0
        self._pub_timer: threading.Timer | None = None
        self._batches: dict[str, dict] = {}  # user -> {"size", "failed", "gen" (bumps each time a batch finishes)}
        self._users: set[str] = set()  # everyone who has had a job, so an emptied list still reaches them
        self.on_batch_done: Callable[[dict], None] | None = None
        self.youtube: Any = None  # YouTubeHealth: told when YouTube refuses or serves a download
        self.keep_hours = 24.0  # browser delivery: finished files wait this long on the server
        self.hide_paths = False  # on a server, job details carry file names, not the server's folders
        # Server (PLAN §18, C5): a limit on files waiting in the outbox, and a clean-up every few minutes.
        self.disk_limit: int | None = None  # bytes; None = no limit (desktop)
        self.housekeep_every: float | None = None  # seconds; None = only when the engine starts (desktop)
        self._space_checked = -1e9
        self._space_ok = True

    # ---- lifecycle
    def start(self) -> None:
        shutil.rmtree(TEMP_DIR, ignore_errors=True)
        TEMP_DIR.mkdir(parents=True, exist_ok=True)
        self._clean_outbox()
        for i in range(MAX_WORKERS):
            t = threading.Thread(target=self._worker, name=f"download-{i + 1}", daemon=True)
            t.start()
            self._threads.append(t)
        if self.housekeep_every:
            t = threading.Thread(target=self._housekeeper, name="outbox-cleanup", daemon=True)
            t.start()
            self._threads.append(t)

    def _housekeeper(self) -> None:
        while not self._stop.wait(self.housekeep_every):
            try:
                self.housekeep()
            except Exception:  # noqa: BLE001 - a failed clean-up must never stop the engine
                log.exception("Outbox clean-up failed")

    def housekeep(self, now: float | None = None) -> None:
        """Delete browser downloads older than keep_hours (waiting or not), and leftovers from before a restart."""
        now = time.time() if now is None else now
        cutoff = now - self.keep_hours * 3600
        changed = False
        with self._lock:
            for job in self._jobs.values():
                if job.get("via_chrome") and job["finished"] and job["finished"] < cutoff and not job.get("expired"):
                    self._expire(job)
                    changed = True
            known = set(self._jobs)
        if OUTBOX.is_dir():
            for d in OUTBOX.iterdir():
                try:
                    if d.name not in known and d.stat().st_mtime < cutoff:
                        shutil.rmtree(d, ignore_errors=True)
                except OSError:
                    pass
        self._space_checked = -1e9  # look again at the next chance
        if changed:
            self._publish(True)

    def _expire(self, job: dict) -> None:
        """Its files are deleted from the server (caller holds the lock)."""
        job["expired"] = True
        self._deliveries.pop(job["id"], None)
        shutil.rmtree(OUTBOX / job["id"], ignore_errors=True)

    def outbox_bytes(self) -> int:
        return folder_size(OUTBOX)

    def _has_space(self) -> bool:
        """Server: is there room for another browser download? Frees room by deleting files already saved."""
        if not self.disk_limit:
            return True
        if time.monotonic() - self._space_checked < SPACE_CHECK_EVERY:
            return self._space_ok
        self._space_checked = time.monotonic()
        used = self.outbox_bytes()
        if used >= self.disk_limit:
            # Oldest first, only files a browser has already taken: waiting ones stay until keep_hours.
            saved = sorted((j for j in self._jobs.values() if j.get("via_chrome") and j["status"] == "done"
                            and not j.get("expired") and j["id"] not in self._deliveries),
                           key=lambda j: j["finished"] or 0)
            for job in saved:
                if used < self.disk_limit:
                    break
                used -= folder_size(OUTBOX / job["id"])
                self._expire(job)
                log.info("Outbox full: deleted %s (already saved)", job["id"])
        try:
            free = shutil.disk_usage(OUTBOX if OUTBOX.is_dir() else DATA_DIR).free
        except OSError:
            free = MIN_FREE + 1
        self._space_ok = used < self.disk_limit and free > MIN_FREE
        return self._space_ok

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            for ev in self._cancel.values():
                ev.set()
            self._wake.notify_all()

    def _clean_outbox(self) -> None:
        """At start: no job is known yet, so anything older than keep_hours goes."""
        if not OUTBOX.is_dir():
            return
        cutoff = time.time() - self.keep_hours * 3600
        for d in OUTBOX.iterdir():
            try:
                if d.stat().st_mtime < cutoff:
                    shutil.rmtree(d, ignore_errors=True)
            except OSError:
                pass

    # ---- reading
    def public(self, job: dict) -> dict:
        out = {k: job[k] for k in ("id", "item_id", "kind", "title", "thumbnail", "desc", "status", "stage", "progress",
                                   "speed", "eta", "error", "files", "dest_dir", "created", "finished")}
        if job.get("via_chrome"):
            # Files handed to the browser: whether they still wait for a tab to take them, when they're deleted,
            # and on a server only their names (the server's folders are nobody's business).
            if self.hide_paths:
                out["files"] = [Path(f).name for f in job["files"]]
                out["dest_dir"] = ""
            out["via_browser"] = True
            out["waiting"] = job["id"] in self._deliveries
            out["expired"] = bool(job.get("expired"))
            out["expires"] = job["finished"] + self.keep_hours * 3600 if job["finished"] else None
        return out

    def list_public(self, user: str | None = None) -> list[dict]:
        """user=None: everyone's jobs (engine-wide checks); otherwise only that person's."""
        with self._lock:
            return [self.public(self._jobs[i]) for i in self._order if user is None or self._jobs[i]["user"] == user]

    def busy(self) -> bool:
        with self._lock:
            return any(j["status"] in ("queued", "active") for j in self._jobs.values())

    def pending_deliveries(self, user: str | None = None) -> list[dict]:
        with self._lock:
            return [{"job_id": jid, "files": files} for jid, files in self._deliveries.items()
                    if user is None or self._owner(jid) == user]

    def _owner(self, job_id: str) -> str | None:
        job = self._jobs.get(job_id)
        return job["user"] if job else None

    def _mine(self, job_id: str, user: str | None) -> dict | None:
        """The job, if it exists and (when user is given) belongs to that user."""
        job = self._jobs.get(job_id)
        return job if job and (user is None or job["user"] == user) else None

    def _batch(self, user: str) -> dict:
        return self._batches.setdefault(user, {"size": 0, "failed": 0, "gen": 0})

    # ---- publishing (throttled)
    def _publish(self, force: bool = False) -> None:
        with self._lock:
            now = time.monotonic()
            if not force and now - self._last_pub < PUBLISH_EVERY:
                if not self._pub_timer:
                    self._pub_timer = threading.Timer(PUBLISH_EVERY, lambda: self._publish(True))
                    self._pub_timer.daemon = True
                    self._pub_timer.start()
                return
            if self._pub_timer:
                self._pub_timer.cancel()
                self._pub_timer = None
            self._last_pub = now
            per_user: dict[str, list[dict]] = {u: [] for u in self._users}
            for i in self._order:
                job = self._jobs[i]
                per_user.setdefault(job["user"], []).append(self.public(job))
        for user, jobs in per_user.items():
            self._bus.publish("jobs", {"jobs": jobs}, user=user)

    # ---- adding
    def add(self, items: list[dict], *, kind: str = "media", dest_dir: Path, own_folder: bool = False,
            via_browser: bool | None = None, user: str = OWNER) -> list[dict]:
        """via_browser: hand finished files to the browser (Settings A, or MZV_DELIVERY=browser).
        None = follow Settings → Where files go. user: whose jobs these are."""
        settings = self._for(user)
        if via_browser is None:
            via_browser = settings.save == "chrome"
        created = []
        with self._lock:
            for it in items:
                snap = copy.deepcopy(it)
                folder = Path(dest_dir)
                src = snap.get("source") or {}
                if own_folder and src.get("folder") and not via_browser:
                    folder = folder / sanitize(src["folder"])
                job_id = uuid.uuid4().hex[:12]
                if via_browser:
                    folder = OUTBOX / job_id
                job = {
                    "id": job_id, "user": user, "item_id": snap["id"], "kind": kind, "item": snap,
                    "title": snap.get("title") or snap["id"], "thumbnail": snap.get("thumbnail") or "",
                    "desc": describe(snap, kind), "status": "queued", "stage": "", "progress": 0.0, "speed": None,
                    "eta": None, "error": None, "files": [], "dest_dir": str(folder), "via_chrome": via_browser,
                    "if_exists": settings.if_exists, "created": time.time(), "finished": None, "tmp": None,
                }
                self._jobs[job_id] = job
                self._order.insert(0, job_id)
                self._cancel[job_id] = threading.Event()
                created.append(job)
            self._batch(user)["size"] += len(created)
            self._users.add(user)
            self._prune()
            self._wake.notify_all()
        self._publish(True)
        return created

    def _prune(self) -> None:
        finished = [i for i in self._order if self._jobs[i]["status"] in ("done", "skipped", "cancelled")]
        for jid in finished[KEEP_FINISHED:]:
            self._order.remove(jid)
            self._jobs.pop(jid, None)
            self._cancel.pop(jid, None)

    # ---- control
    def cancel(self, job_id: str, user: str | None = None) -> bool:
        with self._lock:
            job = self._mine(job_id, user)
            if not job or job["status"] not in ("queued", "active"):
                return False
            self._cancel[job_id].set()
            if job["status"] == "queued":
                job["status"], job["finished"] = "cancelled", time.time()
                self._order.remove(job_id)
                self._jobs.pop(job_id)
        self._publish(True)
        self._check_batch_done(job["user"])
        return True

    def retry(self, job_id: str, user: str | None = None) -> bool:
        """Queue a failed job again, exactly as it was (same video snapshot, choices, kind and folder)."""
        with self._lock:
            job = self._mine(job_id, user)
            if not job or job["status"] != "failed":
                return False
            job.update(status="queued", stage="", progress=0.0, speed=None, eta=None, error=None, files=[],
                       finished=None, tmp=None, created=time.time())
            self._cancel[job_id] = threading.Event()
            self._order.remove(job_id)
            self._order.insert(0, job_id)
            batch = self._batch(job["user"])
            if batch["size"] and job.get("failed_gen") == batch["gen"]:
                batch["failed"] -= 1  # its batch is still running: it's already counted there
            else:
                batch["size"] += 1
            self._wake.notify_all()
        self._publish(True)
        return True

    def dismiss(self, job_id: str, user: str | None = None) -> None:
        with self._lock:
            job = self._mine(job_id, user)
            if job and job["status"] not in ("queued", "active"):
                self._order.remove(job_id)
                self._jobs.pop(job_id)
        self._publish(True)

    def forget_user(self, user: str) -> None:
        """A removed person: stop their downloads and drop their jobs and waiting files."""
        with self._lock:
            mine = [jid for jid, j in self._jobs.items() if j["user"] == user]
            for jid in mine:
                self._cancel[jid].set()
                if self._jobs[jid]["status"] != "active":  # an active one removes itself when it stops
                    self._order.remove(jid)
                    self._jobs.pop(jid)
                self._deliveries.pop(jid, None)
                shutil.rmtree(OUTBOX / jid, ignore_errors=True)
            self._users.discard(user)
            self._batches.pop(user, None)

    def claim_delivery(self, job_id: str, user: str | None = None) -> list[dict] | None:
        with self._lock:
            if user is not None and self._owner(job_id) != user:
                return None
            return self._deliveries.pop(job_id, None)

    def delivery_file(self, job_id: str, index: int, user: str | None = None) -> Path | None:
        with self._lock:
            job = self._mine(job_id, user)
            if not job or not job.get("via_chrome") or index >= len(job["files"]):
                return None
            return Path(job["files"][index])

    # ---- workers
    def _take(self) -> dict | None:
        with self._lock:
            while not self._stop.is_set():
                limit = max(1, min(MAX_WORKERS, int(self._settings().parallel)))
                active = sum(1 for j in self._jobs.values() if j["status"] == "active")
                if active < limit:
                    for jid in reversed(self._order):  # oldest first
                        job = self._jobs[jid]
                        if job["status"] != "queued":
                            continue
                        if job["via_chrome"] and not self._has_space():
                            if job["stage"] != WAITING_FOR_SPACE:
                                job["stage"] = WAITING_FOR_SPACE
                                self._publish()
                            continue
                        job["status"], job["stage"] = "active", "Starting"
                        return job
                self._wake.wait(1.0)
        return None

    def _worker(self) -> None:
        while not self._stop.is_set():
            job = self._take()
            if not job:
                return
            self._publish(True)
            self._run(job)
            with self._lock:
                self._wake.notify_all()
            self._publish(True)
            self._check_batch_done(job["user"])

    def _run(self, job: dict) -> None:
        cancel = self._cancel[job["id"]]
        settings = self._for(job["user"])
        tmp = TEMP_DIR / job["id"]
        tmp.mkdir(parents=True, exist_ok=True)
        job["tmp"] = str(tmp)
        backend = self._backend()

        def stage(text: str) -> None:
            job["stage"] = text
            self._publish()

        progress = _Progress(job, self._publish)

        def fetch():
            if job["kind"] == "subtitles":
                stage("Getting subtitles")
                return backend.fetch_subs(job["item"], needed_subs(job["item"], download_now=True), tmp, cancel)
            stage("Downloading")
            return backend.fetch_media(job["item"], needed_subs(job["item"]), tmp, progress, cancel)

        try:
            try:
                fetched = fetch()
            except Exception as exc:  # noqa: BLE001
                if cancel.is_set() or not is_bot_check(str(exc)):
                    raise
                # YouTube's "confirm you're not a bot" usually clears after a short pause: wait, then try once more.
                log.warning("Job %s: YouTube bot check; retrying in %ss", job["id"], BOT_RETRY_WAIT)
                for left in range(BOT_RETRY_WAIT, 0, -1):
                    stage(f"YouTube asked for a pause · trying again in {left} s")
                    if cancel.wait(1):
                        raise Cancelled() from None
                shutil.rmtree(tmp, ignore_errors=True)
                tmp.mkdir(parents=True, exist_ok=True)
                job["progress"] = 0.0
                progress = _Progress(job, self._publish)
                fetched = fetch()
            if job["kind"] == "subtitles":
                files = finish_subtitles(job, fetched, settings)
            else:
                if cancel.is_set():
                    raise Cancelled()
                job["progress"] = 100.0
                files = finish_media(job, fetched, settings, cancel, stage)
            paths = [str(f) for f in files]
            delivery = None
            with self._lock:
                job["files"] = paths
                if job["via_chrome"]:  # register the hand-off before the job shows as done
                    delivery = [{"url": f"/api/files/{job['id']}/{i}", "name": Path(f).name} for i, f in enumerate(paths)]
                    self._deliveries[job["id"]] = delivery
                job.update(status="done", stage="", progress=100.0, finished=time.time())
            self._record(job)
            if self.youtube:
                self.youtube.worked()
            if delivery:
                self._bus.publish("deliver", {"job_id": job["id"], "files": delivery}, user=job["user"])
        except AlreadySaved:
            job.update(status="skipped", stage="", error="Already saved (Settings: if a file exists, Skip).", finished=time.time())
        except Exception as exc:  # noqa: BLE001 — every failure becomes a readable message on the job
            if cancel.is_set() or isinstance(exc, Cancelled) or type(exc).__name__ in ("DownloadCancelled",):
                with self._lock:
                    if job["id"] in self._jobs:
                        self._order.remove(job["id"])
                        self._jobs.pop(job["id"])
            else:
                log.exception("Job %s failed", job["id"])
                with self._lock:
                    batch = self._batch(job["user"])
                    batch["failed"] += 1
                    job["failed_gen"] = batch["gen"]
                from_ytdlp = type(exc).__module__.startswith("yt_dlp")
                if self.youtube:
                    self.youtube.failed(str(exc))
                job.update(status="failed", stage="", error=self._explain(str(exc)) if from_ytdlp else (str(exc)[:300] or type(exc).__name__),
                           finished=time.time())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
            job["speed"], job["eta"] = None, None

    def _explain(self, message: str) -> str:
        return self.youtube.explain(message) if self.youtube else friendly_error(message)

    def _record(self, job: dict) -> None:
        if not self._history:
            return
        files = job["files"]
        try:
            self._history.add({
                "id": job["id"], "video_id": job["item_id"], "title": job["title"], "channel": job["item"].get("channel", ""),
                "kind": job["kind"], "desc": job["desc"], "path": files[0] if files else "", "files": files,
                "thumbnail": job["thumbnail"], "finished": job["finished"], "snapshot": job["item"],
            }, user=job["user"])
            self._bus.publish("history", {"items": self._history.list(job["user"])}, user=job["user"])
        except Exception:
            log.exception("Couldn't save history")

    def _check_batch_done(self, user: str) -> None:
        with self._lock:
            batch = self._batch(user)
            if batch["size"] == 0 or any(j["status"] in ("queued", "active") and j["user"] == user
                                         for j in self._jobs.values()):
                return
            size, failed = batch["size"], batch["failed"]
            batch.update(size=0, failed=0, gen=batch["gen"] + 1)
        summary = {"count": size, "failed": failed, "user": user}
        if self.on_batch_done:
            try:
                self.on_batch_done(summary)
            except Exception:
                log.exception("Batch-done hook failed")


class _Progress:
    """Turns yt-dlp's per-stream progress into one percentage for the job."""

    def __init__(self, job: dict, publish: Callable[[], None]):
        self.job = job
        self.publish = publish
        self.planned: dict[str, float] = {}
        self.got: dict[str, float] = {}

    def __call__(self, **kw: Any) -> None:
        job = self.job
        if "planned" in kw:
            self.planned = {k: float(v) for k, v in kw["planned"].items() if v}
        if "stage" in kw:
            job["stage"] = kw["stage"]
        fid = kw.get("fid")
        if fid and kw.get("downloaded") is not None:
            self.got[fid] = float(kw["downloaded"])
            if fid not in self.planned and kw.get("total"):
                self.planned[fid] = float(kw["total"])
        if fid and kw.get("finished"):
            self.got[fid] = self.planned.get(fid, self.got.get(fid, 0.0))
        total = sum(self.planned.values())
        if total:
            done = sum(min(self.got.get(k, 0.0), v) for k, v in self.planned.items())
            job["progress"] = max(job["progress"], min(99.0, done * 100.0 / total))
        if kw.get("speed") is not None:
            job["speed"] = kw["speed"]
        if kw.get("eta") is not None:
            job["eta"] = kw["eta"]
        self.publish()
