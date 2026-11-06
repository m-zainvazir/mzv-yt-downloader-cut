"""After the raw download (PLAN §7, §8): subtitles and lyrics, H.264, burn-in / embed, artwork + tags, final names."""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Callable

from . import media, naming
from . import subs as subtools


class AlreadySaved(Exception):
    """"If it exists: Skip" and the file is already there."""


def sub_key(item: dict, lang: str) -> tuple[str, bool] | None:
    """yt-dlp's subtitle key for one of the video's languages, and whether it's auto-generated."""
    t = next((t for t in item.get("tracks") or [] if t["lang"] == lang), None)
    if not t:
        return None
    if "uploaded" in t["kinds"]:
        return lang, False
    return (t.get("auto_key") or lang), True


def needed_subs(item: dict, download_now: bool = False) -> dict[str, tuple[str, bool]]:
    """Which subtitle tracks a job needs: {lang: (yt-dlp key, is_auto)}."""
    c = item["choice"]
    langs: list[str] = []
    if download_now:
        langs = list(c["subs"]["langs"])
    elif c["kind"] == "mp4" and c["subs"]["with_video"] != "off":
        langs = c["subs"]["langs"][:1] if c["subs"]["with_video"] == "burn" else list(c["subs"]["langs"])
    elif c["kind"] == "mp3" and c.get("lyrics_on") and item.get("lyrics"):
        langs = [lyrics_lang(item)]
    out = {}
    for lang in langs:
        k = sub_key(item, lang)
        if k:
            out[lang] = k
    return out


def lyrics_lang(item: dict) -> str:
    """The language that becomes the lyrics: the user's pick, else the detected one (PLAN §8)."""
    return item["choice"].get("lyrics_lang") or item["lyrics"]["lang"]


def prepare_subs(item: dict, fetched: dict[str, dict]) -> dict:
    """{lang: {"path", "auto"}} -> {lang: cleaned (and cut, if trimmed) SSAFile}."""
    trim = item["choice"].get("trim")
    out = {}
    for lang, f in fetched.items():
        try:
            ssa = subtools.load(f["path"])
        except Exception:
            continue
        ssa = subtools.clean_auto(ssa) if f["auto"] else subtools.tidy(ssa)
        if trim:
            ssa = subtools.cut(ssa, trim["start"], trim["end"])
        out[lang] = ssa
    return out


def track_name(item: dict, lang: str) -> str:
    t = next((t for t in item.get("tracks") or [] if t["lang"] == lang), None)
    return t["name"] if t else lang


def place(job: dict, outputs: dict[str, Path], if_exists: str) -> list[Path]:
    """Move finished files into the destination folder with the naming rules."""
    item = job["item"]
    dest = Path(job["dest_dir"])
    dest.mkdir(parents=True, exist_ok=True)
    base, paths = naming.plan_paths(dest, naming.base_name(item["title"] or item["id"], item.get("channel")),
                                    list(outputs), if_exists)
    if base is None:
        raise AlreadySaved()
    files = []
    for suffix, src in outputs.items():
        dst = paths[suffix]
        if dst.exists():
            dst.unlink()  # "Replace"
        shutil.move(str(src), str(dst))
        files.append(dst)
    return files


def finish_media(job: dict, fetched: dict, settings, cancel, stage: Callable[[str], None]) -> list[Path]:
    exe = media.ffmpeg_exe(settings.ffmpeg_dir)
    item = job["item"]
    c = item["choice"]
    cur = Path(fetched["media"])
    tmp = cur.parent
    title = item["title"] or item["id"]
    artist = naming.clean_channel(item.get("channel"))
    url = item["url"]
    date = media.date_text(item.get("upload_date"))
    src = item.get("source") or {}
    album = src.get("folder") if src.get("kind") == "playlist" else None
    prepared = prepare_subs(item, fetched.get("subs") or {})

    cover = None
    if c["artwork"] and fetched.get("thumb"):
        try:
            cover = media.make_cover(exe, Path(fetched["thumb"]), tmp / "cover.jpg", square=c["kind"] == "mp3").read_bytes()
        except Exception:
            cover = None

    outputs: dict[str, Path] = {}
    if c["kind"] == "mp4":
        if c.get("compat_h264") and not fetched.get("h264"):
            stage("Converting to H.264")
            cur = media.convert_h264(exe, cur, tmp / "h264.mp4", cancel)
        mode = c["subs"]["with_video"]
        langs = [l for l in c["subs"]["langs"] if prepared.get(l) is not None and len(prepared[l])]
        if mode == "burn" and langs:
            stage("Burning in subtitles")
            ass = tmp / "burn.ass"
            ass.write_text(subtools.export(prepared[langs[0]], "ass"), encoding="utf-8")
            cur = media.burn_subs(exe, cur, ass, tmp / "burned.mp4", cancel)
        elif mode == "embed" and langs:
            stage("Adding subtitles")
            tracks = []
            for i, lang in enumerate(langs):
                p = tmp / f"embed{i}.srt"
                p.write_text(subtools.export(prepared[lang], "srt"), encoding="utf-8")
                tracks.append((p, media.lang3(lang), track_name(item, lang)))
            cur = media.embed_subs(exe, cur, tracks, tmp / "embedded.mp4", cancel)
        if c["artwork"]:
            stage("Adding artwork")
            media.tag_mp4(cur, title=title, artist=artist, date=date, url=url, cover=cover)
        outputs[".mp4"] = cur
    else:
        lyr = None
        if c.get("lyrics_on") and item.get("lyrics"):
            ssa = prepared.get(lyrics_lang(item))
            if ssa is not None and subtools.has_words(ssa):
                lyr = ssa
        inside = lyr is not None and settings.lyrics_as in ("mp3", "both")
        if c["artwork"] or inside:
            stage("Adding artwork and tags")
            media.tag_mp3(cur, title=title if c["artwork"] else None, artist=artist if c["artwork"] else None,
                          album=album if c["artwork"] else None, date=date if c["artwork"] else None,
                          url=url if c["artwork"] else None, cover=cover,
                          lyrics=subtools.to_plain_lyrics(lyr) if inside else None,
                          timed=subtools.timed_lyrics(lyr) if inside else None,
                          lang=media.lang3(lyrics_lang(item)) if inside else "eng")
        outputs[".mp3"] = cur
        if lyr is not None and settings.lyrics_as in ("lrc", "both"):
            p = tmp / "lyrics.lrc"
            p.write_text(subtools.to_lrc(lyr, title, artist), encoding="utf-8")
            outputs[".lrc"] = p
    return place(job, outputs, job.get("if_exists") or settings.if_exists)


def finish_subtitles(job: dict, fetched: dict, settings) -> list[Path]:
    """"Download now": just the subtitle files (trimmed part only, re-timed, if the video is trimmed)."""
    item = job["item"]
    c = item["choice"]
    prepared = prepare_subs(item, fetched)
    tmp = Path(job["tmp"])
    fmt = c["subs"]["fmt"]
    outputs: dict[str, Path] = {}
    for lang in c["subs"]["langs"]:
        ssa = prepared.get(lang)
        if ssa is None or not len(ssa):
            continue
        p = tmp / f"sub-{lang}.{fmt}"
        p.write_text(subtools.export(ssa, fmt, item["title"], naming.clean_channel(item.get("channel"))), encoding="utf-8")
        outputs[f".{lang}.{fmt}"] = p
    if not outputs:
        raise RuntimeError("There’s no subtitle text in the chosen part of the video.")
    return place(job, outputs, job.get("if_exists") or settings.if_exists)
