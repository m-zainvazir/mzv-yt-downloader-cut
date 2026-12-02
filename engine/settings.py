"""Settings (PLAN §5, §10), stored in data/settings.json.

A bad or missing value falls back to its default; the rest of the file still loads.
"""
from __future__ import annotations

import json
import os
import threading
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

from .config import DATA_DIR

SETTINGS_FILE = DATA_DIR / "settings.json"


class Settings(BaseModel):
    # Look
    layout: Literal["table", "studio"] = "table"
    palette: Literal["violet", "blue", "teal"] = "violet"
    theme: Literal["system", "light", "dark"] = "system"
    font: str = Field("Inter", max_length=80)
    text_size: Literal["small", "normal", "large"] = "normal"
    on_open: Literal["last", "blank"] = "last"
    browser: str = Field("", max_length=1000)  # "" Chrome (else Windows default) · "default" · path to a browser .exe
    # New videos
    default_kind: Literal["mp3", "mp4"] = "mp3"
    default_q: str = "128"
    # Where files go
    save: Literal["folder", "ask", "chrome"] = "folder"
    folder: str = r"D:\Downloads\YouTube"
    new_playlist_folder: bool = False
    if_exists: Literal["number", "replace", "skip"] = "number"
    # Lyrics
    lyrics_as: Literal["lrc", "mp3", "both"] = "lrc"
    # Engine
    parallel: int = Field(2, ge=1, le=4)
    notify: bool = True
    auto_update: bool = True
    cookies_file: str | None = None
    ffmpeg_dir: str | None = None

    @field_validator("browser")
    @classmethod
    def _browser(cls, v: str) -> str:
        if v in ("", "default") or v.lower().endswith(".exe"):
            return v
        raise ValueError("Choose a browser's .exe file")


def _clean(raw: dict[str, Any]) -> Settings:
    good: dict[str, Any] = {}
    for name in Settings.model_fields:
        if name in raw:
            try:
                Settings(**{name: raw[name]})
                good[name] = raw[name]
            except ValidationError:
                pass
    return Settings(**good)


class SettingsStore:
    def __init__(self, path=SETTINGS_FILE):
        self.path = path
        self._lock = threading.Lock()
        self._value = self._load()

    def _load(self) -> Settings:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            return _clean(raw if isinstance(raw, dict) else {})
        except (OSError, ValueError):
            return Settings()

    def get(self) -> Settings:
        return self._value

    def update(self, patch: dict[str, Any]) -> Settings:
        """Apply a partial update; raises ValidationError if any value is invalid."""
        with self._lock:
            unknown = set(patch) - set(Settings.model_fields)
            if unknown:
                raise ValueError(f"Unknown settings: {', '.join(sorted(unknown))}")
            merged = Settings(**{**self._value.model_dump(), **patch})
            self._value = merged
            self._save()
            return merged

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(self._value.model_dump_json(indent=2), encoding="utf-8")
        os.replace(tmp, self.path)
