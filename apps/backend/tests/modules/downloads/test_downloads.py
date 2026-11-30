"""Download center: content types, contents, shares, public links, portal, videos."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_token
from app.modules.downloads.models import DownloadShare
from tests.factories import Factory, auth_headers
from tests.modules.homework.helpers import PDF_BYTES, School, error_code, set_portal

API = "/api/v1/downloads"
PUBLIC = "/api/v1/public/downloads/shares"


async def content_type(
    client: httpx.AsyncClient, headers: dict[str, str], name: str = "Notes"
) -> int:
    response = await client.post(f"{API}/content-types", headers=headers, json={"name": name})
    assert response.status_code == 201, response.text
    return int(response.json()["id"])


async def file_content(
    client: httpx.AsyncClient, headers: dict[str, str], type_id: int, title: str = "Syllabus"
) -> dict[str, Any]:
    upload = await client.post(
        f"{API}/uploads",
        headers=headers,
        files={"file": ("syllabus.pdf", PDF_BYTES, "application/pdf")},
    )
    assert upload.status_code == 201, upload.text
    created = await client.post(
        f"{API}/contents",
        headers=headers,
        json={"title": title, "content_type_id": type_id, "file_id": upload.json()["file_id"]},
    )
    assert created.status_code == 201, created.text
    return dict(created.json())


async def share(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    school: School,
    content_ids: list[int],
    audiences: list[dict[str, Any]],
    **overrides: Any,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "title": "Term material",
        "description": "<p>Read <a href='javascript:x'>this</a></p>",
        "share_date": school.today.isoformat(),
        "valid_until": school.in_year(30).isoformat(),
        "content_ids": content_ids,
        "audiences": audiences,
    }
    body.update(overrides)
    response = await client.post(f"{API}/shares", headers=headers, json=body)
    assert response.status_code == 201, response.text
    return dict(response.json())


async def test_content_types(
    client: httpx.AsyncClient, school: School, superadmin_headers: dict, headers_for: Any
) -> None:
    type_id = await content_type(client, superadmin_headers)
    dup = await client.post(
        f"{API}/content-types", headers=superadmin_headers, json={"name": "notes"}
    )
    assert dup.status_code == 409
    assert error_code(dup) == "name_taken"
    renamed = await client.patch(
        f"{API}/content-types/{type_id}", headers=superadmin_headers, json={"name": "Study notes"}
    )
    assert renamed.json()["name"] == "Study notes"
    uploader = await headers_for("content:add")
    listed = await client.get(f"{API}/content-types", headers=uploader)
    assert listed.status_code == 200
    assert (
        await client.get(f"{API}/content-types", headers=await headers_for())
    ).status_code == 403
    assert (
        await client.post(f"{API}/content-types", headers=uploader, json={"name": "X"})
    ).status_code == 403
    await file_content(client, superadmin_headers, type_id)
    in_use = await client.delete(f"{API}/content-types/{type_id}", headers=superadmin_headers)
    assert in_use.status_code == 409
    spare = await content_type(client, superadmin_headers, "Spare")
    assert (
        await client.delete(f"{API}/content-types/{spare}", headers=superadmin_headers)
    ).status_code == 204


async def test_contents(
    client: httpx.AsyncClient, school: School, superadmin_headers: dict, headers_for: Any
) -> None:
    type_id = await content_type(client, superadmin_headers)
    created = await file_content(client, superadmin_headers, type_id)
    assert (created["kind"], created["file"]["original_name"]) == ("file", "syllabus.pdf")
    link = await client.post(
        f"{API}/contents",
        headers=superadmin_headers,
        json={
            "title": "Reading",
            "content_type_id": type_id,
            "external_url": "https://example.org/a",
        },
    )
    assert link.json()["kind"] == "link"
    both = await client.post(
        f"{API}/contents",
        headers=superadmin_headers,
        json={
            "title": "x",
            "content_type_id": type_id,
            "file_id": created["file"]["file_id"],
            "external_url": "https://example.org",
        },
    )
    assert both.status_code == 422
    neither = await client.post(
        f"{API}/contents",
        headers=superadmin_headers,
        json={"title": "x", "content_type_id": type_id},
    )
    assert neither.status_code == 422
    bad_link = await client.post(
        f"{API}/contents",
        headers=superadmin_headers,
        json={"title": "x", "content_type_id": type_id, "external_url": "javascript:alert(1)"},
    )
    assert bad_link.status_code == 422
    reused = await client.post(
        f"{API}/contents",
        headers=superadmin_headers,
        json={"title": "x", "content_type_id": type_id, "file_id": created["file"]["file_id"]},
    )
    assert reused.status_code == 422
    other = await headers_for("content:add", "content:view")
    upload = await client.post(
        f"{API}/uploads",
        headers=superadmin_headers,
        files={"file": ("a.pdf", PDF_BYTES, "application/pdf")},
    )
    foreign = await client.post(
        f"{API}/contents",
        headers=other,
        json={"title": "x", "content_type_id": type_id, "file_id": upload.json()["file_id"]},
    )
    assert foreign.status_code == 422
    listed = await client.get(f"{API}/contents", headers=other, params={"kind": "link"})
    assert [c["id"] for c in listed.json()["items"]] == [link.json()["id"]]
    download = await client.get(f"{API}/contents/{created['id']}/download", headers=other)
    assert download.content == PDF_BYTES
    link_download = await client.get(f"{API}/contents/{link.json()['id']}/download", headers=other)
    assert link_download.status_code == 404
    viewer = await headers_for("content:view")
    assert (
        await client.post(
            f"{API}/uploads",
            headers=viewer,
            files={"file": ("a.pdf", PDF_BYTES, "application/pdf")},
        )
    ).status_code == 403
    assert (
        await client.delete(f"{API}/contents/{created['id']}", headers=viewer)
    ).status_code == 403
    assert (
        await client.delete(f"{API}/contents/{created['id']}", headers=superadmin_headers)
    ).status_code == 204


async def test_shares_and_public_link(
    client: httpx.AsyncClient,
    db: AsyncSession,
    school: School,
    superadmin_headers: dict,
    headers_for: Any,
) -> None:
    type_id = await content_type(client, superadmin_headers)
    content = await file_content(client, superadmin_headers, type_id)
    other = await file_content(client, superadmin_headers, type_id, "Other")
    bad = await client.post(
        f"{API}/shares",
        headers=superadmin_headers,
        json={
            "title": "x",
            "share_date": school.today.isoformat(),
            "content_ids": [content["id"]],
            "audiences": [{"kind": "class_section", "class_section_id": 999999}, {"kind": "role"}],
        },
    )
    assert bad.status_code == 422
    unknown = await client.post(
        f"{API}/shares",
        headers=superadmin_headers,
        json={
            "title": "x",
            "share_date": school.today.isoformat(),
            "content_ids": [content["id"]],
            "audiences": [{"kind": "student", "student_id": 999999}],
        },
    )
    assert unknown.status_code == 422
    assert "audiences.0.student_id" in unknown.json()["error"]["details"]
    created = await share(
        client,
        superadmin_headers,
        school,
        [content["id"]],
        [{"kind": "class_section", "class_section_id": school.cs.id}],
    )
    assert created["state"] == "active"
    assert created["description"] == "<p>Read <a>this</a></p>"
    assert created["audiences"][0]["label"] == school.cs.label
    assert created["public_link_active"] is False

    lister = await headers_for("content_share:view")
    listed = await client.get(f"{API}/shares", headers=lister, params={"state": "active"})
    assert created["id"] in [s["id"] for s in listed.json()["items"]]
    file_id = content["id"]
    shared_file = await client.get(
        f"{API}/shares/{created['id']}/contents/{file_id}/download", headers=lister
    )
    assert shared_file.content == PDF_BYTES
    in_use = await client.delete(f"{API}/contents/{content['id']}", headers=superadmin_headers)
    assert in_use.status_code == 409

    # Public link: random token, stored hashed, expiring, revocable.
    past = await client.post(
        f"{API}/shares/{created['id']}/public-link",
        headers=superadmin_headers,
        json={"expires_at": (datetime.now(UTC) - timedelta(hours=1)).isoformat()},
    )
    assert past.status_code == 422
    expires = datetime.now(UTC) + timedelta(days=7)
    link = await client.post(
        f"{API}/shares/{created['id']}/public-link",
        headers=superadmin_headers,
        json={"expires_at": expires.isoformat()},
    )
    assert link.status_code == 201, link.text
    token = link.json()["token"]
    assert link.json()["url"].endswith(f"/share/{token}")
    row = (
        await db.execute(select(DownloadShare).where(DownloadShare.id == created["id"]))
    ).scalar_one()
    assert row.public_token_hash == hash_token(token)
    assert token not in (row.public_token_hash or "")
    opened = await client.get(f"{PUBLIC}/{token}")
    assert opened.status_code == 200
    assert [c["id"] for c in opened.json()["contents"]] == [content["id"]]
    public_file = await client.get(f"{PUBLIC}/{token}/contents/{content['id']}/download")
    assert public_file.content == PDF_BYTES
    not_in_share = await client.get(f"{PUBLIC}/{token}/contents/{other['id']}/download")
    assert not_in_share.status_code == 404
    assert (await client.get(f"{PUBLIC}/not-a-token")).status_code == 404
    # A forged id-based token (the legacy bug) never works; neither does another share's id.
    assert (await client.get(f"{PUBLIC}/{created['id']}")).status_code == 404

    regenerated = await client.post(
        f"{API}/shares/{created['id']}/public-link",
        headers=superadmin_headers,
        json={"expires_at": expires.isoformat()},
    )
    assert (await client.get(f"{PUBLIC}/{token}")).status_code == 404
    new_token = regenerated.json()["token"]
    assert (await client.get(f"{PUBLIC}/{new_token}")).status_code == 200
    row.public_expires_at = datetime.now(UTC) - timedelta(minutes=1)
    await db.flush()
    assert (await client.get(f"{PUBLIC}/{new_token}")).status_code == 404
    row.public_expires_at = expires
    row.share_date = school.in_year(5) if school.in_year(5) > school.today else row.share_date
    await db.flush()
    if row.share_date > school.today:
        assert (await client.get(f"{PUBLIC}/{new_token}")).status_code == 404  # not started yet
    row.share_date = school.today
    await db.flush()
    revoke = await client.delete(
        f"{API}/shares/{created['id']}/public-link", headers=superadmin_headers
    )
    assert revoke.status_code == 204
    assert (await client.get(f"{PUBLIC}/{new_token}")).status_code == 404
    denied = await client.post(
        f"{API}/shares/{created['id']}/public-link",
        headers=lister,
        json={"expires_at": expires.isoformat()},
    )
    assert denied.status_code == 403

    deleter = await headers_for("content_share:delete")
    assert (
        await client.delete(f"{API}/shares/{created['id']}", headers=deleter)
    ).status_code == 204
    assert (await client.get(f"{API}/shares/{created['id']}", headers=lister)).status_code == 404
    assert (
        await client.delete(f"{API}/contents/{content['id']}", headers=superadmin_headers)
    ).status_code == 204


async def test_portal_visibility(
    client: httpx.AsyncClient, db: AsyncSession, school: School, superadmin_headers: dict
) -> None:
    type_id = await content_type(client, superadmin_headers)
    content = await file_content(client, superadmin_headers, type_id)
    class_share = await share(
        client,
        superadmin_headers,
        school,
        [content["id"]],
        [{"kind": "class_section", "class_section_id": school.cs.id}],
        title="Class",
    )
    parents_share = await share(
        client,
        superadmin_headers,
        school,
        [content["id"]],
        [{"kind": "all_parents"}],
        title="Parents",
    )
    student_share = await share(
        client,
        superadmin_headers,
        school,
        [content["id"]],
        [{"kind": "student", "student_id": school.kid.id}],
        title="Ann only",
    )
    later = school.in_year(10)
    if later > school.today:
        await share(
            client, superadmin_headers, school, [content["id"]], [{"kind": "all_students"}],
            title="Later", share_date=later.isoformat(), valid_until=later.isoformat(),
        )  # fmt: skip
    base = f"/api/v1/portal/students/{school.kid.id}/downloads"
    pupil = await client.get(base, headers=school.pupil)
    assert pupil.status_code == 200, pupil.text
    assert {s["title"] for s in pupil.json()["items"]} == {"Class", "Ann only"}
    parent = await client.get(base, headers=school.parent)
    assert {s["title"] for s in parent.json()["items"]} == {"Class", "Parents", "Ann only"}
    stranger = await client.get(
        f"/api/v1/portal/students/{school.stranger.id}/downloads", headers=school.stranger_pupil
    )
    assert stranger.json()["items"] == []
    assert (await client.get(base, headers=school.stranger_pupil)).status_code == 404
    file = await client.get(
        f"{base}/{student_share['id']}/contents/{content['id']}/download", headers=school.parent
    )
    assert file.content == PDF_BYTES
    # Parent-only share is not downloadable by the student login; a classmate cannot open
    # the share made for Ann.
    assert (
        await client.get(
            f"{base}/{parents_share['id']}/contents/{content['id']}/download", headers=school.pupil
        )
    ).status_code == 404
    classmate = await client.get(
        f"/api/v1/portal/students/{school.classmate.id}/downloads/{student_share['id']}/contents/{content['id']}/download",
        headers=school.classmate_pupil,
    )
    assert classmate.status_code == 404
    ok = await client.get(
        f"/api/v1/portal/students/{school.classmate.id}/downloads/{class_share['id']}/contents/{content['id']}/download",
        headers=school.classmate_pupil,
    )
    assert ok.status_code == 200
    await set_portal(db, "student", download_center=False)
    off = await client.get(base, headers=school.pupil)
    assert off.status_code == 403
    assert error_code(off) == "feature_disabled"


async def test_shared_with_me(
    client: httpx.AsyncClient, school: School, superadmin_headers: dict, factory: Factory
) -> None:
    role = await factory.role(["homework:view"], name="Teachers X")
    teacher = auth_headers(await factory.user(role=role))
    outsider = auth_headers(await factory.user(permissions=["homework:view"]))
    type_id = await content_type(client, superadmin_headers)
    content = await file_content(client, superadmin_headers, type_id)
    created = await share(
        client, superadmin_headers, school, [content["id"]], [{"kind": "role", "role_id": role.id}]
    )
    mine = await client.get(f"{API}/shared-with-me", headers=teacher)
    assert [s["id"] for s in mine.json()["items"]] == [created["id"]]
    assert (await client.get(f"{API}/shared-with-me", headers=outsider)).json()["items"] == []
    download = await client.get(
        f"{API}/shared-with-me/{created['id']}/contents/{content['id']}/download", headers=teacher
    )
    assert download.content == PDF_BYTES
    assert (
        await client.get(
            f"{API}/shared-with-me/{created['id']}/contents/{content['id']}/download",
            headers=outsider,
        )
    ).status_code == 404
    assert (await client.get(f"{API}/shared-with-me", headers=school.pupil)).status_code == 403
    roles = await client.get(f"{API}/audience-options/roles", headers=superadmin_headers)
    assert role.id in [r["id"] for r in roles.json()]
    students = await client.get(
        f"{API}/audience-options/students",
        headers=superadmin_headers,
        params={"class_section_id": school.cs.id, "q": "Ann"},
    )
    assert [s["id"] for s in students.json()["items"]] == [school.kid.id]
    assert students.json()["items"][0]["class_section_label"] == school.cs.label


async def test_videos(
    client: httpx.AsyncClient, db: AsyncSession, school: School, headers_for: Any
) -> None:
    editor = await headers_for(
        "video_tutorial:view", "video_tutorial:add", "video_tutorial:edit", "video_tutorial:delete"
    )
    viewer = await headers_for("video_tutorial:view")
    bad = await client.post(
        f"{API}/videos",
        headers=editor,
        json={
            "title": "x",
            "video_url": "https://evil.example/v",
            "class_section_ids": [school.cs.id],
        },
    )
    assert bad.status_code == 422
    assert error_code(bad) == "unsupported_video_url"
    unknown_cs = await client.post(
        f"{API}/videos",
        headers=editor,
        json={
            "title": "x",
            "video_url": "https://youtu.be/dQw4w9WgXcQ",
            "class_section_ids": [999999],
        },
    )
    assert unknown_cs.status_code == 422
    no_cs = await client.post(
        f"{API}/videos",
        headers=editor,
        json={"title": "x", "video_url": "https://youtu.be/dQw4w9WgXcQ", "class_section_ids": []},
    )
    assert no_cs.status_code == 422
    created = await client.post(
        f"{API}/videos",
        headers=editor,
        json={
            "title": "Fractions",
            "video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=x",
            "description": "<b>Watch</b><script>x</script>",
            "class_section_ids": [school.cs.id],
        },
    )
    assert created.status_code == 201, created.text
    video = created.json()
    assert (video["provider"], video["video_url"], video["description"]) == (
        "youtube",
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "<b>Watch</b>",
    )
    assert video["embed_url"] == "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ"
    denied = await client.post(
        f"{API}/videos",
        headers=viewer,
        json={
            "title": "x",
            "video_url": "https://youtu.be/dQw4w9WgXcQ",
            "class_section_ids": [school.cs.id],
        },
    )
    assert denied.status_code == 403
    filtered = await client.get(
        f"{API}/videos", headers=viewer, params={"class_section_id": school.other_cs.id}
    )
    assert filtered.json()["items"] == []
    updated = await client.patch(
        f"{API}/videos/{video['id']}",
        headers=editor,
        json={
            "video_url": "https://vimeo.com/76979871",
            "class_section_ids": [school.cs.id, school.other_cs.id],
        },
    )
    assert updated.json()["provider"] == "vimeo"
    assert len(updated.json()["class_sections"]) == 2

    portal = await client.get(
        f"/api/v1/portal/students/{school.kid.id}/videos", headers=school.parent
    )
    assert [v["id"] for v in portal.json()["items"]] == [video["id"]]
    assert portal.json()["items"][0]["embed_url"] == "https://player.vimeo.com/video/76979871"
    assert (
        await client.get(
            f"/api/v1/portal/students/{school.kid.id}/videos", headers=school.stranger_pupil
        )
    ).status_code == 404
    assert (await client.delete(f"{API}/videos/{video['id']}", headers=viewer)).status_code == 403
    assert (await client.delete(f"{API}/videos/{video['id']}", headers=editor)).status_code == 204
    assert (await client.get(f"{API}/videos/{video['id']}", headers=viewer)).status_code == 404
