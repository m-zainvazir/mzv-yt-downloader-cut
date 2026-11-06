"""Keeping yt-dlp current (PLAN §12): auto-update at start-up, "Update now", nightly as a fallback.

yt-dlp is the only part that needs regular updates (YouTube changes often). Updates install into the
project's .venv with pip (cache in data/cache/pip); the new version is used after the engine restarts.
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from .config import CACHE_DIR, DATA_DIR

log = logging.getLogger("updater")

STATE_FILE = DATA_DIR / "update.json"
CHECK_EVERY = 12 * 3600  # seconds between automatic checks
PACKAGE = "yt-dlp[default,curl-cffi]"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def installed_version() -> str:
    from importlib.metadata import version

    return version("yt-dlp")


def _key(v: str):
    from packaging.version import InvalidVersion, Version

    try:
        return Version(v)
    except InvalidVersion:
        return Version("0")


def latest_version(pre: bool = False, timeout: float = 10) -> str | None:
    """Newest yt-dlp on PyPI. pre=True includes the nightly builds (published as pre-releases)."""
    with urllib.request.urlopen("https://pypi.org/pypi/yt-dlp/json", timeout=timeout) as resp:
        data = json.load(resp)
    if not pre:
        return data["info"]["version"]
    versions = [v for v, files in data.get("releases", {}).items() if files]
    return max(versions, key=_key) if versions else None


def is_newer(candidate: str | None, current: str) -> bool:
    return bool(candidate) and _key(candidate) > _key(current)


def _python() -> str:
    exe = Path(sys.executable)
    console = exe.with_name("python.exe")  # pip under pythonw.exe can't show anything anyway; use python.exe
    return str(console if console.exists() else exe)


def upgrade(pre: bool = False, timeout: float = 600) -> tuple[bool, str]:
    env = dict(os.environ, PIP_CACHE_DIR=str(CACHE_DIR / "pip"), PIP_DISABLE_PIP_VERSION_CHECK="1")
    cmd = [_python(), "-m", "pip", "install", "--upgrade", "--quiet"] + (["--pre"] if pre else []) + [PACKAGE]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env, creationflags=NO_WINDOW)
    out = (proc.stdout + proc.stderr).strip()
    return proc.returncode == 0, out[-800:]


def _load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_state(state: dict) -> None:
    try:
        STATE_FILE.write_text(json.dumps(state), encoding="utf-8")
    except OSError:
        pass


def check_and_update(pre: bool = False, force: bool = False) -> dict:
    """Returns {"updated", "version", "latest", "message"}. Never raises (network trouble is reported)."""
    current = installed_version()
    state = _load_state()
    if not force and time.time() - state.get("checked", 0) < CHECK_EVERY:
        return {"updated": False, "version": current, "latest": state.get("latest"), "message": "Checked recently."}
    try:
        latest = latest_version(pre=pre)
    except Exception as exc:
        return {"updated": False, "version": current, "latest": None,
                "message": f"Couldn’t check for updates (no internet?): {type(exc).__name__}"}
    _save_state({"checked": time.time(), "latest": latest})
    if not is_newer(latest, current):
        return {"updated": False, "version": current, "latest": latest,
                "message": f"yt-dlp {current} is the newest {'build' if pre else 'stable version'}."}
    ok, out = upgrade(pre=pre)
    if not ok:
        log.warning("yt-dlp update failed: %s", out)
        return {"updated": False, "version": current, "latest": latest, "message": "The update failed. Details are in the log."}
    log.info("yt-dlp updated %s -> %s", current, latest)
    return {"updated": True, "version": current, "latest": latest,
            "message": f"yt-dlp updated from {current} to {latest}."}
