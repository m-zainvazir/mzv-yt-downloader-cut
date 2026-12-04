"""The FastAPI app: security guard, unlock flow, static files and the API (PLAN §6).

Security (PLAN §13):
- Desktop: listens on 127.0.0.1 only. Server profile (PLAN §18): see engine/deploy.py.
- Host header must be 127.0.0.1:<port>, localhost:<port> or the public address (blocks DNS-rebinding pages).
- Requests that change things must come from our own page (Origin check).
- /api/* needs the key cookie. The cookie is set when the launcher opens the tab
  with a one-time code, so no other website or program can drive the engine.
- On a server (MZV_AUTH=accounts or header, PLAN §18 C3) a log-in session or the trusted proxy's
  identity header takes the key's place, and only admins manage users and server-wide settings.
"""
from __future__ import annotations

import asyncio
import contextlib
import hmac
import json
import logging
import os
import re
import secrets
import shutil
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable, Literal

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from . import auth, browsers, deploy as deployment, dialogs, notify, pylib, tools, updater
from .config import APP_NAME, COOKIE_NAME, DATA_DIR, WEB_DIR
from .deploy import Deploy
from .events import EventBus
from .health import YouTubeHealth
from .history import History
from .jobs import OUTBOX, JobManager
from .listing import DETAIL_SPACING, DETAIL_WORKERS, ListManager, PatchError
from .settings import AdminOnly, SERVER_FIELDS, SettingsStore
from .users import LoginLimiter, UserError, Users
from .workspaces import OWNER, USERS_DIR, Workspace, Workspaces

LAUNCH_CODE_TTL = 60  # seconds a one-time launch code stays valid
IDLE_EXIT = 120       # seconds with no tab and nothing running before the engine exits
HOUSEKEEP_EVERY = 300  # server: seconds between clean-ups of files waiting for a browser
SERVER_DEFAULTS = {"parallel": 1}  # PLAN §18: one download at a time on a server until the admin raises it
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


class LoginBody(BaseModel):
    name: str = Field(max_length=200)
    password: str = Field(max_length=500)


class PasswordBody(BaseModel):
    old: str = Field(max_length=500)
    new: str = Field(max_length=500)


class NewUserBody(BaseModel):
    name: str = Field(max_length=200)
    password: str | None = Field(None, max_length=500)
    admin: bool = False


class CookiesBody(BaseModel):
    text: str = Field(max_length=2_000_000)


class UserPatchBody(BaseModel):
    password: str | None = Field(None, max_length=500)
    admin: bool | None = None
    disabled: bool | None = None


SECURITY_HEADERS = {"X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin", "X-Frame-Options": "DENY"}
OPEN_PATHS = {"/login", "/logout", "/api/login"}  # reachable without being logged in


def make_backend(demo: bool, settings: SettingsStore, deploy: Deploy | None = None):
    if demo:
        from .demo import DemoBackend

        backend = DemoBackend(settings.get)
    else:
        from .youtube import YouTubeBackend

        backend = YouTubeBackend(settings.get, proxy=deploy and deploy.yt_proxy, pot_url=deploy and deploy.pot_url)
    return lambda: backend


def create_app(secret: str, port: int, *, demo: bool | None = None, workers: int = DETAIL_WORKERS,
               spacing: float | None = None, deploy: Deploy | None = None,
               identify: Callable[[Request], str] | None = None) -> FastAPI:
    """identify(request) -> user id: who is asking. Normally the log-in decides (request.state.user);
    tests may pass their own."""
    if demo is None:
        demo = os.environ.get("MZV_DEMO") == "1"
    deploy = deploy or deployment.get()
    identify = identify or (lambda request: request.state.user)
    users = Users() if deploy.auth != "local" else None
    limiter = LoginLimiter()
    bus = EventBus()
    update_target = None if deploy.desktop else pylib.PYLIB  # a server keeps yt-dlp updates in data/ (C6)
    health = YouTubeHealth(bus, server=not deploy.desktop)  # is YouTube refusing this engine right now? (the "blocked" banner)
    # Server-wide settings, and the owner's personal ones (PLAN §18, C2). A server starts gentler on YouTube.
    settings = SettingsStore(defaults=None if deploy.desktop else SERVER_DEFAULTS)
    tools.ensure_ffmpeg_on_path(settings.get().ffmpeg_dir)
    backend = make_backend(demo, settings, deploy)
    detail_spacing = (0.0 if demo else DETAIL_SPACING) if spacing is None else spacing

    def make_lists(_user: str, user_settings: Callable[[], Any], channel: Any, path: Path) -> ListManager:
        lm = ListManager(backend, channel, user_settings, workers=workers, spacing=detail_spacing, path=path)
        lm._demo_thumbs = demo
        lm.youtube = health
        return lm

    spaces = Workspaces(bus, settings, make_lists)
    history = History()
    jobs = JobManager(backend, bus, settings.get, history, user_settings=lambda u: spaces.get(u).settings.get())
    jobs.youtube = health
    jobs.keep_hours = deploy.keep_hours
    jobs.hide_paths = not deploy.desktop
    if not deploy.desktop:  # waiting files: deleted after keep_hours, and no more than disk_limit_gb (C5)
        jobs.disk_limit = int(deploy.disk_limit_gb * 1e9)
        jobs.housekeep_every = HOUSEKEEP_EVERY

    def is_admin(user: str) -> bool:
        return users.is_admin(user) if users else user == OWNER

    def require_admin(request: Request) -> str:
        user = identify(request)
        if not is_admin(user):
            raise AdminOnly("Only an admin can do that.")
        return user

    def purge_removed() -> None:
        """Delete what belongs to accounts that no longer exist (removed with the command line)."""
        if not users:
            return
        known = {u["id"] for u in users.list()} | {OWNER}
        if USERS_DIR.is_dir():
            for d in USERS_DIR.iterdir():
                if d.is_dir() and d.name not in known:
                    shutil.rmtree(d, ignore_errors=True)
        for gone in history.users() - known:
            history.clear(gone)

    def forget(user: str) -> None:
        jobs.forget_user(user)
        spaces.drop(user)
        history.clear(user)
        if user != OWNER:
            shutil.rmtree(USERS_DIR / user, ignore_errors=True)

    def who(request: Request) -> Workspace:
        return spaces.get(identify(request))

    def me_info(user: str) -> dict:
        account = users.get(user) if users else None
        return {"id": user, "name": account["name"] if account else user, "admin": is_admin(user), "auth": deploy.auth}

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
        result = updater.check_and_update(target=update_target)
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
        purge_removed()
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
            if users:
                users.close()

    app = FastAPI(title=APP_NAME, docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.bus, app.state.settings, app.state.spaces, app.state.demo = bus, settings, spaces, demo
    app.state.jobs, app.state.history, app.state.deploy, app.state.users = jobs, history, deploy, users
    app.state.health = health
    hosts = deploy.allowed_hosts(port)
    origins = deploy.allowed_origins(port)
    launch_codes: dict[str, float] = {}

    def has_key(request: Request) -> bool:
        return hmac.compare_digest(request.cookies.get(COOKIE_NAME, ""), secret)

    def who_is_it(request: Request) -> str | None:
        """The user this request belongs to, or None if nobody is logged in."""
        if deploy.auth == "local":
            return OWNER if has_key(request) else None
        if deploy.auth == "accounts":
            return users.session_user(request.cookies.get(auth.SESSION_COOKIE))
        login = auth.header_login(request, deploy)
        account = users.by_name(login) if login else None
        return account["id"] if account and not account["disabled"] else None

    LOCKED = {"local": "locked", "accounts": "login", "header": "not_allowed"}[deploy.auth]

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if request.headers.get("host", "").lower() not in hosts:
            return PlainTextResponse("Forbidden", status_code=403)
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin")
            if origin is not None and origin.lower() not in origins:
                return PlainTextResponse("Forbidden", status_code=403)
        request.state.user = await asyncio.to_thread(who_is_it, request) if users else who_is_it(request)
        path = request.url.path
        if path.startswith("/api/") and path not in OPEN_PATHS and request.state.user is None:
            response = JSONResponse({"error": LOCKED}, status_code=401)
        else:
            response = await call_next(request)
        for k, v in SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)
        return response

    @app.exception_handler(PatchError)
    async def patch_error(_request: Request, exc: PatchError):
        return JSONResponse({"error": str(exc)}, status_code=400)

    @app.exception_handler(NotOnServer)
    async def not_on_server(_request: Request, exc: NotOnServer):
        return JSONResponse({"error": str(exc) or "That isn't available here."}, status_code=404)

    @app.exception_handler(AdminOnly)
    async def admin_only(_request: Request, exc: AdminOnly):
        return JSONResponse({"error": str(exc)}, status_code=403)

    @app.exception_handler(ValidationError)
    async def validation_error(_request: Request, exc: ValidationError):
        return JSONResponse({"error": exc.errors()[0].get("msg", "Invalid value")}, status_code=400)

    # ---- page and unlock
    @app.get("/", include_in_schema=False)
    async def index(request: Request, code: str | None = None):
        if deploy.auth == "accounts" and request.state.user is None:
            return RedirectResponse("/login", status_code=303)
        if deploy.auth == "header" and request.state.user is None:
            return HTMLResponse(auth.not_on_list_page(auth.header_login(request, deploy)), status_code=403)
        if deploy.auth != "local":
            return FileResponse(WEB_DIR / "index.html", headers={"Cache-Control": "no-store"})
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

    # ---- log-in (MZV_AUTH=accounts)
    def set_session(response, user_id: str) -> None:
        response.set_cookie(auth.SESSION_COOKIE, users.new_session(user_id), httponly=True, secure=deploy.secure_cookies,
                            samesite="lax", path="/", max_age=auth.SESSION_MAX_AGE)

    def accounts_only() -> None:
        if deploy.auth != "accounts":
            raise NotOnServer()

    @app.get("/login", include_in_schema=False)
    async def login_page(request: Request):
        accounts_only()
        if request.state.user:
            return RedirectResponse("/", status_code=303)
        return HTMLResponse(auth.login_page(), headers={"Cache-Control": "no-store"})

    @app.post("/api/login")
    async def login(body: LoginBody, request: Request):
        accounts_only()
        keys = ("ip:" + auth.client_ip(request, deploy), "name:" + body.name.strip().lower())
        wait = limiter.wait_seconds(*keys)
        if wait:
            minutes = max(1, round(wait / 60))
            return JSONResponse({"error": f"Too many tries. Try again in {minutes} minute{'s' if minutes != 1 else ''}."},
                                status_code=429)
        account = await asyncio.to_thread(users.verify, body.name, body.password)
        if not account:
            limiter.failed(*keys)
            log.info("Failed log-in for %r from %s", body.name[:40], keys[0][3:])
            return JSONResponse({"error": "Wrong username or password."}, status_code=401)
        limiter.succeeded(*keys)
        response = JSONResponse({"ok": True})
        set_session(response, account["id"])
        return response

    def end_session(request: Request, response):
        if users:
            users.end_session(request.cookies.get(auth.SESSION_COOKIE))
        response.delete_cookie(auth.SESSION_COOKIE, path="/", secure=deploy.secure_cookies, httponly=True, samesite="lax")
        return response

    @app.post("/api/logout")
    async def logout(request: Request):
        accounts_only()
        return end_session(request, JSONResponse({"ok": True}))

    @app.get("/logout", include_in_schema=False)
    async def logout_link(request: Request):
        accounts_only()
        return end_session(request, RedirectResponse("/login", status_code=303))

    @app.get("/api/me")
    async def me(request: Request):
        return me_info(identify(request))

    @app.post("/api/me/password")
    async def change_my_password(body: PasswordBody, request: Request):
        accounts_only()
        user = identify(request)
        account = users.get(user)
        keys = ("ip:" + auth.client_ip(request, deploy), "name:" + account["name"])
        if limiter.wait_seconds(*keys):
            return JSONResponse({"error": "Too many tries. Try again later."}, status_code=429)
        if not await asyncio.to_thread(users.verify, account["name"], body.old):
            limiter.failed(*keys)
            raise PatchError("Your current password isn't right.")
        try:
            await asyncio.to_thread(users.update, user, password=body.new)  # logs out every other device too
        except UserError as exc:
            raise PatchError(str(exc)) from None
        response = JSONResponse({"ok": True, "message": "Password changed. Other devices are logged out."})
        set_session(response, user)
        return response

    # ---- users (admin)
    def users_only() -> None:
        if not users:
            raise NotOnServer()

    @app.get("/api/users")
    async def list_users(request: Request):
        users_only()
        require_admin(request)
        return {"users": users.list()}

    @app.post("/api/users")
    async def add_user(body: NewUserBody, request: Request):
        users_only()
        require_admin(request)
        password = body.password
        if deploy.auth == "header" and not password:
            password = secrets.token_urlsafe(24)  # they log in through the proxy, never with this
        try:
            account = await asyncio.to_thread(users.add, body.name, password or "", body.admin)
        except UserError as exc:
            raise PatchError(str(exc)) from None
        return {"user": account}

    @app.patch("/api/users/{user_id}")
    async def change_user(user_id: str, body: UserPatchBody, request: Request):
        users_only()
        require_admin(request)
        try:
            account = await asyncio.to_thread(users.update, user_id, password=body.password, admin=body.admin,
                                              disabled=body.disabled)
        except UserError as exc:
            raise PatchError(str(exc)) from None
        return {"user": account}

    @app.delete("/api/users/{user_id}")
    async def remove_user(user_id: str, request: Request):
        users_only()
        require_admin(request)
        if not users.get(user_id):
            raise PatchError("That user doesn't exist.")
        try:
            users.remove(user_id)
        except UserError as exc:
            raise PatchError(str(exc)) from None
        await asyncio.to_thread(forget, user_id)
        return {"ok": True}

    @app.post("/api/launch-code")
    async def launch_code():
        """Called by the launcher (which knows the key) to open a tab without putting the key in the URL."""
        if deploy.auth != "local":
            raise NotOnServer()
        now = time.monotonic()
        for c in [c for c, exp in launch_codes.items() if exp < now]:
            launch_codes.pop(c, None)
        code = secrets.token_urlsafe(18)
        launch_codes[code] = now + LAUNCH_CODE_TTL
        return {"code": code}

    # ---- engine
    @app.get("/healthz")
    async def healthz():
        """Docker's health check (no log-in needed, says nothing about the server)."""
        return PlainTextResponse("ok")

    @app.get("/api/ping")
    async def ping():
        return {"app": APP_NAME, "pid": os.getpid()}

    @app.get("/api/engine")
    async def engine_info(request: Request):
        admin = is_admin(identify(request))

        def gather() -> dict:
            ff = tools.find_ffmpeg_dir(settings.get().ffmpeg_dir)
            node = tools.find_node()
            return {"app": APP_NAME, "demo": demo, "yt_dlp": tools.ytdlp_version(), "ffmpeg": tools.ffmpeg_version(ff),
                    "ffmpeg_dir": str(ff) if ff else None, "node": tools.node_version(node), "data_dir": str(DATA_DIR),
                    "js": tools.js_runtime_label(), "deploy": deploy.public()}

        info = await asyncio.to_thread(gather)
        if not admin:  # folders on the server are the admin's business
            info.pop("ffmpeg_dir", None)
            info.pop("data_dir", None)
        elif not deploy.desktop:
            info["server"] = await asyncio.to_thread(server_info)
        return info

    def server_info() -> dict:
        """Settings → Server (admin): waiting files, cookies, how the engine reaches YouTube."""
        waiting = jobs.outbox_bytes()
        cookies = settings.get().cookies_file
        uploaded = None
        if cookies and Path(cookies).is_file():
            uploaded = Path(cookies).stat().st_mtime
        return {"waiting_bytes": waiting, "disk_limit_gb": deploy.disk_limit_gb, "keep_hours": deploy.keep_hours,
                "connection": "proxy" if deploy.yt_proxy else "direct", "cookies_uploaded": uploaded,
                "youtube": health.public(), "pot": pot_status(), "yt_dlp_saved": pylib.staged_version()}

    def pot_status() -> dict | None:
        """The PO-token helper (MZV_POT_URL): is its plugin installed, and does the helper answer?"""
        if not deploy.pot_url:
            return None
        from importlib.metadata import PackageNotFoundError, version

        try:
            plugin = version(updater.POT_PLUGIN)
        except PackageNotFoundError:
            plugin = None
        answer = None
        try:  # straight to the helper, never through a proxy
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(deploy.pot_url + "/ping", timeout=2) as resp:
                answer = json.loads(resp.read(4096) or b"{}")
        except (OSError, ValueError):
            pass
        return {"plugin": plugin, "reachable": answer is not None,
                "version": answer.get("version") if isinstance(answer, dict) else None}

    # ---- YouTube cookies sent from the browser (a server can't open a file picker on the admin's PC)
    COOKIE_LINE = re.compile(r"^#?(?:HttpOnly_)?\.?[\w.-]*(?:youtube|google)\.com\t", re.I | re.M)

    @app.post("/api/cookies")
    async def upload_cookies(body: CookiesBody, request: Request):
        require_admin(request)
        text = body.text.replace("\r\n", "\n")
        if not COOKIE_LINE.search(text):
            raise PatchError("That doesn't look like a cookies.txt with YouTube cookies in it. Export it with a "
                             "“Get cookies.txt” browser extension while on youtube.com.")
        dst = DATA_DIR / "cookies.txt"
        tmp = dst.with_suffix(".tmp")
        tmp.write_text(text, encoding="utf-8")
        with contextlib.suppress(OSError):
            os.chmod(tmp, 0o600)
        os.replace(tmp, dst)
        return await put_settings({"cookies_file": str(dst)}, request)

    @app.delete("/api/cookies")
    async def remove_cookies(request: Request):
        require_admin(request)
        (DATA_DIR / "cookies.txt").unlink(missing_ok=True)
        return await put_settings({"cookies_file": None}, request)

    @app.post("/api/engine/restart")
    async def restart_engine(request: Request):
        require_admin(request)
        if not getattr(app.state, "restart", None):
            raise PatchError("Restarting only works when the app was started from its shortcut.")
        if jobs.busy():
            raise PatchError("Wait for the downloads to finish first.")
        threading.Timer(0.5, app.state.restart).start()
        return {"message": "Restarting the engine…"}

    @app.post("/api/engine/update")
    async def update_now(body: UpdateBody, request: Request):
        require_admin(request)
        if demo:
            return {"message": "Demo mode: updates are skipped.", "updated": False}
        result = await asyncio.to_thread(updater.check_and_update, body.pre, True, update_target)
        if result["updated"]:
            restart_when_idle()
            result["message"] += " The engine restarts to use it" + (" after the current downloads." if jobs.busy() else ".")
        elif not body.pre and result.get("latest") and not updater.is_newer(result["latest"], result["version"]):
            result["can_try_nightly"] = True
        return result

    # ---- Windows helpers for Settings (desktop only: on a server they would act on the server, not the user's PC)
    def desktop_only() -> None:
        if not deploy.desktop:
            raise NotOnServer("That only works in the desktop app.")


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
                               "deliveries": jobs.pending_deliveries(w.user), "deploy": deploy.public(),
                               "me": me_info(w.user), "youtube": health.public()})]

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
