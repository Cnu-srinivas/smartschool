from __future__ import annotations

from datetime import date

import httpx
from sqlalchemy import select

from app.modules.communications.jobs import birthday_wishes
from app.modules.communications.models import Notification, NotificationEventSetting
from app.workers.queue import InlineQueue
from tests.factories import Factory, auth_headers

BASE = "/api/v1/notifications"


async def test_inbox_list_count_and_mark_read(client: httpx.AsyncClient, factory: Factory, db):
    me = await factory.user()
    other = await factory.user()
    db.add_all(
        [
            Notification(user_id=me.id, title="One", body="b1", link="/admin"),
            Notification(user_id=me.id, title="Two"),
            Notification(user_id=other.id, title="Not mine"),
        ]
    )
    await db.flush()
    headers = auth_headers(me)
    listing = await client.get(BASE, headers=headers)
    assert listing.status_code == 200
    items = listing.json()["items"]
    assert {n["title"] for n in items} == {"One", "Two"}
    assert (await client.get(f"{BASE}/unread-count", headers=headers)).json() == {"count": 2}

    first = items[0]["id"]
    marked = await client.post(f"{BASE}/{first}/read", headers=headers)
    assert marked.json()["read_at"] is not None
    unread = await client.get(BASE, params={"unread_only": True}, headers=headers)
    assert len(unread.json()["items"]) == 1
    assert (await client.post(f"{BASE}/read-all", headers=headers)).json() == {"updated": 1}
    assert (await client.get(f"{BASE}/unread-count", headers=headers)).json() == {"count": 0}

    theirs = await client.get(BASE, headers=auth_headers(other))
    other_id = theirs.json()["items"][0]["id"]
    assert (await client.post(f"{BASE}/{other_id}/read", headers=headers)).status_code == 404
    assert (await client.get(BASE)).status_code == 401


async def test_portal_users_have_an_inbox(client: httpx.AsyncClient, make_family, db):
    family = await make_family()
    db.add(Notification(user_id=family.parent_user.id, title="Hello parent"))
    await db.flush()
    response = await client.get(BASE, headers=auth_headers(family.parent_user))
    assert [n["title"] for n in response.json()["items"]] == ["Hello parent"]


async def test_birthday_wishes_once_per_day(db, factory: Factory, make_family, email_outbox):
    today = date(2026, 9, 29)
    db.add(
        NotificationEventSetting(
            event_key="birthday",
            email_enabled=True,
            sms_enabled=False,
            in_app_enabled=True,
            send_to_student=True,
            send_to_guardian=False,
            send_to_staff=True,
        )
    )
    family = await make_family(date_of_birth=date(2015, 9, 29), first_name="Birdie")
    await make_family(date_of_birth=date(2015, 9, 30), student_email="nope@example.com")
    staff = await factory.staff(date_of_birth=date(1980, 9, 29), email="st@example.com")
    await db.flush()
    sent = await birthday_wishes(db, InlineQueue(), today)
    assert sent == 3  # 2 emails + 1 in-app (the staff member has no login)
    assert sorted(m.to[0] for m in email_outbox) == ["kid@example.com", "st@example.com"]
    assert any(m.subject == "Happy birthday, Birdie!" for m in email_outbox)
    again = await birthday_wishes(db, InlineQueue(), today)
    assert again == 0
    assert len(email_outbox) == 2
    stmt = select(Notification).where(Notification.user_id == family.student_user.id)
    assert [n.title for n in (await db.execute(stmt)).scalars()] == ["Happy birthday, Birdie!"]
    assert staff.email == "st@example.com"
