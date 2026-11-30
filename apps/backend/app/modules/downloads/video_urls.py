"""Video URL allowlist: YouTube and Vimeo only, the embed URL is derived on the server.

Used by video tutorials and lesson plans (lecture videos). Anything else (other hosts,
``javascript:`` / ``data:`` URLs, credentials in the URL, odd ports) is refused, so a stored
URL can always be rendered as an ``<iframe src>`` without trusting client input.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from urllib.parse import parse_qs, urlsplit


class VideoProvider(StrEnum):
    YOUTUBE = "youtube"
    VIMEO = "vimeo"


@dataclass(frozen=True, slots=True)
class ParsedVideo:
    provider: VideoProvider
    video_id: str
    url: str  # canonical watch URL
    embed_url: str
    thumbnail_url: str | None


class UnsupportedVideoUrl(ValueError):
    """The URL is not a recognised YouTube or Vimeo video link."""


_YOUTUBE_HOSTS = frozenset(
    {
        "youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com",
        "youtube-nocookie.com", "www.youtube-nocookie.com", "youtu.be",
    }
)  # fmt: skip
_VIMEO_HOSTS = frozenset({"vimeo.com", "www.vimeo.com", "player.vimeo.com"})
_YOUTUBE_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_VIMEO_ID = re.compile(r"^\d{1,12}$")
_YOUTUBE_PATH_PREFIXES = ("embed", "shorts", "live", "v")
MAX_URL_LENGTH = 500


def _youtube(host: str, path: list[str], query: dict[str, list[str]]) -> ParsedVideo | None:
    video_id: str | None = None
    if host == "youtu.be":
        video_id = path[0] if path else None
    elif path[:1] == ["watch"]:
        video_id = (query.get("v") or [None])[0]
    elif len(path) >= 2 and path[0] in _YOUTUBE_PATH_PREFIXES:
        video_id = path[1]
    if video_id is None or not _YOUTUBE_ID.match(video_id):
        return None
    return ParsedVideo(
        provider=VideoProvider.YOUTUBE,
        video_id=video_id,
        url=f"https://www.youtube.com/watch?v={video_id}",
        embed_url=f"https://www.youtube-nocookie.com/embed/{video_id}",
        thumbnail_url=f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
    )


def _vimeo(host: str, path: list[str]) -> ParsedVideo | None:
    if host == "player.vimeo.com":
        candidate = path[1] if len(path) >= 2 and path[0] == "video" else None
    else:
        # vimeo.com/123, vimeo.com/channels/<name>/123, vimeo.com/groups/<g>/videos/123
        candidate = path[-1] if path else None
    if candidate is None or not _VIMEO_ID.match(candidate):
        return None
    return ParsedVideo(
        provider=VideoProvider.VIMEO,
        video_id=candidate,
        url=f"https://vimeo.com/{candidate}",
        embed_url=f"https://player.vimeo.com/video/{candidate}",
        thumbnail_url=None,
    )


def parse_video_url(raw: str) -> ParsedVideo:
    """Parse and normalise a YouTube / Vimeo URL. Raises :class:`UnsupportedVideoUrl`."""
    value = (raw or "").strip()
    if not value or len(value) > MAX_URL_LENGTH:
        raise UnsupportedVideoUrl("Enter a YouTube or Vimeo video link")
    if "://" not in value:
        value = f"https://{value}"
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError as exc:
        raise UnsupportedVideoUrl("Enter a YouTube or Vimeo video link") from exc
    host = (parts.hostname or "").lower()
    if (
        parts.scheme.lower() not in {"http", "https"}
        or parts.username is not None
        or parts.password is not None
        or port not in (None, 80, 443)
    ):
        raise UnsupportedVideoUrl("Enter a YouTube or Vimeo video link")
    path = [segment for segment in parts.path.split("/") if segment]
    parsed: ParsedVideo | None = None
    if host in _YOUTUBE_HOSTS:
        parsed = _youtube(host, path, parse_qs(parts.query))
    elif host in _VIMEO_HOSTS:
        parsed = _vimeo(host, path)
    if parsed is None:
        raise UnsupportedVideoUrl("Only YouTube and Vimeo video links are supported")
    return parsed
