from __future__ import annotations

from datetime import timedelta

import httpx
from sqlalchemy import select

from app.core.db import utcnow
from app.modules.communications import service
from app.modules.communications.models import MessageLog, ScheduledMessage, ScheduleStatus
from app.workers.queue import InlineQueue
from tests.factories import Factory

BASE = "/api/v1/communications"


def _message(**overrides):
    body = {
        "channels": ["email"],
        "subject": "Sports day",
        "email_body": "<p>Dear {{ recipient_name }}, see you!</p><script>x()</script>",
        "audience": {"all_guardians": True},
    }
    body.update(overrides)
    return body


async def test_compose_to_class_sends_now(
    client: httpx.AsyncClient, headers_for, make_family, email_outbox, sms_outbox,
    superadmin_headers,
):  # fmt: skip
    family = await make_family()
    other = await make_family(student_email="other@example.com", guardian_email=None)
    headers = await headers_for("email:view", "email:add", "sms:add")
    response = await client.post(
        f"{BASE}/messages",
        json=_message(
            channels=["email", "sms"],
            sms_body="Sports day tomorrow - {{ school_name }}",
            audience={
                "class_section_ids": [family.class_section.id],
                "class_targets": ["students", "guardians"],
            },
        ),
        headers=headers,
    )
    assert response.status_code == 202, response.text
    result = response.json()
    assert result["recipient_count"] == 2
    assert result["queued"] == 4
    assert sorted(m.to[0] for m in email_outbox) == ["kid@example.com", "parent@example.com"]
    assert "other@example.com" not in {m.to[0] for m in email_outbox}
    assert all("<script>" not in (m.html_body or "") for m in email_outbox)
    guardian_mail = next(m for m in email_outbox if m.to == ["parent@example.com"])
    assert guardian_mail.text_body == f"Dear {family.guardian.display_name}, see you!"
    assert {m.to for m in sms_outbox} == {"+15550001", "+15550002"}
    assert other.student.id  # not in the audience

    logs = await client.get(
        f"{BASE}/logs", params={"batch_id": result["batch_id"]},
        headers=await headers_for("email_sms_log:view"),
    )  # fmt: skip
    assert logs.json()["total"] == 4
    audit = await client.get(
        "/api/v1/audit-logs", headers=superadmin_headers,
        params={"entity_type": "message", "entity_id": result["batch_id"]},
    )  # fmt: skip
    assert audit.json()["total"] == 1


async def test_compose_permissions_per_channel(client: httpx.AsyncClient, headers_for):
    email_only = await headers_for("email:view", "email:add")
    response = await client.post(
        f"{BASE}/messages",
        json=_message(channels=["email", "sms"], sms_body="hi"),
        headers=email_only,
    )
    assert response.status_code == 403
    assert response.json()["error"]["details"] == {"required": "sms:add"}
    viewer = await headers_for("email:view")
    assert (await client.post(f"{BASE}/messages", json=_message(),
                              headers=viewer)).status_code == 403  # fmt: skip


async def test_compose_validation(client: httpx.AsyncClient, headers_for, make_family):
    headers = await headers_for("email:add", "sms:add")
    missing_body = await client.post(f"{BASE}/messages", json=_message(email_body=""),
                                     headers=headers)  # fmt: skip
    assert missing_body.status_code == 422
    empty_audience = await client.post(f"{BASE}/messages", json=_message(audience={}),
                                       headers=headers)  # fmt: skip
    assert empty_audience.status_code == 422
    bad_var = await client.post(
        f"{BASE}/messages", json=_message(email_body="{{ password }}"), headers=headers
    )
    assert bad_var.json()["error"]["code"] == "unknown_template_variables"
    nobody = await client.post(
        f"{BASE}/messages", json=_message(audience={"role_ids": [999999]}), headers=headers
    )
    assert nobody.status_code == 422
    assert nobody.json()["error"]["code"] == "no_recipients"
    naive = await client.post(
        f"{BASE}/messages", json=_message(send_at="2030-01-01T10:00:00"), headers=headers
    )
    assert naive.status_code == 422


async def test_compose_to_roles_and_individuals(
    client: httpx.AsyncClient, headers_for, factory: Factory, make_family, email_outbox
):
    role = await factory.role(name="Coaches")
    coach = await factory.user(role=role, staff=await factory.staff(email="coach@example.com"))
    family = await make_family()
    headers = await headers_for("email:add")
    response = await client.post(
        f"{BASE}/messages",
        json=_message(
            audience={
                "role_ids": [role.id],
                "individuals": [
                    {"type": "staff", "id": coach.staff_id},  # duplicate of the role member
                    {"type": "guardian", "id": family.guardian.id},
                ],
            }
        ),
        headers=headers,
    )
    assert response.status_code == 202, response.text
    assert response.json()["recipient_count"] == 2
    assert sorted(m.to[0] for m in email_outbox) == ["coach@example.com", "parent@example.com"]


async def test_audience_helpers(
    client: httpx.AsyncClient, headers_for, make_family, factory: Factory
):
    family = await make_family(first_name="Zebedee")
    headers = await headers_for("sms:view")
    sections = await client.get(f"{BASE}/audience/class-sections", headers=headers)
    assert family.class_section.id in {s["id"] for s in sections.json()}
    roles = await client.get(f"{BASE}/audience/roles", headers=headers)
    assert roles.status_code == 200
    assert roles.json()
    found = await client.get(f"{BASE}/audience/search", params={"q": "zebed"}, headers=headers)
    assert [(r["type"], r["id"]) for r in found.json()] == [("student", family.student.id)]
    short = await client.get(f"{BASE}/audience/search", params={"q": "z"}, headers=headers)
    assert short.status_code == 422
    preview = await client.post(
        f"{BASE}/audience/preview",
        json={"audience": {"class_section_ids": [family.class_section.id]}},
        headers=headers,
    )
    assert preview.json()["total"] == 2
    assert preview.json()["with_phone"] == 2
    denied = await client.get(f"{BASE}/audience/roles", headers=await headers_for())
    assert denied.status_code == 403


async def test_schedule_dispatch_is_idempotent_and_resolves_at_send_time(
    client: httpx.AsyncClient, headers_for, db, make_family, email_outbox
):
    family = await make_family()
    headers = await headers_for("email:add", "schedule_email_sms_log:view")
    send_at = (utcnow() + timedelta(hours=2)).isoformat()
    response = await client.post(
        f"{BASE}/messages", json=_message(send_at=send_at), headers=headers
    )
    assert response.status_code == 202, response.text
    scheduled_id = response.json()["scheduled_message_id"]
    assert scheduled_id
    assert email_outbox == []

    listing = await client.get(f"{BASE}/scheduled", params={"status": "scheduled"},
                               headers=headers)  # fmt: skip
    assert [m["id"] for m in listing.json()["items"]] == [scheduled_id]

    # not due yet
    assert await service.dispatch_due_messages(db, InlineQueue()) == 0
    # the guardian changes their email after the message was scheduled
    family.guardian.guardian_email = "new-parent@example.com"
    await db.flush()

    later = utcnow() + timedelta(hours=3)
    assert await service.dispatch_due_messages(db, InlineQueue(), now=later) == 1
    assert await service.dispatch_due_messages(db, InlineQueue(), now=later) == 0
    assert [m.to for m in email_outbox] == [["new-parent@example.com"]]
    message = await db.get(ScheduledMessage, scheduled_id)
    assert message.status is ScheduleStatus.SENT
    assert message.recipient_count == 1
    logs = (
        await db.execute(select(MessageLog).where(MessageLog.scheduled_message_id == scheduled_id))
    ).scalars()
    assert len(list(logs)) == 1


async def test_edit_and_cancel_scheduled(
    client: httpx.AsyncClient, headers_for, db, make_family, superadmin_headers
):
    await make_family()
    sender = await headers_for("email:add")
    send_at = (utcnow() + timedelta(days=1)).isoformat()
    created = await client.post(f"{BASE}/messages", json=_message(send_at=send_at),
                                headers=sender)  # fmt: skip
    sid = created.json()["scheduled_message_id"]
    viewer = await headers_for("schedule_email_sms_log:view")
    assert (await client.post(f"{BASE}/scheduled/{sid}/cancel",
                              headers=viewer)).status_code == 403  # fmt: skip

    editor = await headers_for(
        "schedule_email_sms_log:view", "schedule_email_sms_log:edit", "email:add"
    )
    patched = await client.patch(
        f"{BASE}/scheduled/{sid}",
        json={"subject": "Sports day moved", "email_body": "<p>New date<script></script></p>"},
        headers=editor,
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["email_body"] == "<p>New date</p>"
    past = await client.patch(
        f"{BASE}/scheduled/{sid}", json={"send_at": "2001-01-01T00:00:00+00:00"}, headers=editor
    )
    assert past.status_code == 422

    cancelled = await client.post(f"{BASE}/scheduled/{sid}/cancel", headers=editor)
    assert cancelled.json()["status"] == "cancelled"
    again = await client.post(f"{BASE}/scheduled/{sid}/cancel", headers=editor)
    assert again.status_code == 409
    assert (
        await service.dispatch_due_messages(db, InlineQueue(), now=utcnow() + timedelta(days=2))
        == 0
    )
    audit = await client.get(
        "/api/v1/audit-logs", headers=superadmin_headers,
        params={"entity_type": "scheduled_message", "entity_id": str(sid)},
    )  # fmt: skip
    assert {e["action"] for e in audit.json()["items"]} == {"update", "cancel"}
    assert (await client.get(f"{BASE}/scheduled/999999", headers=editor)).status_code == 404


class _Boom:
    async def send(self, message: object) -> None:
        raise RuntimeError("SMTP down")


async def test_logs_filters_and_resend_failed(
    client: httpx.AsyncClient, headers_for, make_family, monkeypatch, email_outbox
):
    from app.modules.communications import notify as notify_module

    await make_family()
    sender = await headers_for("email:add", "email_sms_log:view")
    monkeypatch.setattr(notify_module, "get_email_sender", lambda: _Boom())
    sent = await client.post(f"{BASE}/messages", json=_message(), headers=sender)
    batch = sent.json()["batch_id"]
    failed = await client.get(
        f"{BASE}/logs", params={"batch_id": batch, "status": "failed"}, headers=sender
    )
    items = failed.json()["items"]
    assert len(items) == 1
    assert items[0]["error"] == "SMTP down"
    log_id = items[0]["id"]
    detail = await client.get(f"{BASE}/logs/{log_id}", headers=sender)
    assert detail.json()["html_body"]

    monkeypatch.undo()
    resent = await client.post(f"{BASE}/logs/resend", json={"log_ids": [log_id]}, headers=sender)
    assert resent.json() == {"requeued": 1, "ignored": 0}
    assert (await client.get(f"{BASE}/logs/{log_id}", headers=sender)).json()["status"] == "sent"
    again = await client.post(f"{BASE}/logs/resend", json={"log_ids": [log_id]}, headers=sender)
    assert again.json() == {"requeued": 0, "ignored": 1}
    assert len(email_outbox) == 1

    by_channel = await client.get(f"{BASE}/logs", params={"channel": "sms"}, headers=sender)
    assert by_channel.json()["total"] == 0
    bad = await client.get(f"{BASE}/logs", params={"status": "weird"}, headers=sender)
    assert bad.status_code == 422
    denied = await client.get(f"{BASE}/logs", headers=await headers_for("email:add"))
    assert denied.status_code == 403
    sms_only = await headers_for("sms:add")
    forbidden = await client.post(f"{BASE}/logs/resend", json={"log_ids": [log_id]},
                                  headers=sms_only)  # fmt: skip
    assert forbidden.status_code == 200
    assert forbidden.json()["ignored"] == 1


async def test_login_credentials_send_reset_link(
    client: httpx.AsyncClient, headers_for, factory: Factory, email_outbox, superadmin_headers
):
    target = await factory.user(staff=await factory.staff(email="new@example.com"))
    headers = await headers_for("login_credentials_send:view", "login_credentials_send:add")
    users = await client.get(f"{BASE}/login-credentials/users", params={"q": target.username},
                             headers=headers)  # fmt: skip
    assert users.json()["items"][0]["email"] == "new@example.com"
    response = await client.post(
        f"{BASE}/login-credentials",
        json={"user_ids": [target.id], "channels": ["email"]},
        headers=headers,
    )
    assert response.status_code == 202, response.text
    assert response.json()["queued"] == 1
    (mail,) = email_outbox
    assert target.username in mail.text_body
    assert "Passw0rd" not in mail.text_body
    token = mail.text_body.split("token=")[1].split()[0]
    reset = await client.post(
        "/api/v1/auth/password/reset", json={"token": token, "new_password": "Brand-New-Pass-9"}
    )
    assert reset.status_code == 200, reset.text

    root = await factory.user(superadmin=True, email="root2@example.com")
    denied = await client.post(
        f"{BASE}/login-credentials", json={"user_ids": [root.id], "channels": ["email"]},
        headers=headers,
    )  # fmt: skip
    assert denied.status_code == 403
    no_perm = await client.post(
        f"{BASE}/login-credentials", json={"user_ids": [target.id], "channels": ["email"]},
        headers=await headers_for("login_credentials_send:view"),
    )  # fmt: skip
    assert no_perm.status_code == 403
    missing = await client.post(
        f"{BASE}/login-credentials", json={"user_ids": [987654], "channels": ["email"]},
        headers=headers,
    )  # fmt: skip
    assert missing.status_code == 404
    audit = await client.get(
        "/api/v1/audit-logs", headers=superadmin_headers,
        params={"entity_type": "user", "entity_id": str(target.id)},
    )  # fmt: skip
    assert "send_login_credentials" in {e["action"] for e in audit.json()["items"]}
