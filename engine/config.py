"""App-wide constants and paths.

Renaming the app is a one-line change: APP_NAME.
Everything the app writes lives under DATA_DIR inside the project folder.
"""
from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "MZV YT Downloader"
APP_ID = "MZV.YTDownloader"  # Windows notification identity (AppUserModelID)

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "web"
ASSETS_DIR = ROOT / "assets"

# MZV_DATA_DIR lets tests use a throwaway folder.
DATA_DIR = Path(os.environ.get("MZV_DATA_DIR", str(ROOT / "data")))
TEMP_DIR = DATA_DIR / "temp"      # unfinished downloads
LOG_DIR = DATA_DIR / "logs"
CACHE_DIR = DATA_DIR / "cache"    # yt-dlp cache (pip's cache also points here)
ENGINE_FILE = DATA_DIR / "engine.json"  # port + pid of the running engine
SECRET_FILE = DATA_DIR / "secret"       # random key; only the launcher and this tab know it

HOST = "127.0.0.1"
DEFAULT_PORT = 47815
COOKIE_NAME = "mzv_key"


def ensure_dirs() -> None:
    for d in (DATA_DIR, TEMP_DIR, LOG_DIR, CACHE_DIR):
        d.mkdir(parents=True, exist_ok=True)
