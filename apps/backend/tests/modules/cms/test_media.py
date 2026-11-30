"""Media library: validated uploads, usage check, delete."""

from __future__ import annotations

import httpx

from tests.modules.cms.conftest import API, PNG, CmsFactory, audit_actions, error_code

MEDIA = f"{API}/cms/media"


async def test_upload_list_rename_delete(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str]
) -> None:
    res = await client.post(
        MEDIA,
        files={"file": ("campus.png", PNG, "image/png")},
        data={"kind": "image", "title": "Campus"},
        headers=superadmin_headers,
    )
    assert res.status_code == 201, res.text
    media = res.json()
    assert media["kind"] == "image"
    assert media["original_name"] == "campus.png"
    assert media["content_type"] == "image/png"

    # Served publicly (the website shows it without a login).
    public = await client.get(media["url"].replace("http://testserver", ""))
    assert public.status_code == 200
    assert public.content == PNG

    listing = await client.get(MEDIA, headers=superadmin_headers, params={"q": "campus"})
    assert [m["id"] for m in listing.json()["items"]] == [media["id"]]
    images = await client.get(MEDIA, headers=superadmin_headers, params={"kind": "document"})
    assert media["id"] not in [m["id"] for m in images.json()["items"]]

    renamed = await client.patch(
        f"{MEDIA}/{media['id']}", json={"title": "Main campus"}, headers=superadmin_headers
    )
    assert renamed.json()["title"] == "Main campus"

    deleted = await client.delete(f"{MEDIA}/{media['id']}", headers=superadmin_headers)
    assert deleted.status_code == 204
    assert (
        await client.get(f"{MEDIA}/{media['id']}", headers=superadmin_headers)
    ).status_code == 404
    gone = await client.get(media["url"].replace("http://testserver", ""))
    assert gone.status_code == 404
    actions = await audit_actions(client, superadmin_headers, "cms_media", media["id"])
    assert {"upload", "update", "delete"} <= set(actions)


async def test_upload_rejects_dangerous_files(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str]
) -> None:
    svg = await client.post(
        MEDIA,
        files={"file": ("x.svg", b"<svg onload='alert(1)'></svg>", "image/svg+xml")},
        data={"kind": "image"},
        headers=superadmin_headers,
    )
    assert svg.status_code == 422
    fake = await client.post(
        MEDIA,
        files={"file": ("x.png", b"<?php echo 1; ?>", "image/png")},
        data={"kind": "image"},
        headers=superadmin_headers,
    )
    assert fake.status_code == 422
    pdf_as_image = await client.post(
        MEDIA,
        files={"file": ("doc.pdf", b"%PDF-1.4\n%%EOF\n", "application/pdf")},
        data={"kind": "image"},
        headers=superadmin_headers,
    )
    assert pdf_as_image.status_code == 422
    bad_kind = await client.post(
        MEDIA,
        files={"file": ("campus.png", PNG, "image/png")},
        data={"kind": "video"},
        headers=superadmin_headers,
    )
    assert bad_kind.status_code == 422


async def test_media_in_use_cannot_be_deleted(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], cms: CmsFactory
) -> None:
    media = await cms.media()
    page = await cms.page(featured_media_id=media.id, title="About")
    await cms.banner(media_id=media.id, title="Hero")
    inline = await cms.media()
    await cms.news(
        body_html=f'<p><img src="http://testserver/api/v1/files/public/{inline.file_id}"></p>'
    )

    usage = await client.get(f"{MEDIA}/{media.id}/usage", headers=superadmin_headers)
    entities = {(u["entity"], u["title"]) for u in usage.json()["usages"]}
    assert ("page", "About") in entities
    assert ("banner", "Hero") in entities

    blocked = await client.delete(f"{MEDIA}/{media.id}", headers=superadmin_headers)
    assert blocked.status_code == 409
    assert error_code(blocked) == "in_use"
    inline_blocked = await client.delete(f"{MEDIA}/{inline.id}", headers=superadmin_headers)
    assert inline_blocked.status_code == 409

    # A soft-deleted page no longer counts (its reference is released on delete).
    await client.delete(f"{API}/cms/pages/{page.id}", headers=superadmin_headers)
    usage = await client.get(f"{MEDIA}/{media.id}/usage", headers=superadmin_headers)
    assert {u["entity"] for u in usage.json()["usages"]} == {"banner"}


async def test_media_permissions(client: httpx.AsyncClient, headers_for, cms: CmsFactory) -> None:
    media = await cms.media()
    viewer = await headers_for("cms_media:view")
    assert (await client.get(MEDIA, headers=viewer)).status_code == 200
    denied = await client.post(MEDIA, files={"file": ("a.png", PNG, "image/png")}, headers=viewer)
    assert denied.status_code == 403
    assert (await client.delete(f"{MEDIA}/{media.id}", headers=viewer)).status_code == 403
    assert (await client.get(MEDIA, headers=await headers_for())).status_code == 403
