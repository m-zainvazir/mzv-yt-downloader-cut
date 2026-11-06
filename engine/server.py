"""The FastAPI app: security guard, unlock flow, static files and the API.

Security (PLAN §13):
- Listens on 127.0.0.1 only.
- Host header must be 127.0.0.1:<port> or localhost:<port> (blocks DNS-rebinding pages).
- Requests that change things must come from our own page (Origin check).
- /api/* needs the key cookie. The cookie is set when the launcher opens the tab
  with a one-time code, so no other website or program can drive the engine.
"""
from __future__ import annotations

import hmac
import os
import secrets
import time
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import tools
from .config import APP_NAME, COOKIE_NAME, WEB_DIR

LAUNCH_CODE_TTL = 60  # seconds a one-time launch code stays valid

LOCKED_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{name}</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>body{{font-family:system-ui,'Segoe UI',sans-serif;background:#f4f5f7;color:#15171c;display:grid;place-items:center;min-height:100vh;margin:0}}
div{{max-width:420px;padding:24px;text-align:center}}@media (prefers-color-scheme:dark){{body{{background:#0b0c10;color:#ecedf1}}}}</style></head>
<body><div><h1 style="font-size:20px">{name}</h1><p>Open the app from its desktop shortcut.</p></div></body></html>"""


def create_app(secret: str, port: int) -> FastAPI:
    app = FastAPI(title=APP_NAME, docs_url=None, redoc_url=None, openapi_url=None)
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

    @app.get("/", include_in_schema=False)
    async def index(request: Request, code: str | None = None):
        if code:
            expires = launch_codes.pop(code, 0)
            if expires >= time.monotonic():
                resp = RedirectResponse("/", status_code=303)
                resp.set_cookie(COOKIE_NAME, secret, httponly=True, samesite="strict", path="/",
                                max_age=10 * 365 * 24 * 3600)
                return resp
            return RedirectResponse("/", status_code=303)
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

    @app.get("/api/ping")
    async def ping():
        return {"app": APP_NAME, "pid": os.getpid()}

    @app.get("/api/engine")
    async def engine_info():
        ff = tools.find_ffmpeg_dir()
        node = tools.find_node()
        return {
            "app": APP_NAME,
            "yt_dlp": tools.ytdlp_version(),
            "ffmpeg": tools.ffmpeg_version(ff),
            "ffmpeg_dir": str(ff) if ff else None,
            "node": tools.node_version(node),
        }

    static = WEB_DIR
    if Path(static).is_dir():
        app.mount("/static", StaticFiles(directory=static), name="static")
    return app
