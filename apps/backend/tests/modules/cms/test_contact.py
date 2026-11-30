"""Public contact form (stored, notified, rate-limited, honeypot) and the admin inbox."""

from __future__ import annotations

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.email import EmailMessage
from app.modules.cms.models import CmsContactMessage
from tests.modules.cms.conftest import API, CmsFactory, audit_actions, error_code

CONTACT = f"{API}/public/cms/contact"
INBOX = f"{API}/cms/contact-messages"
OFFICE = "office@greenvalley.example.com"


def _message(**overrides: object) -> dict[str, object]:
    body: dict[str, object] = {
        "name": "Jamie <b>Doe</b>",
        "email": "jamie@example.com",
        "phone": "+1 555 0100",
        "subject": "Admissions <script>alert(1)</script>",
        "message": "Hello\n<a href='https://phish.example.com'>click</a>",
    }
    body.update(overrides)
    return body


async def _count(db: AsyncSession) -> int:
    return int(await db.scalar(select(func.count()).select_from(CmsContactMessage)) or 0)


async def test_contact_message_is_stored_and_emailed_escaped(
    client: httpx.AsyncClient,
    db: AsyncSession,
    cms: CmsFactory,
    email_outbox: list[EmailMessage],
    superadmin_headers: dict[str, str],
) -> None:
    await cms.enable_site(contact_email=OFFICE)
    res = await client.post(CONTACT, json=_message(), headers={"User-Agent": "pytest-agent"})
    assert res.status_code == 202, res.text
    assert res.json()["message"]

    inbox = await client.get(INBOX, headers=superadmin_headers)
    items = inbox.json()["items"]
    assert len(items) == 1
    stored = items[0]
    assert stored["status"] == "new"
    assert stored["ip_address"] == "203.0.113.10"
    assert stored["subject"] == "Admissions <script>alert(1)</script>"  # stored as text
    assert stored["notified_at"] is not None

    assert len(email_outbox) == 1
    mail = email_outbox[0]
    assert mail.to == [OFFICE]
    assert "<script>" not in (mail.html_body or "")
    assert "&lt;script&gt;" in (mail.html_body or "")
    assert "<a href" not in (mail.html_body or "")
    assert "<b>Doe</b>" not in (mail.html_body or "")
    assert "jamie@example.com" in (mail.html_body or "")
    assert mail.subject.startswith("Website message: Admissions")
    assert "submit" in await audit_actions(
        client, superadmin_headers, "cms_contact_message", stored["id"]
    )


async def test_honeypot_and_validation(
    client: httpx.AsyncClient, db: AsyncSession, cms: CmsFactory, email_outbox: list[EmailMessage]
) -> None:
    await cms.enable_site(contact_email=OFFICE)
    bot = await client.post(CONTACT, json=_message(website="https://spam.example.com"))
    assert bot.status_code == 202
    assert await _count(db) == 0
    assert email_outbox == []

    for body in (
        _message(email="not-an-email"),
        _message(message="x" * 5001),
        _message(name=""),
        _message(phone="call me maybe"),
        _message(email_title="Injected subject"),
    ):
        res = await client.post(CONTACT, json=body)
        assert res.status_code == 422, body
        assert error_code(res) == "validation_error"


async def test_contact_is_rate_limited_per_ip(
    client: httpx.AsyncClient, db: AsyncSession, cms: CmsFactory
) -> None:
    await cms.enable_site()
    for _ in range(5):
        assert (await client.post(CONTACT, json=_message())).status_code == 202
    limited = await client.post(CONTACT, json=_message())
    assert limited.status_code == 429
    assert error_code(limited) == "rate_limited"
    assert "retry-after" in limited.headers
    assert await _count(db) == 5


async def test_without_a_recipient_the_message_is_only_stored(
    client: httpx.AsyncClient, db: AsyncSession, cms: CmsFactory, email_outbox: list[EmailMessage]
) -> None:
    await cms.enable_site(contact_email=None)
    res = await client.post(CONTACT, json=_message())
    assert res.status_code == 202
    assert await _count(db) == 1


async def test_inbox_review(
    client: httpx.AsyncClient, cms: CmsFactory, headers_for, superadmin_headers: dict[str, str]
) -> None:
    await cms.enable_site()
    await client.post(CONTACT, json=_message(subject="First"))
    await client.post(CONTACT, json=_message(subject="Second", email="sam@example.com"))
    viewer = await headers_for("front_cms_setting:view")
    listing = await client.get(INBOX, headers=viewer, params={"q": "sam@"})
    assert [m["subject"] for m in listing.json()["items"]] == ["Second"]
    message_id = listing.json()["items"][0]["id"]
    assert (await client.get(f"{INBOX}/{message_id}", headers=viewer)).status_code == 200

    denied = await client.patch(f"{INBOX}/{message_id}", json={"status": "read"}, headers=viewer)
    assert denied.status_code == 403
    assert (await client.delete(f"{INBOX}/{message_id}", headers=viewer)).status_code == 403
    assert (await client.get(INBOX, headers=await headers_for("cms_page:view"))).status_code == 403

    editor = await headers_for("front_cms_setting:edit")
    read = await client.patch(f"{INBOX}/{message_id}", json={"status": "read"}, headers=editor)
    assert read.json()["status"] == "read"
    bad = await client.patch(f"{INBOX}/{message_id}", json={"status": "spam"}, headers=editor)
    assert bad.status_code == 422
    unread = await client.get(INBOX, headers=viewer, params={"status": "new"})
    assert [m["subject"] for m in unread.json()["items"]] == ["First"]
    assert (await client.delete(f"{INBOX}/{message_id}", headers=editor)).status_code == 204
    assert (await client.get(f"{INBOX}/{message_id}", headers=viewer)).status_code == 404
    actions = await audit_actions(client, superadmin_headers, "cms_contact_message", message_id)
    assert {"submit", "update", "delete"} <= set(actions)
