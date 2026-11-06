"""Desktop-shortcut entry point.

Starts the engine (hidden, no console) if it isn't running, then opens a Chrome tab.
If the engine is already running, it just opens another tab to it.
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
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from engine.config import APP_NAME, COOKIE_NAME, ENGINE_FILE, HOST, LOG_DIR, SECRET_FILE, ensure_dirs  # noqa: E402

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


def find_chrome() -> str | None:
    candidates = []
    for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        base = os.environ.get(env)
        if base:
            candidates.append(Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe")
    if os.name == "nt":
        import winreg

        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(hive, r"Software\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe") as key:
                    candidates.insert(0, Path(winreg.QueryValue(key, None)))
            except OSError:
                pass
    for c in candidates:
        if c.is_file():
            return str(c)
    return None


def open_tab(url: str) -> None:
    chrome = find_chrome()
    if chrome:
        subprocess.Popen([chrome, url], close_fds=True)
    else:
        webbrowser.open(url)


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
    open_tab(url)


if __name__ == "__main__":
    main()
