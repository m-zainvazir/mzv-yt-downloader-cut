"""Run the engine: `.venv\\Scripts\\pythonw.exe -m engine` (the launcher does this).

On a server (MZV_PROFILE=server, PLAN §18) the same command runs inside Docker; see engine/deploy.py.
"""
from __future__ import annotations

import atexit
import json
import logging
import logging.handlers
import os
import secrets
import socket
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import uvicorn

from . import deploy as deployment, pylib
from .config import ENGINE_FILE, LOG_DIR, SECRET_FILE, ensure_dirs


def setup_logging(to_console: bool = False) -> None:
    log_file = LOG_DIR / "engine.log"
    handler = logging.handlers.RotatingFileHandler(log_file, maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    if to_console:  # server: `docker logs` shows the same lines
        console = logging.StreamHandler(sys.stdout)
        console.setFormatter(handler.formatter)
        root.addHandler(console)
    if sys.stdout is None or sys.stderr is None:  # pythonw has no console
        stream = open(log_file, "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stdout or stream
        sys.stderr = sys.stderr or stream


def load_or_create_secret() -> str:
    try:
        value = SECRET_FILE.read_text(encoding="utf-8").strip()
        if len(value) >= 32:
            return value
    except OSError:
        pass
    value = secrets.token_urlsafe(32)
    SECRET_FILE.write_text(value, encoding="utf-8")
    return value


def _new_socket(host: str) -> socket.socket:
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    sock = socket.socket(family, socket.SOCK_STREAM)
    if os.name == "nt":
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    else:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    return sock


def bind_socket(host: str, port: int, wait: float = 0, fallback: bool = True) -> socket.socket:
    """Use the usual port so the tab's address stays the same; on the desktop fall back to any free port.

    wait: seconds to keep trying the usual port (after a restart the old engine is still closing).
    fallback: False on a server, where the proxy in front expects exactly this port.
    """
    deadline = time.monotonic() + wait
    while wait and time.monotonic() < deadline:
        sock = _new_socket(host)
        try:
            sock.bind((host, port))
            return sock
        except OSError:
            sock.close()
            time.sleep(0.3)
    for p in (port, 0) if fallback else (port,):
        sock = _new_socket(host)
        try:
            sock.bind((host, p))
            return sock
        except OSError:
            sock.close()
    raise RuntimeError(f"No free port on {host}" if fallback else f"Port {port} on {host} is in use")


def main() -> None:
    try:
        deploy = deployment.get()
    except deployment.DeployError as exc:
        print(f"Can't start: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    ensure_dirs()
    setup_logging(to_console=not deploy.desktop)
    log = logging.getLogger("engine")
    if not deploy.desktop:
        pylib.activate()  # a newer yt-dlp saved by "Update now" (data/pylib) wins; before anything imports yt_dlp
    from .server import create_app

    secret = load_or_create_secret()
    sock = bind_socket(deploy.host, deploy.port, wait=15 if "--after" in sys.argv else 0, fallback=deploy.desktop)
    port = sock.getsockname()[1]
    ENGINE_FILE.write_text(json.dumps({"port": port, "pid": os.getpid(), "started": datetime.now().isoformat(timespec="seconds")}), encoding="utf-8")

    def cleanup() -> None:
        try:
            info = json.loads(ENGINE_FILE.read_text(encoding="utf-8"))
            if info.get("pid") == os.getpid():
                ENGINE_FILE.unlink()
        except (OSError, ValueError):
            pass

    atexit.register(cleanup)
    log.info("Engine starting on http://%s:%s (pid %s, profile %s, log-in %s, files via %s)", deploy.host, port,
             os.getpid(), deploy.profile, deploy.auth, deploy.delivery)
    app = create_app(secret, port, deploy=deploy)
    # timeout_graceful_shutdown: never let a stuck connection keep a stopping engine alive.
    # ws="none" on a server: the app has no websockets, and a newer `websockets` saved with a yt-dlp update
    # (data/pylib) must not change how uvicorn starts.
    server = uvicorn.Server(uvicorn.Config(app, log_config=None, access_log=False, lifespan="on",
                                           **({} if deploy.desktop else {"ws": "none"}),
                                           timeout_graceful_shutdown=5))

    def request_exit() -> None:
        app.state.bus.close()  # end the tabs' live streams, or shutdown waits on them forever
        server.should_exit = True

    def restart() -> None:
        """Start a fresh engine (it waits for this one to free the port), then stop this one.

        On a server, just stop: Docker's restart policy starts a fresh one.
        """
        if not deploy.desktop:
            log.info("Restarting the engine (exiting; Docker starts it again)")
            request_exit()
            return
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        exe = str(pythonw if pythonw.exists() else sys.executable)
        flags = (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW) if os.name == "nt" else 0
        subprocess.Popen([exe, "-m", "engine", "--after", str(os.getpid())], cwd=str(Path(__file__).resolve().parent.parent),
                         creationflags=flags, close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
        log.info("Restarting the engine")
        request_exit()

    app.state.request_exit = request_exit
    app.state.restart = restart
    server.run(sockets=[sock])
    log.info("Engine stopped")


if __name__ == "__main__":
    main()
