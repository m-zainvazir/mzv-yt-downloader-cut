"""Splitting pasted text into YouTube links and classifying each one (PLAN §7, "Links")."""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

VIDEO_ID = r"[A-Za-z0-9_-]{11}"
_ID_RE = re.compile(rf"^{VIDEO_ID}$")
_HOSTS = ("youtube.com", "youtu.be", "youtube-nocookie.com")
_CHANNEL_RE = re.compile(r"^/(@[^/]+|channel/UC[\w-]{22}|c/[^/]+|user/[^/]+)(?:/([a-z]+))?/?$", re.I)
_TAB_FROM_PATH = {"videos": "videos", "shorts": "shorts", "streams": "live", "live": "live"}
TAB_PATH = {"videos": "videos", "shorts": "shorts", "live": "streams"}
TAB_LABEL = {"videos": "Videos", "shorts": "Shorts", "live": "Live"}

TYPES = ("video", "short", "live", "playlist", "mixed", "channel", "bad")


@dataclass(frozen=True)
class Link:
    raw: str
    type: str
    video_id: str | None = None
    list_id: str | None = None
    channel_url: str | None = None  # e.g. https://www.youtube.com/@QuietHours (no tab)
    tab: str | None = None          # channel tab named in the link, if any

    @property
    def video_url(self) -> str:
        return f"https://www.youtube.com/watch?v={self.video_id}"

    @property
    def playlist_url(self) -> str:
        return f"https://www.youtube.com/playlist?list={self.list_id}"

    def channel_tab_url(self, tab: str) -> str:
        return f"{self.channel_url}/{TAB_PATH.get(tab, 'videos')}"

    @property
    def key(self) -> tuple:
        return (self.type, self.video_id, self.list_id, (self.channel_url or "").lower())


def _is_youtube(host: str) -> bool:
    host = host.lower().rstrip(".")
    return any(host == h or host.endswith("." + h) for h in _HOSTS)


def classify(raw: str) -> Link:
    s = raw.strip().strip("<>\"'()[]")
    if not re.match(r"^https?://", s, re.I):
        if re.match(r"^(www\.|m\.|music\.)?(youtube\.com|youtu\.be)/", s, re.I):
            s = "https://" + s
        else:
            return Link(raw, "bad")
    u = urlparse(s)
    if not u.hostname or not _is_youtube(u.hostname):
        return Link(raw, "bad")
    qs = parse_qs(u.query)
    v = (qs.get("v") or [None])[0]
    lst = (qs.get("list") or [None])[0]
    path = re.sub(r"/{2,}", "/", u.path or "/")

    if u.hostname.lower().endswith("youtu.be"):
        vid = path.strip("/").split("/")[0]
        if _ID_RE.match(vid):
            return Link(raw, "mixed" if lst else "video", video_id=vid, list_id=lst)
        return Link(raw, "bad")

    m = re.match(rf"^/shorts/({VIDEO_ID})", path)
    if m:
        return Link(raw, "short", video_id=m.group(1))
    m = re.match(rf"^/live/({VIDEO_ID})", path)
    if m:
        return Link(raw, "live", video_id=m.group(1))
    m = re.match(rf"^/(?:embed|v|e)/({VIDEO_ID})", path)
    if m:
        return Link(raw, "video", video_id=m.group(1))
    if path.rstrip("/") == "/watch" and v and _ID_RE.match(v):
        return Link(raw, "mixed" if lst else "video", video_id=v, list_id=lst)
    if path.rstrip("/") == "/playlist" and lst:
        return Link(raw, "playlist", list_id=lst)
    m = _CHANNEL_RE.match(path)
    if m:
        tab = _TAB_FROM_PATH.get((m.group(2) or "").lower())
        return Link(raw, "channel", channel_url=f"https://www.youtube.com/{m.group(1)}", tab=tab)
    return Link(raw, "bad")


def split_links(text: str) -> list[Link]:
    """All links in the pasted text, in order, without duplicates."""
    seen: set[tuple] = set()
    out: list[Link] = []
    for token in re.split(r"[\s,]+", text or ""):
        if not token:
            continue
        link = classify(token)
        if link.type != "bad" and link.key in seen:
            continue
        seen.add(link.key)
        out.append(link)
    return out
