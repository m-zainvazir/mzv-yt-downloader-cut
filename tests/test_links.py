"""M1: splitting and classifying pasted links."""
from __future__ import annotations

import pytest

from engine.links import classify, split_links

VID = "dQw4w9WgXcQ"


@pytest.mark.parametrize("raw, kind, extra", [
    (f"https://www.youtube.com/watch?v={VID}", "video", {"video_id": VID}),
    (f"youtube.com/watch?v={VID}&t=42s", "video", {"video_id": VID}),
    (f"https://youtu.be/{VID}", "video", {"video_id": VID}),
    (f"https://youtu.be/{VID}?list=PL123abc", "mixed", {"video_id": VID, "list_id": "PL123abc"}),
    (f"https://m.youtube.com/watch?v={VID}&list=PLxyz&index=3", "mixed", {"list_id": "PLxyz"}),
    (f"https://music.youtube.com/watch?v={VID}", "video", {}),
    (f"https://www.youtube.com/shorts/{VID}", "short", {"video_id": VID}),
    (f"https://www.youtube.com/live/{VID}?si=abc", "live", {"video_id": VID}),
    (f"https://www.youtube.com/embed/{VID}", "video", {}),
    ("https://www.youtube.com/playlist?list=PLFgquLnL59alCl_2TQvOiD5Vgm1hCaGSI", "playlist", {"list_id": "PLFgquLnL59alCl_2TQvOiD5Vgm1hCaGSI"}),
    ("https://www.youtube.com/@QuietHours", "channel", {"channel_url": "https://www.youtube.com/@QuietHours", "tab": None}),
    ("https://www.youtube.com/@QuietHours/shorts", "channel", {"tab": "shorts"}),
    ("https://www.youtube.com/@QuietHours/streams", "channel", {"tab": "live"}),
    ("https://www.youtube.com/channel/UCBR8-60-B28hp2BmDPdntcQ/videos", "channel", {"tab": "videos"}),
    ("https://www.youtube.com/c/SomeName", "channel", {}),
    ("https://vimeo.com/12345", "bad", {}),
    ("hello", "bad", {}),
    ("https://www.youtube.com/watch?v=tooShort", "bad", {}),
    ("https://evil-youtube.com/watch?v=" + VID, "bad", {}),
])
def test_classify(raw, kind, extra):
    link = classify(raw)
    assert link.type == kind
    for k, v in extra.items():
        assert getattr(link, k) == v


def test_split_dedupes_and_keeps_order():
    text = f"https://youtu.be/{VID}\nhttps://www.youtube.com/watch?v={VID}, https://www.youtube.com/@A  junk"
    links = split_links(text)
    assert [l.type for l in links] == ["video", "channel", "bad"]


def test_channel_tab_urls():
    link = classify("https://www.youtube.com/@QuietHours")
    assert link.channel_tab_url("videos").endswith("/@QuietHours/videos")
    assert link.channel_tab_url("shorts").endswith("/@QuietHours/shorts")
    assert link.channel_tab_url("live").endswith("/@QuietHours/streams")
