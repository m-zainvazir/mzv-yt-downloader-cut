"""The FastAPI app: security guard, unlock flow, static files and the API (PLAN §6).

Security (PLAN §13):
- Desktop: listens on 127.0.0.1 only. Server profile (PLAN §18): see engine/deploy.py.
- Host header must be 127.0.0.1:<port>, localhost:<port> or the public address (blocks DNS-rebinding pages).
- Requests that change things must come from our own page (Origin check).
- /api/* needs the key cookie. The cookie is set when the launcher opens the tab
  with a one-time code, so no other website or program can drive the engine.
"""
from __future__ import annotations

import asyncio
import contextlib
import hmac
import logging
import os
import secrets
import shutil
import threading
import time
from pathlib import Path
from typing import Any, Callable, Literal

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from . import browsers, deploy as deployment, dialogs, notify, tools, updater
from .config import APP_NAME, COOKIE_NAME, DATA_DIR, WEB_DIR
from .deploy import Deploy
from .events import EventBus
from .history import History
from .jobs import OUTBOX, JobManager
from .listing import DETAIL_SPACING, DETAIL_WORKERS, ListManager, PatchError
from .settings import AdminOnly, SERVER_FIELDS, SettingsStore
from .workspaces import OWNER, Workspace, Workspaces

LAUNCH_CODE_TTL = 60  # seconds a one-time launch code stays valid
IDLE_EXIT = 120       # seconds with no tab and nothing running before the engine exits
log = logging.getLogger("server")

LOCKED_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{name}</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>body{{font-family:system-ui,'Segoe UI',sans-serif;background:#f4f5f7;color:#15171c;display:grid;place-items:center;min-height:100vh;margin:0}}
div{{max-width:420px;padding:24px;text-align:center}}@media (prefers-color-scheme:dark){{body{{background:#0b0c10;color:#ecedf1}}}}</style></head>
<body><div><h1 style="font-size:20px">{name}</h1><p>Open the app from its desktop shortcut.</p></div></body></html>"""


class NotOnServer(Exception):
    """A desktop-only helper was asked for on a server."""


class ResolveBody(BaseModel):
    text: str = Field(max_length=200_000)
    mix: dict[str, Literal["video", "playlist"]] = {}
    tabs: dict[str, Literal["videos", "shorts", "live"]] = {}


class MoreBody(BaseModel):
    sid: int | None = None


class PatchBody(BaseModel):
    changes: list[dict[str, Any]] = Field(max_length=5000)


class OwnFolderBody(BaseModel):
    on: bool


class PickBody(BaseModel):
    initial: str | None = None
    what: Literal["cookies", "browser"] = "cookies"


class JobsBody(BaseModel):
    ids: list[str] = Field(max_length=5000)


class PathBody(BaseModel):
    path: str = Field(max_length=2000)


class UpdateBody(BaseModel):
    pre: bool = False


def make_backend(demo: bool, settings: SettingsStore):
    if demo:
        from .demo import DemoBackend

        backend = DemoBackend(settings.get)
    else:
        from .youtube import YouTubeBackend

        backend = YouTubeBackend(settings.get)
    return lambda: backend


def create_app(secret: str, port: int, *, demo: bool | None = None, workers: int = DETAIL_WORKERS,
               spacing: float | None = None, deploy: Deploy | None = None,
               identify: Callable[[Request], str] | None = None) -> FastAPI:
    """identify(request) -> user id: who is asking. Until log-in exists (C3) everyone is the owner."""
    if demo is None:
        demo = os.environ.get("MZV_DEMO") == "1"
    deploy = deploy or deployment.get()
    identify = identify or (lambda _request: OWNER)
    bus = EventBus()
    settings = SettingsStore()  # server-wide settings, and the owner's personal ones (PLAN §18, C2)
    tools.ensure_ffmpeg_on_path(settings.get().ffmpeg_dir)
    backend = make_backend(demo, settings)
    detail_spacing = (0.0 if demo else DETAIL_SPACING) if spacing is None else spacing

    def make_lists(_user: str, user_settings: Callable[[], Any], channel: Any, path: Path) -> ListManager:
        lm = ListManager(backend, channel, user_settings, workers=workers, spacing=detail_spacing, path=path)
        lm._demo_thumbs = demo
        return lm

    spaces = Workspaces(bus, settings, make_lists)
    history = History()
    jobs = JobManager(backend, bus, settings.get, history, user_settings=lambda u: spaces.get(u).settings.get())

    def is_admin(user: str) -> bool:
        return user == OWNER  # C3: the admin flag on the user's account

    def who(request: Request) -> Workspace:
        return spaces.get(identify(request))

    def restart_when_idle() -> None:
        """After a yt-dlp update: restart now if nothing is downloading, else after the batch."""
        restart = getattr(app.state, "restart", None)
        if not restart:
            return
        if jobs.busy():
            app.state.pending_restart = True
            return
        bus.publish("notice", {"level": "info", "text": "Restarting the engine to use the new yt-dlp…"})
        threading.Timer(1.0, restart).start()

    def on_batch_done(summary: dict) -> None:
        user = summary["user"]
        text = notify.batch_text(summary["count"], summary["failed"])
        if spaces.get(user).settings.get().notify and deploy.desktop:
            notify.show(text)
        bus.publish("batch_done", {"count": summary["count"], "failed": summary["failed"], "text": text}, user=user)
        if getattr(app.state, "pending_restart", False):
            app.state.pending_restart = False
            restart_when_idle()

    jobs.on_batch_done = on_batch_done

    def auto_update() -> None:
        if demo or not settings.get().auto_update:
            return
        result = updater.check_and_update()
        if result["updated"]:
            bus.publish("notice", {"level": "info", "text": result["message"]})
            restart_when_idle()

    async def idle_watch() -> None:
        last_busy = time.monotonic()
        while True:
            await asyncio.sleep(10)
            if bus.listeners or jobs.busy() or spaces.resolving():
                last_busy = time.monotonic()
                continue
            if time.monotonic() - last_busy >= IDLE_EXIT:
                log.info("No tab open and nothing running for %ss; exiting", IDLE_EXIT)
                app.state.request_exit()
                return

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI):
        bus.attach(asyncio.get_running_loop())
        spaces.start()
        jobs.start()
        threading.Thread(target=auto_update, name="auto-update", daemon=True).start()
        # Desktop only: a server keeps running with no tab open.
        watcher = asyncio.create_task(idle_watch()) if deploy.desktop and getattr(app.state, "request_exit", None) else None
        try:
            yield
        finally:
            if watcher:
                watcher.cancel()
            jobs.stop()
            spaces.stop()
            history.close()

    app = FastAPI(title=APP_NAME, docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.bus, app.state.settings, app.state.spaces, app.state.demo = bus, settings, spaces, demo
    app.state.jobs, app.state.history, app.state.deploy = jobs, history, deploy
    hosts = deploy.allowed_hosts(port)
    origins = deploy.allowed_origins(port)
    launch_codes: dict[str, float] = {}

    def has_key(request: Request) -> bool:
        return hmac.compare_digest(request.cookies.get(COOKIE_NAME, ""), secret)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if request.headers.get("host", "").lower() not in hosts:
            return PlainTextResponse("Forbidden", status_code=403)
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin")
            if origin is not None and origin not in origins:
                return PlainTextResponse("Forbidden", status_code=403)
        if request.url.path.startswith("/api/") and not has_key(request):
            return JSONResponse({"error": "locked"}, status_code=401)
        return await call_next(request)

    @app.exception_handler(PatchError)
    async def patch_error(_request: Request, exc: PatchError):
        return JSONResponse({"error": str(exc)}, status_code=400)

    @app.exception_handler(AdminOnly)
    async def admin_only(_request: Request, exc: AdminOnly):
        return JSONResponse({"error": str(exc)}, status_code=403)

    @app.exception_handler(ValidationError)
    async def validation_error(_request: Request, exc: ValidationError):
        return JSONResponse({"error": exc.errors()[0].get("msg", "Invalid value")}, status_code=400)

    # ---- page and unlock
    @app.get("/", include_in_schema=False)
    async def index(request: Request, code: str | None = None):
        if code:
            expires = launch_codes.pop(code, 0)
            resp = RedirectResponse("/", status_code=303)
            if expires >= time.monotonic():
                resp.set_cookie(COOKIE_NAME, secret, httponly=True, samesite="strict", path="/",
                                max_age=10 * 365 * 24 * 3600)
            return resp
        if not has_key(request):
            return HTMLResponse(LOCKED_PAGE.format(name=APP_NAME), status_code=401)
        return FileResponse(WEB_DIR / "index.html", headers={"Cache-Control": "no-store"})

    @app.post("/api/launch-code")
    async def launch_code():
        """Called by the launcher (which knows the key) to open a tab without putting the key in the URL."""
        now = time.monotonic()
        for c in [c for c, exp in launch_codes.items() if exp < now]:
            launch_codes.pop(c, None)
        code = secrets.token_urlsafe(18)
        launch_codes[code] = now + LAUNCH_CODE_TTL
        return {"code": code}

    # ---- engine
    @app.get("/api/ping")
    async def ping():
        return {"app": APP_NAME, "pid": os.getpid()}

    @app.get("/api/engine")
    async def engine_info():
        def gather() -> dict:
            ff = tools.find_ffmpeg_dir(settings.get().ffmpeg_dir)
            node = tools.find_node()
            return {"app": APP_NAME, "demo": demo, "yt_dlp": tools.ytdlp_version(), "ffmpeg": tools.ffmpeg_version(ff),
                    "ffmpeg_dir": str(ff) if ff else None, "node": tools.node_version(node), "data_dir": str(DATA_DIR),
                    "deploy": deploy.public()}

        return await asyncio.to_thread(gather)

    @app.post("/api/engine/restart")
    async def restart_engine():
        if not getattr(app.state, "restart", None):
            raise PatchError("Restarting only works when the app was started from its shortcut.")
        if jobs.busy():
            raise PatchError("Wait for the downloads to finish first.")
        threading.Timer(0.5, app.state.restart).start()
        return {"message": "Restarting the engine…"}

    @app.post("/api/engine/update")
    async def update_now(body: UpdateBody):
        if demo:
            return {"message": "Demo mode: updates are skipped.", "updated": False}
        result = await asyncio.to_thread(updater.check_and_update, body.pre, True)
        if result["updated"]:
            restart_when_idle()
            result["message"] += " The engine restarts to use it" + (" after the current downloads." if jobs.busy() else ".")
        elif not body.pre and result.get("latest") and not updater.is_newer(result["latest"], result["version"]):
            result["can_try_nightly"] = True
        return result

    # ---- Windows helpers for Settings (desktop only: on a server they would act on the server, not the user's PC)
    def desktop_only() -> None:
        if not deploy.desktop:
            raise NotOnServer()

    @app.exception_handler(NotOnServer)
    async def not_on_server(_request: Request, _exc: NotOnServer):
        return JSONResponse({"error": "That only works in the desktop app."}, status_code=404)

    @app.get("/api/fonts")
    async def fonts():
        if not deploy.desktop:
            return {"fonts": []}  # the bundled fonts still work; installed ones are on each person's own PC
        return {"fonts": await asyncio.to_thread(dialogs.list_windows_fonts)}

    @app.post("/api/pick-folder")
    async def pick_folder(body: PickBody):
        desktop_only()
        path = await asyncio.to_thread(dialogs.ask_path, "folder", "Choose where downloads go", body.initial)
        return {"path": path}

    @app.post("/api/pick-file")
    async def pick_file(body: PickBody):
        desktop_only()
        if body.what == "browser":
            path = await asyncio.to_thread(dialogs.ask_path, "file", "Choose the browser to open the app in",
                                           body.initial, types=[("Programs", "*.exe")])
        else:
            path = await asyncio.to_thread(dialogs.ask_path, "file", "Choose your YouTube cookies.txt", body.initial)
        return {"path": path}

    @app.get("/api/browsers")
    async def browser_list():
        desktop_only()
        def gather() -> dict:
            return {"browsers": browsers.installed(), "chrome": browsers.find_chrome()}
        return await asyncio.to_thread(gather)

    # ---- live updates
    @app.get("/api/events")
    async def events(request: Request):
        w = who(request)

        def first():
            return [("hello", {"list": w.lists.snapshot(), "settings": w.settings.get().model_dump(), "demo": demo,
                               "jobs": jobs.list_public(w.user), "history": history.list(w.user),
                               "deliveries": jobs.pending_deliveries(w.user)})]

        return StreamingResponse(bus.stream(first, request.is_disconnected, user=w.user), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    # ---- list
    @app.get("/api/list")
    async def get_list(request: Request):
        return who(request).lists.snapshot()

    @app.post("/api/resolve")
    async def resolve(body: ResolveBody, request: Request):
        return who(request).lists.resolve(body.text, body.mix, body.tabs)

    @app.post("/api/list/more")
    async def load_more(body: MoreBody, request: Request):
        return who(request).lists.load_more(body.sid)

    @app.post("/api/list/clear")
    async def clear_list(request: Request):
        return who(request).lists.clear()

    @app.post("/api/list/own-folder")
    async def own_folder(body: OwnFolderBody, request: Request):
        return who(request).lists.set_own_folder(body.on)

    @app.patch("/api/items")
    async def patch_items(body: PatchBody, request: Request):
        return {"items": who(request).lists.patch(body.changes)}

    @app.get("/api/items/{video_id}/storyboard")
    async def storyboard(video_id: str, request: Request):
        lists = who(request).lists
        board = lists.storyboard(video_id)
        if board is None and not demo:
            try:
                board = await asyncio.to_thread(backend().storyboard, video_id)
            except Exception:  # preview frames are a nice-to-have; the editor works without them
                board = None
            lists.remember_storyboard(video_id, board)
        return {"storyboard": board}

    @app.post("/api/items/{video_id}/recheck")
    async def recheck(video_id: str, request: Request):
        who(request).lists.recheck(video_id)
        return {"ok": True}

    # ---- downloads
    def to_browser(w: Workspace) -> bool:
        return deploy.delivery == "browser" or w.settings.get().save == "chrome"

    async def destination(w: Workspace, title: str) -> Path | None:
        s = w.settings.get()
        if to_browser(w):
            return OUTBOX
        if s.save == "ask":
            chosen = await asyncio.to_thread(dialogs.ask_path, "folder", title, s.folder)
            return Path(chosen) if chosen else None
        return Path(s.folder)

    def where_text(w: Workspace, dest: Path, own: bool) -> str:
        if deploy.delivery == "browser":
            return "Each file comes to this browser as it finishes. Keep this tab open."
        if to_browser(w):
            return "Each file goes to Chrome as it finishes. Keep this tab open."
        return f"Saving to {dest}" + (", each playlist or channel in its own folder." if own else ".")

    async def queue(w: Workspace, items: list[dict], kind: str, own_folder: bool) -> dict:
        dest = await destination(w, "Where should these downloads go?")
        if dest is None:
            return {"jobs": [], "message": "Cancelled: no folder was chosen."}
        created = jobs.add(items, kind=kind, dest_dir=dest, own_folder=own_folder, via_browser=to_browser(w),
                           user=w.user)
        n = len(created)
        lead = ("Added to downloads. " if n == 1 else f"{n} videos added to downloads. ") if kind == "media" else \
            ("Saving subtitle files. " if n > 1 else "Saving the subtitle file. ")
        return {"jobs": [jobs.public(j) for j in created], "message": lead + where_text(w, dest, own_folder)}

    @app.get("/api/jobs")
    async def list_jobs(request: Request):
        return {"jobs": jobs.list_public(who(request).user)}

    @app.post("/api/jobs")
    async def add_jobs(body: JobsBody, request: Request):
        w = who(request)
        items = [it for it in (w.lists.item(i) for i in body.ids) if it and it["status"] != "unavailable"]
        if not items:
            raise PatchError("Nothing to download.")
        return await queue(w, items, "media", w.lists.meta()["own_folder"])

    @app.post("/api/jobs/subtitles")
    async def add_subtitle_jobs(body: JobsBody, request: Request):
        w = who(request)
        items = [it for it in (w.lists.item(i) for i in body.ids) if it and it["status"] != "unavailable"]
        items = [it for it in items if it.get("tracks") and it["choice"]["subs"]["langs"]]
        if not items:
            raise PatchError("Tick at least one subtitle language first.")
        return await queue(w, items, "subtitles", w.lists.meta()["own_folder"])

    @app.post("/api/jobs/{job_id}/retry")
    async def retry_job(job_id: str, request: Request):
        if not jobs.retry(job_id, who(request).user):
            raise PatchError("Only a failed download can be tried again.")
        return {"ok": True}

    @app.post("/api/jobs/{job_id}/cancel")
    async def cancel_job(job_id: str, request: Request):
        return {"ok": jobs.cancel(job_id, who(request).user)}

    @app.delete("/api/jobs/{job_id}")
    async def dismiss_job(job_id: str, request: Request):
        jobs.dismiss(job_id, who(request).user)
        return {"ok": True}

    @app.post("/api/deliveries/{job_id}/claim")
    async def claim(job_id: str, request: Request):
        files = jobs.claim_delivery(job_id, who(request).user)
        if files is None:
            return JSONResponse({"error": "Already handed to Chrome."}, status_code=409)
        return {"files": files}

    @app.get("/api/files/{job_id}/{index}")
    async def deliver_file(job_id: str, index: int, request: Request):
        path = jobs.delivery_file(job_id, index, who(request).user)
        if not path or not path.is_file():
            return JSONResponse({"error": "That file is no longer available."}, status_code=404)
        return FileResponse(path, filename=path.name, content_disposition_type="attachment")

    @app.post("/api/open-folder")
    async def open_folder(body: PathBody):
        desktop_only()
        p = Path(body.path)
        if not p.exists():
            raise PatchError("That file isn’t there any more (moved or deleted).")
        await asyncio.to_thread(dialogs.show_in_folder, p)
        return {"ok": True}

    # ---- history
    @app.get("/api/history")
    async def get_history(request: Request):
        return {"items": history.list(who(request).user)}

    @app.delete("/api/history")
    async def clear_history(request: Request):
        w = who(request)
        history.clear(w.user)
        w.channel.publish("history", {"items": []})
        return {"ok": True}

    @app.delete("/api/history/{rec_id}")
    async def remove_history(rec_id: str, request: Request):
        w = who(request)
        history.remove(rec_id, w.user)
        w.channel.publish("history", {"items": history.list(w.user)})
        return {"ok": True}

    @app.post("/api/history/{rec_id}/again")
    async def again(rec_id: str, request: Request):
        w = who(request)
        snap = history.snapshot(rec_id, w.user)
        if not snap:
            raise PatchError("That download isn’t in the history any more.")
        return await queue(w, [snap], "media", False)

    # ---- settings
    @app.get("/api/settings")
    async def get_settings(request: Request):
        return who(request).settings.get().model_dump()

    @app.put("/api/settings")
    async def put_settings(patch: dict[str, Any], request: Request):
        w = who(request)
        if set(patch) & SERVER_FIELDS and not is_admin(w.user):
            raise AdminOnly("Only an admin can change " + ", ".join(sorted(set(patch) & SERVER_FIELDS)) + ".")
        if patch.get("cookies_file"):
            # yt-dlp writes cookies back to the file it's given, so work on a copy in data/.
            src = Path(str(patch["cookies_file"]))
            if not src.is_file():
                return JSONResponse({"error": "That cookies file wasn’t found."}, status_code=400)
            dst = DATA_DIR / "cookies.txt"
            if src.resolve() != dst.resolve():
                shutil.copyfile(src, dst)
            patch = {**patch, "cookies_file": str(dst)}
        try:
            value = w.settings.update(patch, admin=is_admin(w.user))
        except ValueError as exc:  # includes pydantic's ValidationError
            msg = exc.errors()[0].get("msg") if isinstance(exc, ValidationError) else str(exc)
            return JSONResponse({"error": msg}, status_code=400)
        if set(patch) & SERVER_FIELDS:  # everyone's view changed
            for other in spaces.all():
                if other is not w:
                    other.channel.publish("settings", other.settings.get().model_dump())
        data = value.model_dump()
        w.channel.publish("settings", data)
        return data

    if Path(WEB_DIR).is_dir():
        app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")
    return app
