"""Desktop-shortcut entry point.

Starts the engine (hidden, no console) if it isn't running, then opens a tab in the browser
chosen in Settings ("Open the app in"; Chrome by default). If the engine is already running,
it just opens another tab to it.
"""
from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from engine import browsers  # noqa: E402
from engine.config import APP_NAME, COOKIE_NAME, ENGINE_FILE, HOST, LOG_DIR, SECRET_FILE, ensure_dirs  # noqa: E402
from engine.settings import SETTINGS_FILE  # noqa: E402

START_TIMEOUT = 30  # seconds


def read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def read_secret() -> str | None:
    try:
        return SECRET_FILE.read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def call(port: int, secret: str, path: str, method: str = "GET") -> dict | None:
    req = urllib.request.Request(f"http://{HOST}:{port}{path}", method=method,
                                 headers={"Cookie": f"{COOKIE_NAME}={secret}"}, data=b"" if method == "POST" else None)
    try:
        with urllib.request.urlopen(req, timeout=3) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (OSError, ValueError, urllib.error.URLError):
        return None


def running_engine() -> tuple[int, str] | None:
    info, secret = read_json(ENGINE_FILE), read_secret()
    if not info or not secret:
        return None
    pong = call(info["port"], secret, "/api/ping")
    if pong and pong.get("app") == APP_NAME:
        return info["port"], secret
    return None


def start_engine() -> None:
    pythonw = ROOT / ".venv" / "Scripts" / "pythonw.exe"
    exe = str(pythonw) if pythonw.is_file() else sys.executable
    flags = 0
    if os.name == "nt":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
    subprocess.Popen([exe, "-m", "engine"], cwd=str(ROOT), creationflags=flags, close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def chosen_browser() -> str:
    """Settings > "Open the app in", read straight from the file (the engine may not be running yet)."""
    value = (read_json(SETTINGS_FILE) or {}).get("browser")
    return value if isinstance(value, str) else browsers.AUTO


def show_error(message: str) -> None:
    if os.name == "nt":
        ctypes.windll.user32.MessageBoxW(None, message, APP_NAME, 0x10)
    else:
        print(message, file=sys.stderr)


def main() -> None:
    ensure_dirs()
    found = running_engine()
    if not found:
        start_engine()
        deadline = time.monotonic() + START_TIMEOUT
        while not found and time.monotonic() < deadline:
            time.sleep(0.3)
            found = running_engine()
    if not found:
        show_error(f"The engine didn't start.\n\nDetails are in:\n{LOG_DIR / 'engine.log'}")
        return
    port, secret = found
    code = call(port, secret, "/api/launch-code", method="POST")
    url = f"http://{HOST}:{port}/" + (f"?code={code['code']}" if code else "")
    browsers.open_url(url, chosen_browser())


if __name__ == "__main__":
    main()
