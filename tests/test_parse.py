"""M1: turning yt-dlp's raw data into qualities, subtitle tracks and the lyrics verdict."""
from __future__ import annotations

from engine.youtube import caption_has_words, flat_entry, friendly_error, parse_qualities, parse_tracks, pick_lyrics


def fmt(note, vcodec="avc1.640028", h=1080, w=1920, fps=30, size=50_000_000, protocol="https", ext="mp4"):
    return {"format_note": note, "vcodec": vcodec, "acodec": "none", "height": h, "width": w, "fps": fps,
            "filesize": size, "protocol": protocol, "ext": ext}


AUDIO = {"vcodec": "none", "acodec": "mp4a.40.2", "ext": "m4a", "filesize": 3_000_000, "format_note": "medium"}


def test_60fps_video_has_hd_only_at_60():
    formats = [fmt("1080p60", fps=60), fmt("720p60", h=720, w=1280, fps=60), fmt("480p", h=480, w=854), AUDIO]
    keys = [q["key"] for q in parse_qualities(formats, 200)]
    assert keys == ["1080p60", "720p60", "480p"]


def test_premium_and_storyboards_skipped_and_h264_preferred_for_size():
    formats = [
        fmt("1080p Premium", size=200_000_000),
        fmt("1080p", vcodec="vp09.00.40.08", size=40_000_000),
        fmt("1080p", size=30_000_000),
        fmt("1080p", size=90_000_000, protocol="m3u8_native"),
        {"format_note": "storyboard", "vcodec": "none", "acodec": "none", "ext": "mhtml"},
        AUDIO,
    ]
    (q,) = parse_qualities(formats, 200)
    assert q["key"] == "1080p" and q["h264"] is True
    assert q["size"] == 33_000_000  # direct H.264 stream + m4a audio


def test_widescreen_label_wins_over_pixel_height():
    # A 1920x800 film is still YouTube's "1080p"
    (q,) = parse_qualities([fmt("1080p", h=800, w=1920), AUDIO], 100)
    assert q["key"] == "1080p"


def test_vertical_short_uses_short_side():
    (q,) = parse_qualities([fmt("", h=1920, w=1080)], 30)
    assert q["key"] == "1080p"


def test_tracks_kinds_and_order():
    info = {
        "subtitles": {"es": [{"name": "Spanish"}], "en": [{"name": "English"}], "live_chat": [{}]},
        "automatic_captions": {"en-orig": [{"name": "English (Original)"}], "en": [{"name": "English"}],
                               "fr": [{"name": "French"}]},
    }
    tracks = parse_tracks(info)
    assert [(t["lang"], t["kinds"]) for t in tracks] == [
        ("en", ["uploaded", "auto"]), ("es", ["uploaded"]), ("fr", ["translated"])]
    assert tracks[0]["auto_key"] == "en-orig"


def test_lyrics_pick_prefers_uploaded_in_song_language():
    tracks = [{"lang": "en", "kinds": ["auto"], "auto_key": "en-orig"}, {"lang": "es", "kinds": ["uploaded"]}]
    assert pick_lyrics(tracks, "en")[0] == "auto"  # uploaded Spanish is a translation, not the lyrics
    assert pick_lyrics(tracks, "es")[0] == "uploaded"
    assert pick_lyrics([], "en") is None


MUSIC_ONLY_VTT = """WEBVTT
Kind: captions
Language: en

00:00:00.000 --> 00:00:04.000
[Music]

00:00:04.000 --> 00:00:09.000
[Music] [Applause]
"""

LYRICS_VTT = """WEBVTT

00:00:12.000 --> 00:00:15.000
<c>we're</c> no strangers to love

00:00:15.000 --> 00:00:19.000
you know the rules and so do I
"""


def test_music_only_captions_are_not_lyrics():
    assert caption_has_words(MUSIC_ONLY_VTT) is False
    assert caption_has_words(LYRICS_VTT) is True
    assert caption_has_words("") is False


def test_flat_entry_marks_private_and_deleted():
    assert flat_entry({"id": "abcdefghijk", "title": "[Private video]"}, "Ch")["unavailable"]
    assert "deleted" in flat_entry({"id": "abcdefghijk", "title": "[Deleted video]"}, "Ch")["unavailable"]
    ok = flat_entry({"id": "abcdefghijk", "title": "Song", "duration": 200, "url": "https://www.youtube.com/shorts/abcdefghijk"}, "Ch")
    assert ok["unavailable"] is None and ok["channel"] == "Ch" and ok["is_short"] is True
    assert flat_entry({"id": "bad"}, "Ch") is None


def test_friendly_errors():
    assert "private" in friendly_error("ERROR: [youtube] x: Private video. Sign in if you've been granted access")
    assert "cookies.txt" in friendly_error("Sign in to confirm you’re not a bot")
    assert "Age-restricted" in friendly_error("Sign in to confirm your age")
    assert "limiting" in friendly_error("HTTP Error 429: Too Many Requests")
    assert friendly_error("something odd").startswith("Couldn’t read this video")
