"""Subtitles and lyrics (PLAN §8): clean YouTube's auto-captions, cut + re-time to a clip, convert formats.

YouTube's auto-generated VTT repeats each line (the "rolling" display) and carries word timings;
clean_auto() turns that into one event per spoken line.
"""
from __future__ import annotations

import re
from pathlib import Path

import pysubs2

_TAG = re.compile(r"<[^>]+>")
_SOUND_ONLY = re.compile(r"^\s*(\[[^\]]*\]|\([^)]*\)|♪+|\s)*\s*$")


def load(path: Path | str) -> pysubs2.SSAFile:
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    return pysubs2.SSAFile.from_string(text)


def _plain(text: str) -> str:
    text = text.replace("\\N", "\n").replace("\\n", "\n")
    text = _TAG.sub("", text)
    text = re.sub(r"\{[^}]*\}", "", text)  # ASS override tags
    return "\n".join(l.strip() for l in text.splitlines() if l.strip())


def clean_auto(subs: pysubs2.SSAFile) -> pysubs2.SSAFile:
    """One event per line: keep each cue's newest line, drop the 10 ms "scroll" cues and repeats."""
    out = pysubs2.SSAFile()
    last_text = None
    for ev in subs:
        if ev.end - ev.start <= 50:
            continue
        lines = _plain(ev.text).splitlines()
        if not lines:
            continue
        text = lines[-1]
        if text == last_text and out.events:
            out.events[-1].end = max(out.events[-1].end, ev.end)
            continue
        out.append(pysubs2.SSAEvent(start=ev.start, end=ev.end, text=text))
        last_text = text
    # cues overlap on screen in YouTube's layout; trim each to start of the next
    for a, b in zip(out.events, out.events[1:]):
        if a.end > b.start:
            a.end = b.start
    return out


def tidy(subs: pysubs2.SSAFile) -> pysubs2.SSAFile:
    """Plain text, no styling tags, empty events dropped (for uploaded subtitles)."""
    out = pysubs2.SSAFile()
    for ev in subs:
        text = _plain(ev.text)
        if text:
            out.append(pysubs2.SSAEvent(start=ev.start, end=ev.end, text=text.replace("\n", "\\N")))
    return out


def cut(subs: pysubs2.SSAFile, start_s: float, end_s: float) -> pysubs2.SSAFile:
    """Keep only what falls inside [start, end] and shift it so the clip starts at 0."""
    start_ms, end_ms = int(start_s * 1000), int(end_s * 1000)
    out = pysubs2.SSAFile()
    for ev in subs:
        if ev.end <= start_ms or ev.start >= end_ms:
            continue
        out.append(pysubs2.SSAEvent(start=max(ev.start, start_ms) - start_ms,
                                    end=min(ev.end, end_ms) - start_ms, text=ev.text))
    return out


def has_words(subs: pysubs2.SSAFile) -> bool:
    return any(not _SOUND_ONLY.match(_plain(ev.text)) for ev in subs)


def _lyric_line(text: str) -> str:
    """One lyric line without YouTube's "♪" marks."""
    return re.sub(r"\s{2,}", " ", re.sub(r"[♪♫]", " ", " ".join(_plain(text).splitlines()))).strip()


def _lrc_stamp(ms: int) -> str:
    ms = max(0, ms)
    return f"[{ms // 60000:02d}:{(ms // 1000) % 60:02d}.{(ms % 1000) // 10:02d}]"


def to_lrc(subs: pysubs2.SSAFile, title: str = "", artist: str = "") -> str:
    lines = []
    if title:
        lines.append(f"[ti:{title}]")
    if artist:
        lines.append(f"[ar:{artist}]")
    for ev in subs:
        text = _lyric_line(ev.text)
        if text:
            lines.append(_lrc_stamp(ev.start) + text)
    return "\n".join(lines) + "\n"


def to_plain_lyrics(subs: pysubs2.SSAFile) -> str:
    return "\n".join(t for t in (_lyric_line(ev.text) for ev in subs) if t)


def timed_lyrics(subs: pysubs2.SSAFile) -> list[tuple[str, int]]:
    return [(t, int(ev.start)) for ev in subs if (t := _lyric_line(ev.text))]


def export(subs: pysubs2.SSAFile, fmt: str, title: str = "", artist: str = "") -> str:
    """Text of the file in the chosen format: srt, vtt, ass or lrc."""
    if fmt == "lrc":
        return to_lrc(subs, title, artist)
    if fmt == "ass":
        styled = pysubs2.SSAFile.from_string(subs.to_string("srt"))
        style = styled.styles["Default"]
        style.fontname, style.fontsize, style.outline, style.shadow, style.marginv = "Arial", 22, 1.6, 0, 18
        return styled.to_string("ass")
    return subs.to_string("vtt" if fmt == "vtt" else "srt")
