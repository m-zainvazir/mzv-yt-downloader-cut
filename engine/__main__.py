"""Run the engine: `.venv\\Scripts\\pythonw.exe -m engine` (the launcher does this)."""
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

from .config import DEFAULT_PORT, ENGINE_FILE, HOST, LOG_DIR, SECRET_FILE, ensure_dirs
from .server import create_app


def setup_logging() -> None:
    log_file = LOG_DIR / "engine.log"
    handler = logging.handlers.RotatingFileHandler(log_file, maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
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


def bind_socket(wait: float = 0) -> socket.socket:
    """Use the usual port so the tab's address stays the same; fall back to any free port.

    wait: seconds to keep trying the usual port (after a restart the old engine is still closing).
    """
    deadline = time.monotonic() + wait
    while wait and time.monotonic() < deadline:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if os.name == "nt":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            sock.bind((HOST, DEFAULT_PORT))
            return sock
        except OSError:
            sock.close()
            time.sleep(0.3)
    for port in (DEFAULT_PORT, 0):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if os.name == "nt":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            sock.bind((HOST, port))
            return sock
        except OSError:
            sock.close()
    raise RuntimeError("No free port on 127.0.0.1")


def main() -> None:
    ensure_dirs()
    setup_logging()
    log = logging.getLogger("engine")
    secret = load_or_create_secret()
    sock = bind_socket(wait=15 if "--after" in sys.argv else 0)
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
    log.info("Engine starting on http://%s:%s (pid %s)", HOST, port, os.getpid())
    app = create_app(secret, port)
    # timeout_graceful_shutdown: never let a stuck connection keep a stopping engine alive.
    server = uvicorn.Server(uvicorn.Config(app, log_config=None, access_log=False, lifespan="on",
                                           timeout_graceful_shutdown=5))

    def request_exit() -> None:
        app.state.bus.close()  # end the tabs' live streams, or shutdown waits on them forever
        server.should_exit = True

    def restart() -> None:
        """Start a fresh engine (it waits for this one to free the port), then stop this one."""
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
