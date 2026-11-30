"""News and events (admin)."""

from __future__ import annotations

from datetime import date

import httpx

from tests.modules.cms.conftest import API, CmsFactory, audit_actions, error_code, future, past

NEWS = f"{API}/cms/news"
EVENTS = f"{API}/cms/events"


async def test_news_crud_with_expiry(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], cms: CmsFactory
) -> None:
    image = await cms.media()
    res = await client.post(
        NEWS,
        json={
            "title": "Sports Day",
            "summary": "All about it",
            "body_html": "<p>Fun<iframe src='x'></iframe></p>",
            "image_media_id": image.id,
            "status": "published",
            "publish_at": past(2).isoformat(),
            "expires_at": future(5).isoformat(),
        },
        headers=superadmin_headers,
    )
    assert res.status_code == 201, res.text
    item = res.json()
    assert item["slug"] == "sports-day"
    assert item["body_html"] == "<p>Fun</p>"
    assert item["image"]["id"] == image.id
    assert item["image"]["url"].endswith(f"/files/public/{image.file_id}")
    assert item["state"] == "published"

    expired = await client.patch(
        f"{NEWS}/{item['id']}",
        json={"publish_at": past(10).isoformat(), "expires_at": past(1).isoformat()},
        headers=superadmin_headers,
    )
    assert expired.json()["state"] == "expired"
    listing = await client.get(NEWS, headers=superadmin_headers, params={"state": "expired"})
    assert [n["id"] for n in listing.json()["items"]] == [item["id"]]

    bad = await client.patch(
        f"{NEWS}/{item['id']}",
        json={"expires_at": past(20).isoformat()},
        headers=superadmin_headers,
    )
    assert bad.status_code == 422
    assert error_code(bad) == "invalid_expiry"

    deleted = await client.delete(f"{NEWS}/{item['id']}", headers=superadmin_headers)
    assert deleted.status_code == 204
    actions = await audit_actions(client, superadmin_headers, "cms_news", item["id"])
    assert {"create", "update", "delete"} <= set(actions)


async def test_news_validation_and_permissions(client: httpx.AsyncClient, headers_for) -> None:
    adder = await headers_for("cms_news:add")
    res = await client.post(
        NEWS,
        json={
            "title": "X",
            "publish_at": future(2).isoformat(),
            "expires_at": future(1).isoformat(),
        },
        headers=adder,
    )
    assert res.status_code == 422
    empty = await client.post(NEWS, json={"title": ""}, headers=adder)
    assert empty.status_code == 422
    assert (await client.get(NEWS, headers=adder)).status_code == 403
    viewer = await headers_for("cms_news:view")
    assert (await client.post(NEWS, json={"title": "X"}, headers=viewer)).status_code == 403
    assert (await client.delete(f"{NEWS}/1", headers=viewer)).status_code == 403


async def test_event_crud_and_date_range(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str]
) -> None:
    res = await client.post(
        EVENTS,
        json={
            "title": "Annual Day",
            "venue": "Main hall",
            "start_date": "2026-12-10",
            "end_date": "2026-12-11",
            "status": "published",
        },
        headers=superadmin_headers,
    )
    assert res.status_code == 201, res.text
    event = res.json()
    assert event["slug"] == "annual-day"
    assert event["public_path"] == "/events/annual-day"

    # Editing keeps the slug (legacy appended -1 on every save).
    for _ in range(2):
        again = await client.patch(
            f"{EVENTS}/{event['id']}", json={"venue": "Garden"}, headers=superadmin_headers
        )
        assert again.json()["slug"] == "annual-day"

    bad = await client.patch(
        f"{EVENTS}/{event['id']}", json={"end_date": "2026-12-01"}, headers=superadmin_headers
    )
    assert bad.status_code == 422
    assert error_code(bad) == "invalid_date_range"
    bad_create = await client.post(
        EVENTS,
        json={"title": "X", "start_date": "2026-01-02", "end_date": "2026-01-01"},
        headers=superadmin_headers,
    )
    assert bad_create.status_code == 422

    listing = await client.get(EVENTS, headers=superadmin_headers, params={"q": "annual"})
    assert listing.json()["total"] == 1
    assert (
        await client.delete(f"{EVENTS}/{event['id']}", headers=superadmin_headers)
    ).status_code == 204
    assert (
        await client.get(f"{EVENTS}/{event['id']}", headers=superadmin_headers)
    ).status_code == 404


async def test_event_permissions(client: httpx.AsyncClient, headers_for, cms: CmsFactory) -> None:
    event = await cms.event(date(2026, 5, 1))
    viewer = await headers_for("cms_event:view")
    assert (await client.get(f"{EVENTS}/{event.id}", headers=viewer)).status_code == 200
    denied = await client.patch(f"{EVENTS}/{event.id}", json={"title": "Y"}, headers=viewer)
    assert denied.status_code == 403
    assert (await client.get(EVENTS, headers=await headers_for())).status_code == 403
