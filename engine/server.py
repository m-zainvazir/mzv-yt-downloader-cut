"""The FastAPI app: security guard, unlock flow, static files and the API (PLAN §6).

Security (PLAN §13):
- Listens on 127.0.0.1 only.
- Host header must be 127.0.0.1:<port> or localhost:<port> (blocks DNS-rebinding pages).
- Requests that change things must come from our own page (Origin check).
- /api/* needs the key cookie. The cookie is set when the launcher opens the tab
  with a one-time code, so no other website or program can drive the engine.
"""
from __future__ import annotations

import asyncio
import contextlib
import hmac
import os
import secrets
import time
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from . import dialogs, tools
from .config import APP_NAME, COOKIE_NAME, DATA_DIR, WEB_DIR
from .events import EventBus
from .listing import DETAIL_SPACING, DETAIL_WORKERS, ListManager, PatchError
from .settings import SettingsStore

LAUNCH_CODE_TTL = 60  # seconds a one-time launch code stays valid

LOCKED_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{name}</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>body{{font-family:system-ui,'Segoe UI',sans-serif;background:#f4f5f7;color:#15171c;display:grid;place-items:center;min-height:100vh;margin:0}}
div{{max-width:420px;padding:24px;text-align:center}}@media (prefers-color-scheme:dark){{body{{background:#0b0c10;color:#ecedf1}}}}</style></head>
<body><div><h1 style="font-size:20px">{name}</h1><p>Open the app from its desktop shortcut.</p></div></body></html>"""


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


def make_backend(demo: bool, settings: SettingsStore):
    if demo:
        from .demo import DemoBackend

        backend = DemoBackend(settings.get)
    else:
        from .youtube import YouTubeBackend

        backend = YouTubeBackend(settings.get)
    return lambda: backend


def create_app(secret: str, port: int, *, demo: bool | None = None, workers: int = DETAIL_WORKERS,
               spacing: float | None = None) -> FastAPI:
    if demo is None:
        demo = os.environ.get("MZV_DEMO") == "1"
    bus = EventBus()
    settings = SettingsStore()
    lists = ListManager(make_backend(demo, settings), bus, settings.get, workers=workers,
                        spacing=(0.0 if demo else DETAIL_SPACING) if spacing is None else spacing)
    lists._demo_thumbs = demo

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI):
        bus.attach(asyncio.get_running_loop())
        lists.start()
        try:
            yield
        finally:
            lists.stop()

    app = FastAPI(title=APP_NAME, docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.bus, app.state.settings, app.state.lists, app.state.demo = bus, settings, lists, demo
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    origins = {f"http://{h}" for h in hosts}
    launch_codes: dict[str, float] = {}

    def has_key(request: Request) -> bool:
        return hmac.compare_digest(request.cookies.get(COOKIE_NAME, ""), secret)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if request.headers.get("host", "") not in hosts:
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
                    "ffmpeg_dir": str(ff) if ff else None, "node": tools.node_version(node), "data_dir": str(DATA_DIR)}

        return await asyncio.to_thread(gather)

    # ---- Windows helpers for Settings
    @app.get("/api/fonts")
    async def fonts():
        return {"fonts": await asyncio.to_thread(dialogs.list_windows_fonts)}

    @app.post("/api/pick-folder")
    async def pick_folder(body: PickBody):
        path = await asyncio.to_thread(dialogs.ask_path, "folder", "Choose where downloads go", body.initial)
        return {"path": path}

    @app.post("/api/pick-file")
    async def pick_file(body: PickBody):
        path = await asyncio.to_thread(dialogs.ask_path, "file", "Choose your YouTube cookies.txt", body.initial)
        return {"path": path}

    # ---- live updates
    @app.get("/api/events")
    async def events(request: Request):
        def first():
            return [("hello", {"list": lists.snapshot(), "settings": settings.get().model_dump(), "demo": demo})]

        return StreamingResponse(bus.stream(first, request.is_disconnected), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    # ---- list
    @app.get("/api/list")
    async def get_list():
        return lists.snapshot()

    @app.post("/api/resolve")
    async def resolve(body: ResolveBody):
        return lists.resolve(body.text, body.mix, body.tabs)

    @app.post("/api/list/more")
    async def load_more(body: MoreBody):
        return lists.load_more(body.sid)

    @app.post("/api/list/clear")
    async def clear_list():
        return lists.clear()

    @app.post("/api/list/own-folder")
    async def own_folder(body: OwnFolderBody):
        return lists.set_own_folder(body.on)

    @app.patch("/api/items")
    async def patch_items(body: PatchBody):
        return {"items": lists.patch(body.changes)}

    @app.post("/api/items/{video_id}/recheck")
    async def recheck(video_id: str):
        lists.recheck(video_id)
        return {"ok": True}

    # ---- settings
    @app.get("/api/settings")
    async def get_settings():
        return settings.get().model_dump()

    @app.put("/api/settings")
    async def put_settings(patch: dict[str, Any]):
        try:
            value = settings.update(patch)
        except ValueError as exc:  # includes pydantic's ValidationError
            msg = exc.errors()[0].get("msg") if isinstance(exc, ValidationError) else str(exc)
            return JSONResponse({"error": msg}, status_code=400)
        data = value.model_dump()
        bus.publish("settings", data)
        return data

    if Path(WEB_DIR).is_dir():
        app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")
    return app
