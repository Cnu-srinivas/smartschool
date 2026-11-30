"""Unit tests for the YouTube / Vimeo allowlist."""

from __future__ import annotations

import pytest

from app.modules.downloads.video_urls import UnsupportedVideoUrl, VideoProvider, parse_video_url

YT = "dQw4w9WgXcQ"


@pytest.mark.parametrize(
    "url",
    [
        f"https://www.youtube.com/watch?v={YT}",
        f"https://youtube.com/watch?v={YT}&t=42s",
        f"http://m.youtube.com/watch?v={YT}",
        f"https://youtu.be/{YT}",
        f"youtu.be/{YT}",
        f"https://www.youtube.com/embed/{YT}",
        f"https://www.youtube.com/shorts/{YT}",
        f"https://www.youtube-nocookie.com/embed/{YT}",
        f"https://www.youtube.com/live/{YT}?feature=share",
    ],
)
def test_youtube_variants(url: str) -> None:
    parsed = parse_video_url(url)
    assert parsed.provider is VideoProvider.YOUTUBE
    assert parsed.video_id == YT
    assert parsed.url == f"https://www.youtube.com/watch?v={YT}"
    assert parsed.embed_url == f"https://www.youtube-nocookie.com/embed/{YT}"
    assert parsed.thumbnail_url == f"https://i.ytimg.com/vi/{YT}/hqdefault.jpg"


@pytest.mark.parametrize(
    "url",
    [
        "https://vimeo.com/76979871",
        "https://vimeo.com/channels/staffpicks/76979871",
        "https://vimeo.com/groups/name/videos/76979871",
        "https://player.vimeo.com/video/76979871?h=abc",
    ],
)
def test_vimeo_variants(url: str) -> None:
    parsed = parse_video_url(url)
    assert parsed.provider is VideoProvider.VIMEO
    assert parsed.video_id == "76979871"
    assert parsed.embed_url == "https://player.vimeo.com/video/76979871"
    assert parsed.thumbnail_url is None


@pytest.mark.parametrize(
    "url",
    [
        "",
        "javascript:alert(1)",
        "data:text/html,<script>",
        f"ftp://youtube.com/watch?v={YT}",
        f"https://evil.com/watch?v={YT}",
        f"https://youtube.com.evil.com/watch?v={YT}",
        f"https://user:pass@youtube.com/watch?v={YT}",
        f"https://youtube.com:8443/watch?v={YT}",
        "https://www.youtube.com/watch?v=short",
        "https://www.youtube.com/watch?v=<script>xx",
        "https://www.youtube.com/channel/UC123",
        "https://vimeo.com/about",
        "https://player.vimeo.com/video/abc",
        "https://" + "a" * 600,
    ],
)
def test_rejected(url: str) -> None:
    with pytest.raises(UnsupportedVideoUrl):
        parse_video_url(url)
