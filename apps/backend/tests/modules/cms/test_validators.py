"""Unit tests for the pure helpers (slugs, links, map URLs, publication state)."""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.core.db import utcnow
from app.modules.cms.common import content_state
from app.modules.cms.models import CmsPublishStatus
from app.modules.cms.validators import (
    check_color,
    check_http_url,
    check_link,
    check_map_embed_url,
    check_slug,
    slugify,
)


@pytest.mark.parametrize(
    ("title", "slug"),
    [
        ("Sports Day 2025!", "sports-day-2025"),
        ("  Élève   de l'année ", "eleve-de-l-annee"),
        ("a--b__c", "a-b-c"),
        ("مدرسة", ""),
    ],
)
def test_slugify(title: str, slug: str) -> None:
    assert slugify(title) == slug


def test_slugify_respects_max_length() -> None:
    assert len(slugify("word " * 100, 30)) <= 30
    assert not slugify("word " * 100, 30).endswith("-")


def test_check_slug() -> None:
    assert check_slug("About-Us") == "about-us"
    for bad in ("", "a b", "-a", "a-", "a--b", "a/b", "x" * 121):
        with pytest.raises(ValueError):
            check_slug(bad)


def test_links() -> None:
    assert check_http_url("https://example.com/a?b=1") == "https://example.com/a?b=1"
    assert check_link("/apply") == "/apply"
    for bad in ("javascript:alert(1)", "data:text/html,x", "ftp://x.com", "https://", "//x.com",
                "https://ex ample.com", "http:\\\\evil.com"):  # fmt: skip
        with pytest.raises(ValueError):
            check_link(bad)


def test_map_embed_url() -> None:
    url = "https://www.google.com/maps/embed?pb=!1m18!1m12"
    assert check_map_embed_url(url) == url
    snippet = f'<iframe src="{url}&amp;z=1" width="600" height="450"></iframe>'
    assert check_map_embed_url(snippet) == f"{url}&z=1"
    assert check_map_embed_url("https://maps.google.com/maps?q=x&output=embed")
    for bad in (
        "https://www.google.com/search?q=x",
        "http://www.google.com/maps/embed?pb=1",
        "https://www.google.com.evil.com/maps/embed?pb=1",
        "https://user@www.google.com/maps/embed?pb=1",
        "<iframe src='https://evil.example.com/maps/embed'></iframe>",
    ):
        with pytest.raises(ValueError):
            check_map_embed_url(bad)


def test_colors() -> None:
    assert check_color("#AABBCC") == "#aabbcc"
    with pytest.raises(ValueError):
        check_color("red")


def test_content_state() -> None:
    now = utcnow()
    hour = timedelta(hours=1)
    draft, published = CmsPublishStatus.DRAFT, CmsPublishStatus.PUBLISHED
    assert content_state(draft, None, now) == "draft"
    assert content_state(published, None, now) == "published"
    assert content_state(published, now + hour, now) == "scheduled"
    assert content_state(published, now - hour, now, now - timedelta(minutes=1)) == "expired"
    assert content_state(published, now - hour, now, now + hour) == "published"
