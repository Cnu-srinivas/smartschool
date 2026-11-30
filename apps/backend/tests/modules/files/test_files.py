from __future__ import annotations

import httpx

from tests.core.test_storage import PDF_BYTES, PNG_BYTES
from tests.factories import Factory, auth_headers

URL = "/api/v1/files"


async def upload(client: httpx.AsyncClient, headers, name: str, content: bytes, ctype: str):
    return await client.post(URL, headers=headers, files={"file": (name, content, ctype)})


async def test_upload_and_download(client: httpx.AsyncClient, factory: Factory):
    owner = await factory.user(permissions=["file:add"])
    headers = auth_headers(owner)
    response = await upload(client, headers, "report card.pdf", PDF_BYTES, "application/pdf")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["original_name"] == "report card.pdf"
    assert body["content_type"] == "application/pdf"
    assert body["uploaded_by_id"] == owner.id

    download = await client.get(f"{URL}/{body['id']}/download", headers=headers)
    assert download.status_code == 200
    assert download.content == PDF_BYTES
    assert download.headers["content-disposition"].startswith("attachment;")
    assert download.headers["x-content-type-options"] == "nosniff"


async def test_rejects_dangerous_or_mismatched_files(client: httpx.AsyncClient, headers_for):
    headers = await headers_for("file:add")
    cases = [
        ("x.svg", b"<svg xmlns='http://www.w3.org/2000/svg'/>", "image/svg+xml"),
        ("x.html", b"<html><script>alert(1)</script></html>", "text/html"),
        ("x.png", b"MZ\x90\x00 definitely an exe", "image/png"),
        ("x.txt", b"<script>alert(1)</script>", "text/plain"),
        ("x.php", b"<?php system($_GET['c']); ?>", "application/x-php"),
        ("noextension", PNG_BYTES, "image/png"),
    ]
    for name, content, ctype in cases:
        response = await upload(client, headers, name, content, ctype)
        assert response.status_code == 422, name
        assert response.json()["error"]["code"] == "file_rejected", name


async def test_upload_requires_permission(client: httpx.AsyncClient, headers_for):
    response = await upload(client, await headers_for(), "a.png", PNG_BYTES, "image/png")
    assert response.status_code == 403


async def test_other_users_cannot_download(client: httpx.AsyncClient, factory: Factory):
    owner = await factory.user(permissions=["file:add"])
    file_id = (await upload(client, auth_headers(owner), "a.png", PNG_BYTES, "image/png")).json()[
        "id"
    ]

    stranger = await factory.user()
    assert (
        await client.get(f"{URL}/{file_id}/download", headers=auth_headers(stranger))
    ).status_code == 404
    viewer = await factory.user(permissions=["file:view"])
    assert (
        await client.get(f"{URL}/{file_id}/download", headers=auth_headers(viewer))
    ).status_code == 200
    assert (await client.get(f"/api/v1/files/public/{file_id}")).status_code == 404


async def test_signed_url(client: httpx.AsyncClient, factory: Factory):
    owner = await factory.user(permissions=["file:add"])
    headers = auth_headers(owner)
    file_id = (await upload(client, headers, "a.png", PNG_BYTES, "image/png")).json()["id"]

    signed = (await client.get(f"{URL}/{file_id}/signed-url", headers=headers)).json()
    path = signed["url"].removeprefix("http://testserver")
    ok = await client.get(path)
    assert ok.status_code == 200
    assert ok.content == PNG_BYTES
    assert ok.headers["content-disposition"].startswith("inline;")

    tampered = path.replace(f"/signed/{file_id}", f"/signed/{file_id + 1}")
    assert (await client.get(tampered)).status_code == 404
    expired = path.replace("expires=", "expires=1")  # changes the signed value
    assert (await client.get(expired)).status_code == 404


async def test_delete_file(client: httpx.AsyncClient, factory: Factory):
    user = await factory.user(permissions=["file:add", "file:delete"])
    headers = auth_headers(user)
    file_id = (await upload(client, headers, "a.png", PNG_BYTES, "image/png")).json()["id"]
    assert (await client.delete(f"{URL}/{file_id}", headers=headers)).status_code == 204
    assert (await client.get(f"{URL}/{file_id}", headers=headers)).status_code == 404
