"""File names (PLAN §1): "Title - Channel.ext", Windows-safe, with the "if it exists" rule."""
from __future__ import annotations

import re
from pathlib import Path

# Characters Windows doesn't allow in names, swapped for look-alikes so titles still read the same.
_LOOKALIKE = {"<": "‹", ">": "›", ":": "꞉", '"': "”", "/": "⁄", "\\": "⧵", "|": "∣", "?": "？", "*": "＊"}
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
MAX_BASE = 150  # characters; leaves room for " (2).en.srt" and a deep folder


def clean_channel(channel: str | None) -> str:
    return re.sub(r"\s+-\s+Topic$", "", (channel or "").strip())


def sanitize(name: str, fallback: str = "video") -> str:
    name = "".join(_LOOKALIKE.get(ch, ch) for ch in name or "")
    name = re.sub(r"[\x00-\x1f\x7f]", "", name)
    name = re.sub(r"\s+", " ", name).strip().rstrip(". ")
    if not name:
        name = fallback
    if name.split(".")[0].upper() in _RESERVED:
        name = "_" + name
    if len(name) > MAX_BASE:
        name = name[:MAX_BASE].rstrip(". ")
    return name


def base_name(title: str, channel: str | None) -> str:
    ch = clean_channel(channel)
    return sanitize(f"{title} - {ch}" if ch else title)


def plan_paths(folder: Path, base: str, suffixes: list[str], if_exists: str) -> tuple[str | None, dict[str, Path]]:
    """Choose the final base name for a set of files that belong together (video + .lrc + .srt ...).

    suffixes: e.g. [".mp3", ".lrc"] or [".en.srt", ".es.srt"].
    if_exists: "number" -> add (2), (3)...; "replace" -> same names; "skip" -> returns (None, {}) if any exists.
    """
    def paths_for(b: str) -> dict[str, Path]:
        return {s: folder / f"{b}{s}" for s in suffixes}

    first = paths_for(base)
    taken = any(p.exists() for p in first.values())
    if not taken or if_exists == "replace":
        return base, first
    if if_exists == "skip":
        return None, {}
    n = 2
    while True:
        b = f"{base} ({n})"
        cand = paths_for(b)
        if not any(p.exists() for p in cand.values()):
            return b, cand
        n += 1
