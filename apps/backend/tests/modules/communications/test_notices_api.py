from __future__ import annotations

from datetime import timedelta

import httpx
from sqlalchemy import select

from app.core.db import utcnow
from app.modules.communications.models import Notification
from app.modules.settings.models import SchoolSettings
from tests.factories import Factory, auth_headers

NOTICES = "/api/v1/notices"
PORTAL = "/api/v1/portal/notices"
PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00"
    b"\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00"
    b"\x00\x00IEND\xaeB`\x82"
)


def _today():
    return utcnow().date()


def _notice(**overrides):
    body = {
        "title": "Sports day",
        "body_html": "<p>Bring <strong>shoes</strong></p>",
        "audience_all_staff": True,
        "publish_date": _today().isoformat(),
    }
    body.update(overrides)
    return body


async def test_crud_sanitises_and_audits(
    client: httpx.AsyncClient, headers_for, superadmin_headers
):
    headers = await headers_for(
        "notice_board:view", "notice_board:add", "notice_board:edit", "notice_board:delete"
    )
    created = await client.post(
        NOTICES,
        json=_notice(
            body_html='<p onclick="steal()">Hi</p><script>alert(document.cookie)</script>'
            '<a href="javascript:alert(1)">link</a><img src=x onerror=alert(1)>'
        ),
        headers=headers,
    )
    assert created.status_code == 201, created.text
    notice = created.json()
    assert notice["body_html"] == '<p>Hi</p><a>link</a><img src="x">'
    assert notice["state"] == "active"
    assert notice["read_count"] == 0
    nid = notice["id"]

    listing = await client.get(NOTICES, params={"q": "sports", "state": "active"}, headers=headers)
    assert [n["id"] for n in listing.json()["items"]] == [nid]
    patched = await client.patch(
        f"{NOTICES}/{nid}", json={"title": "Sports day 2", "body_html": "<p>ok</p>"},
        headers=headers,
    )  # fmt: skip
    assert patched.json()["title"] == "Sports day 2"
    assert (await client.delete(f"{NOTICES}/{nid}", headers=headers)).status_code == 204
    assert (await client.get(f"{NOTICES}/{nid}", headers=headers)).status_code == 404
    audit = await client.get(
        "/api/v1/audit-logs", headers=superadmin_headers,
        params={"entity_type": "notice", "entity_id": str(nid)},
    )  # fmt: skip
    assert {e["action"] for e in audit.json()["items"]} == {"create", "update", "delete"}


async def test_validation_and_permissions(client: httpx.AsyncClient, headers_for):
    headers = await headers_for("notice_board:add")
    no_audience = await client.post(
        NOTICES, json=_notice(audience_all_staff=False), headers=headers
    )
    assert no_audience.status_code == 422
    bad_dates = await client.post(
        NOTICES,
        json=_notice(expiry_date=(_today() - timedelta(days=1)).isoformat()),
        headers=headers,
    )
    assert bad_dates.status_code == 422
    only_script = await client.post(
        NOTICES, json=_notice(body_html="<script>x</script>"), headers=headers
    )
    assert only_script.status_code == 422
    bad_role = await client.post(NOTICES, json=_notice(audience_role_ids=[999999]),
                                 headers=headers)  # fmt: skip
    assert bad_role.status_code == 422
    viewer = await headers_for("notice_board:view")
    assert (await client.post(NOTICES, json=_notice(), headers=viewer)).status_code == 403
    assert (await client.get(NOTICES, headers=await headers_for())).status_code == 403


async def test_staff_feed_filters_by_role_and_dates(
    client: httpx.AsyncClient, headers_for, factory: Factory
):
    admin = await headers_for("notice_board:add")
    teachers = await factory.role(name="Teachers X")
    teacher = await factory.user(role=teachers)
    other = await factory.user(role=await factory.role(name="Drivers X"))
    today = _today()
    for payload in (
        _notice(title="For teachers", audience_all_staff=False, audience_role_ids=[teachers.id]),
        _notice(title="For everyone"),
        _notice(title="Parents only", audience_all_staff=False, audience_parents=True),
        _notice(title="Tomorrow", publish_date=(today + timedelta(days=1)).isoformat()),
        _notice(
            title="Old",
            publish_date=(today - timedelta(days=10)).isoformat(),
            expiry_date=(today - timedelta(days=1)).isoformat(),
        ),
    ):
        assert (await client.post(NOTICES, json=payload, headers=admin)).status_code == 201

    teacher_feed = await client.get(f"{NOTICES}/feed", headers=auth_headers(teacher))
    assert {n["title"] for n in teacher_feed.json()["items"]} == {"For teachers", "For everyone"}
    other_feed = await client.get(f"{NOTICES}/feed", headers=auth_headers(other))
    assert {n["title"] for n in other_feed.json()["items"]} == {"For everyone"}

    hidden = next(n for n in teacher_feed.json()["items"] if n["title"] == "For teachers")
    assert (await client.get(f"{NOTICES}/feed/{hidden['id']}",
                             headers=auth_headers(other))).status_code == 404  # fmt: skip
    read = await client.post(f"{NOTICES}/feed/{hidden['id']}/read", headers=auth_headers(teacher))
    assert read.json()["is_read"] is True
    again = await client.post(f"{NOTICES}/feed/{hidden['id']}/read", headers=auth_headers(teacher))
    assert again.status_code == 200
    manage = await client.get(f"{NOTICES}/{hidden['id']}",
                              headers=await headers_for("notice_board:view"))  # fmt: skip
    assert manage.json()["read_count"] == 1

    upcoming = await client.get(NOTICES, params={"state": "upcoming"},
                                headers=await headers_for("notice_board:view"))  # fmt: skip
    assert [n["title"] for n in upcoming.json()["items"]] == ["Tomorrow"]


async def test_portal_feed_audience_and_toggle(
    client: httpx.AsyncClient, headers_for, make_family, db
):
    family = await make_family()
    admin = await headers_for("notice_board:add")
    for payload in (
        _notice(title="Students", audience_all_staff=False, audience_students=True),
        _notice(title="Parents", audience_all_staff=False, audience_parents=True),
        _notice(title="Staff"),
    ):
        assert (await client.post(NOTICES, json=payload, headers=admin)).status_code == 201

    student_feed = await client.get(PORTAL, headers=auth_headers(family.student_user))
    assert [n["title"] for n in student_feed.json()["items"]] == ["Students"]
    parent_feed = await client.get(PORTAL, headers=auth_headers(family.parent_user))
    assert [n["title"] for n in parent_feed.json()["items"]] == ["Parents"]
    parents_notice = parent_feed.json()["items"][0]["id"]
    # a student cannot open the parents-only notice
    as_student = auth_headers(family.student_user)
    blocked = await client.get(f"{PORTAL}/{parents_notice}", headers=as_student)
    assert blocked.status_code == 404
    ok = await client.post(f"{PORTAL}/{parents_notice}/read",
                           headers=auth_headers(family.parent_user))  # fmt: skip
    assert ok.json()["is_read"] is True
    # staff cannot use the portal endpoint
    staff = await client.get(PORTAL, headers=admin)
    assert staff.status_code == 403

    settings = (await db.execute(select(SchoolSettings))).scalar_one()
    settings.student_portal = {**(settings.student_portal or {}), "notice_board": False}
    await db.flush()
    disabled = await client.get(PORTAL, headers=auth_headers(family.student_user))
    assert disabled.status_code == 403
    assert disabled.json()["error"]["code"] == "feature_disabled"


async def test_attachments(client: httpx.AsyncClient, headers_for, make_family):
    family = await make_family()
    admin = await headers_for("notice_board:add", "notice_board:view")
    upload = await client.post(
        f"{NOTICES}/attachments", files={"file": ("plan.png", PNG, "image/png")}, headers=admin
    )
    assert upload.status_code == 201, upload.text
    file_id = upload.json()["id"]
    created = await client.post(
        NOTICES,
        json=_notice(audience_students=True, attachment_file_ids=[file_id]),
        headers=admin,
    )
    attachment = created.json()["attachments"][0]
    assert attachment["name"] == "plan.png"
    assert "/files/signed/" in attachment["url"]
    feed = await client.get(PORTAL, headers=auth_headers(family.student_user))
    url = feed.json()["items"][0]["attachments"][0]["url"]
    download = await client.get(url.removeprefix("http://testserver"))
    assert download.status_code == 200

    missing = await client.post(NOTICES, json=_notice(attachment_file_ids=[999999]),
                                headers=admin)  # fmt: skip
    assert missing.status_code == 422
    no_perm = await client.post(
        f"{NOTICES}/attachments", files={"file": ("a.png", PNG, "image/png")},
        headers=await headers_for("notice_board:view"),
    )  # fmt: skip
    assert no_perm.status_code == 403


async def test_publish_notification_goes_to_audience(
    client: httpx.AsyncClient, headers_for, make_family, factory: Factory, db
):
    family = await make_family()
    teacher = await factory.user(role=await factory.role(name="Teachers Y"))
    admin = await headers_for("notice_board:add", "notice_board:edit")
    created = await client.post(
        NOTICES,
        json=_notice(
            title="Exam week", audience_all_staff=False, audience_parents=True,
            send_notification=True,
        ),
        headers=admin,
    )  # fmt: skip
    assert created.json()["notified_at"] is not None
    rows = list((await db.execute(select(Notification))).scalars())
    assert {(n.user_id, n.title) for n in rows} == {
        (family.parent_user.id, "New notice: Exam week")
    }
    assert teacher.id not in {n.user_id for n in rows}
    # editing does not notify twice
    await client.patch(f"{NOTICES}/{created.json()['id']}", json={"title": "Exam week!"},
                       headers=admin)  # fmt: skip
    assert len(list((await db.execute(select(Notification))).scalars())) == 1


async def test_future_notice_is_notified_by_the_dispatcher(
    client: httpx.AsyncClient, headers_for, make_family, db, job_session, monkeypatch
):
    from app.modules.communications import jobs, notices

    family = await make_family()
    admin = await headers_for("notice_board:add")
    tomorrow = _today() + timedelta(days=1)
    created = await client.post(
        NOTICES,
        json=_notice(audience_all_staff=False, audience_students=True, send_notification=True,
                     publish_date=tomorrow.isoformat()),
        headers=admin,
    )  # fmt: skip
    assert created.json()["notified_at"] is None
    await jobs.dispatch_scheduled_messages({})
    assert list((await db.execute(select(Notification))).scalars()) == []
    monkeypatch.setattr(notices, "today", lambda: tomorrow)
    await jobs.dispatch_scheduled_messages({})
    rows = list((await db.execute(select(Notification))).scalars())
    assert [n.user_id for n in rows] == [family.student_user.id]
