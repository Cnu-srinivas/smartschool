"""Chat: who may chat with whom, participant checks on every read/write, messages, unread
counts, polling updates, groups, settings, attachments and toggles."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.settings.models import SchoolSettings
from app.modules.users.models import User, UserType
from tests.core.test_storage import PDF_BYTES
from tests.factories import Factory, auth_headers

API = "/api/v1/chat"
PORTAL = "/api/v1/portal/chat"


def code(response: httpx.Response) -> str:
    return str(response.json()["error"]["code"])


@dataclass
class People:
    alice: User
    bob: User
    carol: User
    no_chat: User
    pupil: User
    pupil2: User
    parent: User
    admin: User

    def h(self, user: User) -> dict[str, str]:
        return auth_headers(user)


@pytest.fixture
async def people(factory: Factory) -> People:
    staff_role = await factory.role(["chat:view"], name="Chat staff")
    alice = await factory.user(role=staff_role, staff=await factory.staff(first_name="Alice"))
    bob = await factory.user(role=staff_role, staff=await factory.staff(first_name="Bob"))
    carol = await factory.user(role=staff_role, staff=await factory.staff(first_name="Carol"))
    no_chat = await factory.user(permissions=["student:view"])
    kid = await factory.student(first_name="Kid")
    kid2 = await factory.student(first_name="Other")
    await factory.enrollment(kid)
    family = await factory.guardian(children=[kid], guardian_name="Pat Parent")
    return People(
        alice=alice,
        bob=bob,
        carol=carol,
        no_chat=no_chat,
        pupil=await factory.user(user_type=UserType.STUDENT, student=kid),
        pupil2=await factory.user(user_type=UserType.STUDENT, student=kid2),
        parent=await factory.user(user_type=UserType.PARENT, guardian=family),
        admin=await factory.user(superadmin=True),
    )


async def open_direct(
    client: httpx.AsyncClient, base: str, me: User, other: User
) -> httpx.Response:
    return await client.post(
        f"{base}/conversations", json={"user_id": other.id}, headers=auth_headers(me)
    )


async def send(
    client: httpx.AsyncClient, base: str, me: User, conversation_id: int, body: str
) -> httpx.Response:
    return await client.post(
        f"{base}/conversations/{conversation_id}/messages",
        json={"body": body},
        headers=auth_headers(me),
    )


async def test_staff_direct_conversation_flow(client: httpx.AsyncClient, people: People) -> None:
    response = await open_direct(client, API, people.alice, people.bob)
    assert response.status_code == 201, response.text
    conv = response.json()
    assert conv["kind"] == "direct"
    assert conv["title"].startswith("Bob")
    again = await open_direct(client, API, people.bob, people.alice)
    assert again.status_code == 200
    assert again.json()["id"] == conv["id"]  # one thread per pair

    first = await send(client, API, people.alice, conv["id"], "Hello <b>Bob</b>")
    assert first.status_code == 201
    assert first.json()["body"] == "Hello <b>Bob</b>"  # stored as typed; the UI escapes it
    assert first.json()["is_mine"] is True
    assert first.json()["sender"]["name"].startswith("Alice")
    await send(client, API, people.alice, conv["id"], "Are you there?")

    unread = await client.get(f"{API}/unread-count", headers=people.h(people.bob))
    assert unread.json() == {"total": 2, "conversations": 1}
    listed = await client.get(f"{API}/conversations", headers=people.h(people.bob))
    item = listed.json()["items"][0]
    assert item["unread_count"] == 2
    assert item["last_message"]["body"] == "Are you there?"
    assert item["can_send"] is True

    messages = await client.get(
        f"{API}/conversations/{conv['id']}/messages", headers=people.h(people.bob)
    )
    assert [m["body"] for m in messages.json()["items"]] == ["Hello <b>Bob</b>", "Are you there?"]
    assert messages.json()["items"][0]["is_mine"] is False
    newer = await client.get(
        f"{API}/conversations/{conv['id']}/messages",
        params={"after_id": first.json()["id"]},
        headers=people.h(people.bob),
    )
    assert [m["body"] for m in newer.json()["items"]] == ["Are you there?"]

    read = await client.post(
        f"{API}/conversations/{conv['id']}/read", json={}, headers=people.h(people.bob)
    )
    assert read.json()["unread_count"] == 0
    assert (await client.get(f"{API}/unread-count", headers=people.h(people.bob))).json()[
        "total"
    ] == 0
    # The sender's own messages never count as unread for them.
    assert (await client.get(f"{API}/unread-count", headers=people.h(people.alice))).json()[
        "total"
    ] == 0


async def test_participant_check_on_every_read_and_write(
    client: httpx.AsyncClient, people: People
) -> None:
    conv = (await open_direct(client, API, people.alice, people.bob)).json()
    await send(client, API, people.alice, conv["id"], "secret")
    carol = people.h(people.carol)
    for method, path, body in (
        ("get", f"{API}/conversations/{conv['id']}", None),
        ("get", f"{API}/conversations/{conv['id']}/messages", None),
        ("post", f"{API}/conversations/{conv['id']}/messages", {"body": "intrude"}),
        ("post", f"{API}/conversations/{conv['id']}/read", {}),
    ):
        response = await client.request(method, path, json=body, headers=carol)
        assert response.status_code == 404, (method, path)
    # Portal users cannot reach staff threads through the portal API either.
    response = await client.get(
        f"{PORTAL}/conversations/{conv['id']}/messages", headers=people.h(people.pupil)
    )
    assert response.status_code == 404
    assert (await client.get(f"{API}/conversations", headers=carol)).json()["total"] == 0


async def test_permissions_and_roles(client: httpx.AsyncClient, people: People) -> None:
    response = await client.get(f"{API}/conversations", headers=people.h(people.no_chat))
    assert response.status_code == 403
    assert code(response) == "permission_denied"
    # Staff without chat:view are not contacts and cannot be messaged.
    response = await open_direct(client, API, people.alice, people.no_chat)
    assert response.status_code == 403
    assert code(response) == "chat_not_allowed"
    contacts = await client.get(f"{API}/contacts", headers=people.h(people.alice))
    ids = {p["user_id"] for p in contacts.json()["items"]}
    assert {people.bob.id, people.carol.id, people.admin.id} <= ids
    assert people.no_chat.id not in ids
    assert people.alice.id not in ids
    # Portal users use the portal API; staff get 403 there.
    assert (
        await client.get(f"{API}/conversations", headers=people.h(people.pupil))
    ).status_code == 403
    assert (
        await client.get(f"{PORTAL}/conversations", headers=people.h(people.alice))
    ).status_code == 403
    assert (await client.get(f"{API}/conversations")).status_code == 401
    # Unknown user.
    response = await client.post(
        f"{API}/conversations", json={"user_id": 999999}, headers=people.h(people.alice)
    )
    assert response.status_code == 404


async def test_validation(client: httpx.AsyncClient, people: People) -> None:
    conv = (await open_direct(client, API, people.alice, people.bob)).json()
    url = f"{API}/conversations/{conv['id']}/messages"
    for body in ({"body": "   "}, {"body": "x" * 4001}, {"body": "x", "extra": 1}, {}):
        response = await client.post(url, json=body, headers=people.h(people.alice))
        assert response.status_code == 422, body
        assert code(response) == "validation_error"
    response = await client.post(
        url, json={"body": "x", "attachment_file_id": 999999}, headers=people.h(people.alice)
    )
    assert response.status_code == 422
    response = await client.post(
        f"{API}/conversations", json={"user_id": people.alice.id}, headers=people.h(people.alice)
    )
    assert response.status_code == 403  # not with yourself


async def test_staff_student_and_parent_rules(client: httpx.AsyncClient, people: People) -> None:
    # staff <-> student is on by default, staff <-> parent off.
    response = await open_direct(client, API, people.alice, people.pupil)
    assert response.status_code == 201
    student_conv = response.json()
    response = await open_direct(client, API, people.alice, people.parent)
    assert response.status_code == 403
    assert code(response) == "chat_not_allowed"
    # Student <-> student is never allowed.
    response = await open_direct(client, PORTAL, people.pupil, people.pupil2)
    assert response.status_code == 403
    # The student replies in the portal.
    reply = await send(client, PORTAL, people.pupil, student_conv["id"], "Hi miss")
    assert reply.status_code == 201
    portal_list = await client.get(f"{PORTAL}/conversations", headers=people.h(people.pupil))
    assert portal_list.json()["items"][0]["title"].startswith("Alice")

    # Enable parents.
    admin = people.h(people.admin)
    response = await client.put(
        f"{API}/settings", json={"staff_parent_enabled": True}, headers=admin
    )
    assert response.status_code == 200
    assert response.json()["staff_parent_enabled"] is True
    response = await open_direct(client, API, people.alice, people.parent)
    assert response.status_code == 201
    parent_conv = response.json()
    assert any(
        p["kind"] == "parent" and p["name"] == "Pat Parent" for p in parent_conv["participants"]
    )

    # Switching students off: the thread stays readable but becomes read-only.
    await client.put(f"{API}/settings", json={"staff_student_enabled": False}, headers=admin)
    thread = await client.get(
        f"{API}/conversations/{student_conv['id']}", headers=people.h(people.alice)
    )
    assert thread.status_code == 200
    assert thread.json()["can_send"] is False
    response = await send(client, API, people.alice, student_conv["id"], "still there?")
    assert response.status_code == 403
    assert code(response) == "chat_not_allowed"
    response = await client.get(
        f"{API}/conversations/{student_conv['id']}/messages", headers=people.h(people.alice)
    )
    assert response.status_code == 200
    contacts = await client.get(
        f"{API}/contacts", params={"kind": "student"}, headers=people.h(people.alice)
    )
    assert contacts.json()["total"] == 0


async def test_portal_start_and_contacts(client: httpx.AsyncClient, people: People) -> None:
    contacts = await client.get(f"{PORTAL}/contacts", headers=people.h(people.pupil))
    assert people.alice.id in {p["user_id"] for p in contacts.json()["items"]}
    other_kind = await client.get(
        f"{PORTAL}/contacts", params={"kind": "student"}, headers=people.h(people.pupil)
    )
    assert other_kind.json()["total"] == 0
    response = await open_direct(client, PORTAL, people.pupil, people.alice)
    assert response.status_code == 201
    await client.put(
        f"{API}/settings", json={"portal_can_start": False}, headers=people.h(people.admin)
    )
    response = await open_direct(client, PORTAL, people.pupil, people.bob)
    assert response.status_code == 403
    assert code(response) == "chat_not_allowed"
    settings = await client.get(f"{PORTAL}/settings", headers=people.h(people.pupil))
    assert settings.json()["portal_can_start"] is False


async def test_settings_permissions_and_audit(client: httpx.AsyncClient, people: People) -> None:
    response = await client.put(
        f"{API}/settings", json={"staff_parent_enabled": True}, headers=people.h(people.alice)
    )
    assert response.status_code == 403
    response = await client.put(
        f"{API}/settings", json={"staff_parent_enabled": None}, headers=people.h(people.admin)
    )
    assert response.status_code == 422
    read = await client.get(f"{API}/settings", headers=people.h(people.alice))
    assert read.json()["poll_interval_seconds"] == 5
    await client.put(
        f"{API}/settings", json={"staff_parent_enabled": True}, headers=people.h(people.admin)
    )
    logs = await client.get(
        "/api/v1/audit-logs",
        params={"entity_type": "chat_settings"},
        headers=people.h(people.admin),
    )
    assert logs.json()["total"] >= 1


async def test_groups(client: httpx.AsyncClient, people: People) -> None:
    response = await client.post(
        f"{API}/groups",
        json={"title": "Grade 8 teachers", "user_ids": [people.bob.id, people.carol.id]},
        headers=people.h(people.alice),
    )
    assert response.status_code == 201, response.text
    group = response.json()
    assert group["kind"] == "group"
    assert len(group["participants"]) == 3
    await send(client, API, people.bob, group["id"], "Meeting at 3")
    for user in (people.alice, people.carol):
        unread = await client.get(f"{API}/unread-count", headers=people.h(user))
        assert unread.json()["total"] == 1
    # Members must be allowed pairs; portal users cannot create groups.
    response = await client.post(
        f"{API}/groups",
        json={"title": "Bad", "user_ids": [people.no_chat.id]},
        headers=people.h(people.alice),
    )
    assert response.status_code == 422
    assert code(response) == "chat_not_allowed"
    response = await client.post(
        f"{API}/groups",
        json={"title": "Me", "user_ids": [people.alice.id]},
        headers=people.h(people.alice),
    )
    assert response.status_code == 422
    response = await client.post(
        f"{PORTAL}/groups",
        json={"title": "x", "user_ids": [people.alice.id]},
        headers=people.h(people.pupil),
    )
    assert response.status_code in (404, 405)


async def test_updates_cursor(client: httpx.AsyncClient, people: People) -> None:
    conv = (await open_direct(client, API, people.alice, people.bob)).json()
    bob = people.h(people.bob)
    first = await client.get(f"{API}/updates", headers=bob)
    cursor = first.json()["cursor"]
    assert first.json()["unread_total"] == 0
    idle = await client.get(f"{API}/updates", params={"since": cursor}, headers=bob)
    assert idle.json()["conversations"] == []
    assert idle.json()["cursor"] == cursor
    message = (await send(client, API, people.alice, conv["id"], "ping")).json()
    changed = await client.get(f"{API}/updates", params={"since": cursor}, headers=bob)
    body = changed.json()
    assert body["cursor"] == message["id"]
    assert body["unread_total"] == 1
    assert [c["id"] for c in body["conversations"]] == [conv["id"]]
    # Carol, not a participant, never sees it in her updates.
    carol = await client.get(
        f"{API}/updates", params={"since": cursor}, headers=people.h(people.carol)
    )
    assert carol.json()["conversations"] == []


async def test_attachments(client: httpx.AsyncClient, people: People) -> None:
    conv = (await open_direct(client, API, people.alice, people.bob)).json()
    response = await client.post(
        f"{API}/attachments",
        files={"file": ("plan.pdf", PDF_BYTES, "application/pdf")},
        headers=people.h(people.alice),
    )
    assert response.status_code == 201, response.text
    file_id = response.json()["file_id"]
    bad = await client.post(
        f"{API}/attachments",
        files={"file": ("x.html", b"<html></html>")},
        headers=people.h(people.alice),
    )
    assert bad.status_code == 422
    assert code(bad) == "file_rejected"
    # Bob cannot send Alice's upload.
    response = await client.post(
        f"{API}/conversations/{conv['id']}/messages",
        json={"attachment_file_id": file_id},
        headers=people.h(people.bob),
    )
    assert response.status_code == 422
    response = await client.post(
        f"{API}/conversations/{conv['id']}/messages",
        json={"attachment_file_id": file_id},
        headers=people.h(people.alice),
    )
    assert response.status_code == 201
    assert response.json()["attachment"]["original_name"] == "plan.pdf"
    assert response.json()["attachment"]["url"]


async def _set(db: AsyncSession, **values: Any) -> None:
    row = (await db.execute(select(SchoolSettings))).scalar_one()
    for key, value in values.items():
        setattr(row, key, {**(getattr(row, key) or {}), **value})
    await db.flush()


async def test_toggles(client: httpx.AsyncClient, people: People, db: AsyncSession) -> None:
    await _set(db, student_portal={"chat": False})
    response = await client.get(f"{PORTAL}/conversations", headers=people.h(people.pupil))
    assert response.status_code == 403
    assert code(response) == "feature_disabled"
    response = await open_direct(client, API, people.alice, people.pupil)
    assert response.status_code == 403  # the student's panel has chat off
    await _set(db, modules={"chat": False})
    response = await client.get(f"{API}/conversations", headers=people.h(people.alice))
    assert response.status_code == 403
    assert code(response) == "module_disabled"


async def test_message_history_paging(client: httpx.AsyncClient, people: People) -> None:
    conv = (await open_direct(client, API, people.alice, people.bob)).json()
    ids = [
        (await send(client, API, people.alice, conv["id"], f"m{i}")).json()["id"] for i in range(5)
    ]
    url = f"{API}/conversations/{conv['id']}/messages"
    latest = await client.get(url, params={"limit": 2}, headers=people.h(people.bob))
    assert [m["body"] for m in latest.json()["items"]] == ["m3", "m4"]
    assert latest.json()["total"] == 5
    older = await client.get(
        url, params={"limit": 2, "before_id": ids[3]}, headers=people.h(people.bob)
    )
    assert [m["body"] for m in older.json()["items"]] == ["m1", "m2"]
    logs = await client.get(
        "/api/v1/audit-logs",
        params={"entity_type": "chat_message", "entity_id": str(ids[0])},
        headers=people.h(people.admin),
    )
    assert logs.json()["items"][0]["action"] == "send"
