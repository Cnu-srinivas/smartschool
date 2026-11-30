"""Gallery albums (with images) and banners."""

from __future__ import annotations

from datetime import date, timedelta

import httpx

from app.modules.cms.models import CmsMediaKind
from tests.modules.cms.conftest import API, CmsFactory, audit_actions, error_code

GALLERY = f"{API}/cms/gallery"
BANNERS = f"{API}/cms/banners"


async def test_album_images_lifecycle(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], cms: CmsFactory
) -> None:
    res = await client.post(
        GALLERY, json={"title": "Science Fair", "status": "published"}, headers=superadmin_headers
    )
    assert res.status_code == 201, res.text
    album_id = res.json()["id"]
    assert res.json()["image_count"] == 0

    first, second, third = [await cms.media() for _ in range(3)]
    added = await client.post(
        f"{GALLERY}/{album_id}/images",
        json={"media_ids": [first.id, second.id, first.id]},
        headers=superadmin_headers,
    )
    assert added.status_code == 200, added.text
    assert [i["media_id"] for i in added.json()["images"]] == [first.id, second.id]
    # Adding again skips images that are already in the album.
    again = await client.post(
        f"{GALLERY}/{album_id}/images",
        json={"media_ids": [second.id, third.id]},
        headers=superadmin_headers,
    )
    images = again.json()["images"]
    assert [i["media_id"] for i in images] == [first.id, second.id, third.id]
    assert again.json()["cover"]["id"] == first.id  # first image is the default cover

    ids = [i["id"] for i in images]
    reordered = await client.put(
        f"{GALLERY}/{album_id}/images/order",
        json={"ids": list(reversed(ids))},
        headers=superadmin_headers,
    )
    assert [i["media_id"] for i in reordered.json()["images"]] == [third.id, second.id, first.id]
    incomplete = await client.put(
        f"{GALLERY}/{album_id}/images/order", json={"ids": ids[:1]}, headers=superadmin_headers
    )
    assert incomplete.status_code == 422
    assert error_code(incomplete) == "invalid_order"

    captioned = await client.patch(
        f"{GALLERY}/{album_id}/images/{ids[0]}",
        json={"caption": "Winners"},
        headers=superadmin_headers,
    )
    assert next(i for i in captioned.json()["images"] if i["id"] == ids[0])["caption"] == "Winners"

    removed = await client.delete(
        f"{GALLERY}/{album_id}/images/{ids[1]}", headers=superadmin_headers
    )
    assert removed.json()["image_count"] == 2

    document = await cms.media(kind=CmsMediaKind.DOCUMENT)
    not_image = await client.post(
        f"{GALLERY}/{album_id}/images",
        json={"media_ids": [document.id]},
        headers=superadmin_headers,
    )
    assert not_image.status_code == 422

    listing = await client.get(GALLERY, headers=superadmin_headers)
    item = next(i for i in listing.json()["items"] if i["id"] == album_id)
    assert item["image_count"] == 2

    deleted = await client.delete(f"{GALLERY}/{album_id}", headers=superadmin_headers)
    assert deleted.status_code == 204
    actions = await audit_actions(client, superadmin_headers, "cms_gallery_album", album_id)
    assert {"create", "add_images", "reorder_images", "remove_image", "delete"} <= set(actions)
    # The media stay in the library and can now be deleted.
    usage = await client.get(f"{API}/cms/media/{first.id}/usage", headers=superadmin_headers)
    assert usage.json()["usages"] == []


async def test_gallery_permissions(client: httpx.AsyncClient, headers_for, cms: CmsFactory) -> None:
    album = await cms.album(images=0)
    viewer = await headers_for("cms_gallery:view")
    assert (await client.get(f"{GALLERY}/{album.id}", headers=viewer)).status_code == 200
    media = await cms.media()
    denied = await client.post(
        f"{GALLERY}/{album.id}/images", json={"media_ids": [media.id]}, headers=viewer
    )
    assert denied.status_code == 403
    assert (await client.delete(f"{GALLERY}/{album.id}", headers=viewer)).status_code == 403
    assert (await client.get(GALLERY, headers=await headers_for())).status_code == 403


async def test_banners_crud_order_and_states(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], cms: CmsFactory
) -> None:
    image = await cms.media()
    today = date.today()
    res = await client.post(
        BANNERS,
        json={
            "title": "Welcome",
            "caption": "Admissions open",
            "media_id": image.id,
            "link_url": "/apply",
            "link_label": "Apply",
        },
        headers=superadmin_headers,
    )
    assert res.status_code == 201, res.text
    first = res.json()
    assert first["state"] == "active"
    assert first["sort_order"] == 0
    second = (
        await client.post(
            BANNERS,
            json={
                "media_id": image.id,
                "starts_on": (today + timedelta(days=10)).isoformat(),
                "link_url": "https://example.com/tour",
            },
            headers=superadmin_headers,
        )
    ).json()
    assert second["state"] == "scheduled"
    assert second["sort_order"] == 1

    bad_link = await client.post(
        BANNERS,
        json={"media_id": image.id, "link_url": "javascript:alert(1)"},
        headers=superadmin_headers,
    )
    assert bad_link.status_code == 422
    bad_dates = await client.patch(
        f"{BANNERS}/{second['id']}",
        json={"ends_on": today.isoformat()},
        headers=superadmin_headers,
    )
    assert bad_dates.status_code == 422
    assert error_code(bad_dates) == "invalid_date_range"

    off = await client.patch(
        f"{BANNERS}/{first['id']}", json={"is_active": False}, headers=superadmin_headers
    )
    assert off.json()["state"] == "inactive"

    order = await client.put(
        f"{BANNERS}/order", json={"ids": [second["id"], first["id"]]}, headers=superadmin_headers
    )
    assert order.status_code == 200, order.text
    listing = await client.get(BANNERS, headers=superadmin_headers)
    assert [b["id"] for b in listing.json()["items"]] == [second["id"], first["id"]]

    deleted = await client.delete(f"{BANNERS}/{first['id']}", headers=superadmin_headers)
    assert deleted.status_code == 204
    assert {"create", "update", "delete"} <= set(
        await audit_actions(client, superadmin_headers, "cms_banner", first["id"])
    )


async def test_banner_permissions(client: httpx.AsyncClient, headers_for, cms: CmsFactory) -> None:
    banner = await cms.banner()
    viewer = await headers_for("cms_banner:view")
    assert (await client.get(BANNERS, headers=viewer)).status_code == 200
    denied = await client.patch(f"{BANNERS}/{banner.id}", json={"title": "X"}, headers=viewer)
    assert denied.status_code == 403
    # Updating a banner needs cms_banner:add (the catalog has no cms_banner:edit).
    adder = await headers_for("cms_banner:add")
    ok = await client.patch(f"{BANNERS}/{banner.id}", json={"title": "X"}, headers=adder)
    assert ok.status_code == 200
    assert (await client.delete(f"{BANNERS}/{banner.id}", headers=adder)).status_code == 403
