"""Pure helpers: slugs, colours and URL checks (no database, no HTTP)."""

from __future__ import annotations

import html
import re
import unicodedata
from urllib.parse import urlsplit

SLUG_MAX = 120
SLUG_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
SLUG_RE = re.compile(SLUG_PATTERN)
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_CONTROL_RE = re.compile(r"[\x00-\x20\x7f]")
_NON_SLUG_RE = re.compile(r"[^a-z0-9]+")
_IFRAME_SRC_RE = re.compile(r"""<iframe\b[^>]*?\ssrc\s*=\s*(["'])(.*?)\1""", re.IGNORECASE)
MAP_HOSTS = frozenset({"www.google.com", "google.com", "maps.google.com"})
URL_MAX = 2000


def slugify(value: str, max_length: int = SLUG_MAX) -> str:
    """ASCII, lower-case, dash-separated slug ("Sports Day 2025!" -> "sports-day-2025").

    Returns "" when nothing usable is left (e.g. a title in a non-Latin script); callers then
    fall back to a generated slug.
    """
    ascii_text = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    slug = _NON_SLUG_RE.sub("-", ascii_text.lower()).strip("-")
    return slug[:max_length].strip("-")


def check_slug(value: str) -> str:
    slug = value.strip().lower()
    if not slug or len(slug) > SLUG_MAX or not SLUG_RE.match(slug):
        raise ValueError("Use lower-case letters, digits and single dashes (e.g. 'sports-day')")
    return slug


def check_color(value: str) -> str:
    if not COLOR_RE.match(value.strip()):
        raise ValueError("Use a hex colour such as #1d4ed8")
    return value.strip().lower()


def check_http_url(value: str) -> str:
    """An absolute ``http(s)://host/...`` URL (no ``javascript:``, ``data:``, spaces...)."""
    url = value.strip()
    if not url or len(url) > URL_MAX or _CONTROL_RE.search(url) or "\\" in url:
        raise ValueError("Enter a valid http(s) URL")
    parts = urlsplit(url)
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        raise ValueError("Enter a valid http(s) URL")
    return url


def check_link(value: str) -> str:
    """An http(s) URL or a path on this site (``/apply``, ``/news/sports-day``)."""
    url = value.strip()
    if url.startswith("/") and not url.startswith("//"):
        if len(url) > URL_MAX or _CONTROL_RE.search(url) or "\\" in url:
            raise ValueError("Enter a valid link")
        return url
    return check_http_url(url)


def check_map_embed_url(value: str) -> str:
    """A Google Maps embed URL. The whole ``<iframe ...>`` snippet is accepted too (its
    ``src`` is kept); nothing else from the snippet is stored."""
    raw = value.strip()
    match = _IFRAME_SRC_RE.search(raw)
    url = html.unescape(match.group(2)).strip() if match else raw
    error = "Use a Google Maps embed link (https://www.google.com/maps/embed?pb=...)"
    if not url or len(url) > URL_MAX or _CONTROL_RE.search(url):
        raise ValueError(error)
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or host not in MAP_HOSTS or parts.username or parts.port:
        raise ValueError(error)
    embed = parts.path.startswith("/maps/embed") or (
        parts.path.startswith("/maps") and "output=embed" in parts.query
    )
    if not embed:
        raise ValueError(error)
    return url
