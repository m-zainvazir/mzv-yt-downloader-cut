"""Finding the outside programs the engine uses (FFmpeg, Node) and their versions.

FFmpeg is installed system-wide with winget (Gyan.FFmpeg). Search order:
  1. a folder set in Settings,
  2. PATH,
  3. winget's default package folders.
Node is the PC's existing install (PATH, then Program Files).
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Iterator

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
EXE = ".exe" if os.name == "nt" else ""


def _winget_ffmpeg_dirs() -> Iterator[Path]:
    roots = []
    if os.environ.get("LOCALAPPDATA"):
        roots.append(Path(os.environ["LOCALAPPDATA"]) / "Microsoft" / "WinGet" / "Packages")
    if os.environ.get("ProgramFiles"):
        roots.append(Path(os.environ["ProgramFiles"]) / "WinGet" / "Packages")
    for root in roots:
        if not root.is_dir():
            continue
        for pkg in sorted(root.glob("Gyan.FFmpeg*"), reverse=True):
            for exe in sorted(pkg.glob(f"*/bin/ffmpeg{EXE}"), reverse=True):
                yield exe.parent


def _has_ffmpeg(folder: Path) -> bool:
    return (folder / f"ffmpeg{EXE}").is_file() and (folder / f"ffprobe{EXE}").is_file()


def find_ffmpeg_dir(override: str | None = None) -> Path | None:
    """Folder holding ffmpeg and ffprobe, or None if FFmpeg isn't found."""
    candidates: list[Path] = []
    if override:
        p = Path(override)
        candidates.append(p if p.is_dir() else p.parent)
    on_path = shutil.which("ffmpeg")
    if on_path:
        candidates.append(Path(on_path).resolve().parent)
    candidates.extend(_winget_ffmpeg_dirs())
    for folder in candidates:
        if _has_ffmpeg(folder):
            return folder
    return None


def ensure_ffmpeg_on_path(override: str | None = None) -> Path | None:
    """Put FFmpeg's folder on this process's PATH.

    yt-dlp checks for FFmpeg on PATH before cut downloads (ignoring ffmpeg_location), and a PATH change
    made by winget isn't seen by programs started before it.
    """
    folder = find_ffmpeg_dir(override)
    if folder:
        parts = os.environ.get("PATH", "").split(os.pathsep)
        if str(folder) not in parts:
            os.environ["PATH"] = os.pathsep.join([str(folder), *parts])
    return folder


def find_node() -> Path | None:
    on_path = shutil.which("node")
    if on_path:
        return Path(on_path)
    for env in ("ProgramFiles", "ProgramFiles(x86)"):
        base = os.environ.get(env)
        if base and (Path(base) / "nodejs" / f"node{EXE}").is_file():
            return Path(base) / "nodejs" / f"node{EXE}"
    return None


def find_js_runtime() -> tuple[str, Path] | None:
    """The JavaScript runtime yt-dlp uses for YouTube's player code: Node (the desktop PC has it), else Deno
    (the server image has it)."""
    node = find_node()
    if node:
        return "node", node
    deno = shutil.which("deno")
    return ("deno", Path(deno)) if deno else None


def js_runtime_label(found: tuple[str, Path] | None = None) -> str | None:
    """e.g. "Node 24.11.0" or "Deno 2.9.8"."""
    found = found or find_js_runtime()
    if not found:
        return None
    name, path = found
    line = _first_line([str(path), "--version"]) or ""
    m = re.search(r"(\d+\.\d+\.\d+)", line)
    return f"{name.capitalize()} {m.group(1) if m else '?'}"


def _first_line(cmd: list[str]) -> str | None:
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=15, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return None
    lines = (out.stdout or out.stderr or "").strip().splitlines()
    return lines[0] if lines else None


def ffmpeg_version(folder: Path | None) -> str | None:
    if not folder:
        return None
    line = _first_line([str(folder / f"ffmpeg{EXE}"), "-hide_banner", "-version"])
    m = re.search(r"ffmpeg version (\S+)", line or "")
    return m.group(1) if m else None


def node_version(node: Path | None) -> str | None:
    if not node:
        return None
    line = _first_line([str(node), "--version"])
    return line.lstrip("v") if line else None


def ytdlp_version() -> str:
    from yt_dlp.version import __version__

    return __version__
