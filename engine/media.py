"""FFmpeg steps after a download, and tags/cover/lyrics with mutagen (PLAN §7, §8).

GPU encoding (h264_nvenc on the RTX A2000) is used when it works; otherwise x264 on the CPU.
"""
from __future__ import annotations

import subprocess
import threading
from pathlib import Path

from . import tools

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class Cancelled(Exception):
    pass


def ffmpeg_exe(ffmpeg_dir: str | None = None) -> str:
    folder = tools.find_ffmpeg_dir(ffmpeg_dir)
    if not folder:
        raise RuntimeError("FFmpeg wasn’t found. Install it with: winget install Gyan.FFmpeg")
    return str(folder / f"ffmpeg{tools.EXE}")


def run_ffmpeg(exe: str, args: list[str], *, cwd: Path | None = None, cancel: threading.Event | None = None) -> None:
    cmd = [exe, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", *args]
    proc = subprocess.Popen(cmd, cwd=str(cwd) if cwd else None, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                            creationflags=NO_WINDOW)
    while True:
        try:
            _out, err = proc.communicate(timeout=0.4)
            break
        except subprocess.TimeoutExpired:
            if cancel is not None and cancel.is_set():
                proc.kill()
                proc.communicate()
                raise Cancelled()
    if proc.returncode != 0:
        msg = (err or b"").decode("utf-8", "replace").strip().splitlines()
        raise RuntimeError("FFmpeg: " + (msg[-1] if msg else f"exit code {proc.returncode}"))


_nvenc: bool | None = None
_nvenc_lock = threading.Lock()


def has_nvenc(exe: str) -> bool:
    global _nvenc
    with _nvenc_lock:
        if _nvenc is None:
            try:
                run_ffmpeg(exe, ["-f", "lavfi", "-i", "color=black:s=256x144:d=0.2", "-c:v", "h264_nvenc", "-f", "null", "-"])
                _nvenc = True
            except Exception:
                _nvenc = False
        return _nvenc


def h264_args(exe: str) -> list[str]:
    """High-quality H.264: GPU when available, else CPU.

    CQ 23 on NVENC measured 6 Nov 2026: a 37 s 1080p clip = 28 MB (CQ 19 = 44 MB) with no visible difference
    from YouTube's own ~14 MB stream.
    """
    if has_nvenc(exe):
        return ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "23", "-b:v", "0", "-pix_fmt", "yuv420p"]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"]


def precise_cut_args(exe: str) -> list[str]:
    """Output arguments yt-dlp's FFmpeg downloader uses for a Precise cut (re-encode the clip)."""
    return [*h264_args(exe), "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"]


def make_cover(exe: str, thumb: Path, out: Path, square: bool) -> Path:
    vf = "crop='min(iw,ih)':'min(iw,ih)',scale='min(1200,iw)':-2" if square else "scale='min(1280,iw)':-2"
    run_ffmpeg(exe, ["-i", str(thumb), "-vf", vf, "-frames:v", "1", "-q:v", "2", str(out)])
    return out


def convert_h264(exe: str, src: Path, dst: Path, cancel=None) -> Path:
    run_ffmpeg(exe, ["-i", str(src), "-map", "0", *h264_args(exe), "-c:a", "copy", "-movflags", "+faststart", str(dst)], cancel=cancel)
    return dst


def burn_subs(exe: str, src: Path, ass_file: Path, dst: Path, cancel=None) -> Path:
    # Run inside the subtitle's folder so the filter path needs no Windows escaping.
    run_ffmpeg(exe, ["-i", str(src), "-vf", f"subtitles={ass_file.name}", *h264_args(exe), "-c:a", "copy",
                     "-movflags", "+faststart", str(dst)], cwd=ass_file.parent, cancel=cancel)
    return dst


def embed_subs(exe: str, src: Path, tracks: list[tuple[Path, str, str]], dst: Path, cancel=None) -> Path:
    """tracks: (srt path, 3-letter language, title). Switchable tracks inside the MP4 (mov_text)."""
    args = ["-i", str(src)]
    for path, _lang, _title in tracks:
        args += ["-i", str(path)]
    args += ["-map", "0:v", "-map", "0:a?"]
    for i in range(len(tracks)):
        args += ["-map", f"{i + 1}:0"]
    args += ["-c", "copy", "-c:s", "mov_text"]
    for i, (_p, lang, title) in enumerate(tracks):
        args += [f"-metadata:s:s:{i}", f"language={lang}", f"-metadata:s:s:{i}", f"handler_name={title}",
                 f"-metadata:s:s:{i}", f"title={title}"]
    args += ["-movflags", "+faststart", str(dst)]
    run_ffmpeg(exe, args, cancel=cancel)
    return dst


def lang3(code: str) -> str:
    from yt_dlp.utils import ISO639Utils

    return ISO639Utils.short2long(code.split("-")[0].lower()) or "und"


def date_text(upload_date: int | None) -> str | None:
    if not upload_date:
        return None
    s = str(upload_date)
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}" if len(s) == 8 else s


def tag_mp3(path: Path, *, title: str | None = None, artist: str | None = None, album: str | None = None,
            date: str | None = None, url: str | None = None, cover: bytes | None = None,
            lyrics: str | None = None, timed: list[tuple[str, int]] | None = None, lang: str = "eng") -> None:
    from mutagen.id3 import APIC, ID3, SYLT, TALB, TDRC, TIT2, TPE1, USLT, WOAS, ID3NoHeaderError

    try:
        tags = ID3(str(path))
    except ID3NoHeaderError:
        tags = ID3()
    if title:
        tags.setall("TIT2", [TIT2(encoding=3, text=title)])
    if artist:
        tags.setall("TPE1", [TPE1(encoding=3, text=artist)])
    if album:
        tags.setall("TALB", [TALB(encoding=3, text=album)])
    if date:
        tags.setall("TDRC", [TDRC(encoding=3, text=date)])
    if url:
        tags.setall("WOAS", [WOAS(url=url)])
    if cover:
        tags.setall("APIC", [APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=cover)])
    if lyrics:
        tags.setall("USLT", [USLT(encoding=3, lang=lang, desc="", text=lyrics)])
    if timed:
        tags.setall("SYLT", [SYLT(encoding=3, lang=lang, format=2, type=1, desc="", text=timed)])
    tags.save(str(path), v2_version=3)  # ID3v2.3: read by Windows Explorer, phones and car stereos


def tag_mp4(path: Path, *, title: str | None = None, artist: str | None = None, date: str | None = None,
            url: str | None = None, cover: bytes | None = None) -> None:
    from mutagen.mp4 import MP4, MP4Cover

    m = MP4(str(path))
    if title:
        m["\xa9nam"] = [title]
    if artist:
        m["\xa9ART"] = [artist]
    if date:
        m["\xa9day"] = [date]
    if url:
        m["\xa9cmt"] = [url]
    if cover:
        m["covr"] = [MP4Cover(cover, imageformat=MP4Cover.FORMAT_JPEG)]
    m.save()
