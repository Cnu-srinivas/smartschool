"""Calendar events (audience visibility, creator-only changes), to-dos and the staff feed."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import date, timedelta
from typing import Any

import httpx

from tests.factories import Factory, auth_headers
from tests.modules.calendar.conftest import API, code, create_entry, holiday_type_id, in_year

Headers = Callable[..., Awaitable[dict[str, str]]]
TODAY = date.today()
CAL = ("calendar_todo:view", "calendar_todo:add", "calendar_todo:edit", "calendar_todo:delete")


async def make_event(
    client: httpx.AsyncClient, headers: dict[str, str], **fields: Any
) -> dict[str, Any]:
    body: dict[str, Any] = {"title": "Staff meeting", "start_date": TODAY.isoformat()}
    body.update(fields)
    res = await client.post(f"{API}/events", json=body, headers=headers)
    assert res.status_code == 201, res.text
    return dict(res.json())


async def test_event_visibility_by_audience(client: httpx.AsyncClient, factory: Factory) -> None:
    teachers = await factory.role(CAL, name="Teachers (cal)")
    clerks = await factory.role(CAL, name="Clerks (cal)")
    author = auth_headers(await factory.user(role=teachers))
    teacher = auth_headers(await factory.user(role=teachers))
    clerk = auth_headers(await factory.user(role=clerks))
    root = auth_headers(await factory.user(superadmin=True))
    cs = await factory.class_section()

    private = await make_event(client, author, title="My dentist")
    public = await make_event(client, author, title="Sports day", audience="public")
    for_teachers = await make_event(
        client, author, title="Teachers only", audience="roles", role_ids=[teachers.id]
    )
    for_class = await make_event(
        client,
        author,
        title="Class trip",
        audience="class_sections",
        class_section_ids=[cs.id],
        start_time="09:00",
        end_time="13:00",
    )
    assert for_teachers["roles"] == [{"id": teachers.id, "name": "Teachers (cal)"}]
    assert for_class["class_sections"][0]["id"] == cs.id
    assert private["is_mine"] is True
    assert private["can_edit"] is True

    async def visible(headers: dict[str, str]) -> set[int]:
        res = await client.get(f"{API}/events", headers=headers, params={"size": 200})
        assert res.status_code == 200, res.text
        return {e["id"] for e in res.json()["items"]}

    ids = {e["id"] for e in (private, public, for_teachers, for_class)}
    assert await visible(author) >= ids
    teacher_sees = await visible(teacher)
    assert {public["id"], for_teachers["id"], for_class["id"]} <= teacher_sees
    assert private["id"] not in teacher_sees
    clerk_sees = await visible(clerk)
    assert for_teachers["id"] not in clerk_sees
    assert public["id"] in clerk_sees
    root_sees = await visible(root)
    assert for_teachers["id"] in root_sees
    assert private["id"] not in root_sees

    hidden = await client.get(f"{API}/events/{private['id']}", headers=teacher)
    assert hidden.status_code == 404
    shown = await client.get(f"{API}/events/{public['id']}", headers=teacher)
    assert shown.json()["is_mine"] is False
    assert shown.json()["can_edit"] is False


async def test_only_the_creator_changes_an_event(
    client: httpx.AsyncClient, headers_for: Headers, superadmin_headers: dict[str, str]
) -> None:
    author = await headers_for(*CAL)
    other = await headers_for(*CAL)
    event = await make_event(client, author, audience="staff")

    denied = await client.patch(
        f"{API}/events/{event['id']}", json={"title": "Hijacked"}, headers=other
    )
    assert denied.status_code == 403
    assert (await client.delete(f"{API}/events/{event['id']}", headers=other)).status_code == 403

    res = await client.patch(
        f"{API}/events/{event['id']}",
        json={"title": "Moved meeting", "end_date": (TODAY + timedelta(days=1)).isoformat()},
        headers=author,
    )
    assert res.status_code == 200, res.text
    assert res.json()["title"] == "Moved meeting"

    # Switching to a role audience needs roles; to public drops them again.
    bad = await client.patch(
        f"{API}/events/{event['id']}", json={"audience": "roles"}, headers=author
    )
    assert bad.status_code == 422
    # Superadmins can manage anyone's event.
    res = await client.patch(
        f"{API}/events/{event['id']}", json={"audience": "public"}, headers=superadmin_headers
    )
    assert res.status_code == 200
    res = await client.delete(f"{API}/events/{event['id']}", headers=author)
    assert res.status_code == 204
    assert (await client.get(f"{API}/events/{event['id']}", headers=author)).status_code == 404


async def test_event_validation_and_permissions(
    client: httpx.AsyncClient, headers_for: Headers
) -> None:
    viewer = await headers_for("calendar_todo:view")
    adder = await headers_for("calendar_todo:view", "calendar_todo:add")
    denied = await client.post(
        f"{API}/events", json={"title": "x", "start_date": TODAY.isoformat()}, headers=viewer
    )
    assert denied.status_code == 403
    assert (await client.get(f"{API}/events", headers=await headers_for())).status_code == 403

    cases: list[dict[str, Any]] = [
        {"title": "x", "start_date": TODAY.isoformat(), "start_time": "10:00"},
        {
            "title": "x",
            "start_date": TODAY.isoformat(),
            "start_time": "10:00",
            "end_time": "09:00",
        },
        {
            "title": "x",
            "start_date": TODAY.isoformat(),
            "end_date": (TODAY - timedelta(days=1)).isoformat(),
        },
        {"title": "x", "start_date": TODAY.isoformat(), "audience": "class_sections"},
        {"title": "x", "start_date": TODAY.isoformat(), "role_ids": [1]},
        {"title": "x", "start_date": TODAY.isoformat(), "color": "blue"},
    ]
    for body in cases:
        res = await client.post(f"{API}/events", json=body, headers=adder)
        assert res.status_code == 422, body
        assert code(res) == "validation_error"
    unknown_role = await client.post(
        f"{API}/events",
        json={
            "title": "x",
            "start_date": TODAY.isoformat(),
            "audience": "roles",
            "role_ids": [987654],
        },
        headers=adder,
    )
    assert unknown_role.status_code == 422
    assert unknown_role.json()["error"]["details"][0]["loc"] == ["body", "role_ids"]


async def test_todos_are_private_to_their_owner(
    client: httpx.AsyncClient, headers_for: Headers
) -> None:
    owner = await headers_for(*CAL)
    other = await headers_for(*CAL)
    res = await client.post(
        f"{API}/todos",
        json={"title": "Mark papers", "due_date": (TODAY - timedelta(days=1)).isoformat()},
        headers=owner,
    )
    assert res.status_code == 201, res.text
    todo = res.json()
    assert todo["is_overdue"] is True
    assert todo["done_at"] is None

    assert (await client.get(f"{API}/todos", headers=other)).json()["total"] == 0
    hijack = await client.patch(f"{API}/todos/{todo['id']}", json={"is_done": True}, headers=other)
    assert hijack.status_code == 404
    assert (await client.delete(f"{API}/todos/{todo['id']}", headers=other)).status_code == 404

    res = await client.patch(f"{API}/todos/{todo['id']}", json={"is_done": True}, headers=owner)
    assert res.json()["is_done"] is True
    assert res.json()["done_at"] is not None
    assert res.json()["is_overdue"] is False
    open_items = await client.get(f"{API}/todos", params={"status": "open"}, headers=owner)
    assert open_items.json()["total"] == 0
    done = await client.get(f"{API}/todos", params={"status": "done"}, headers=owner)
    assert done.json()["total"] == 1

    invalid = await client.post(f"{API}/todos", json={"title": ""}, headers=owner)
    assert invalid.status_code == 422
    viewer = await headers_for("calendar_todo:view")
    denied = await client.post(
        f"{API}/todos", json={"title": "x", "due_date": TODAY.isoformat()}, headers=viewer
    )
    assert denied.status_code == 403
    assert (await client.delete(f"{API}/todos/{todo['id']}", headers=owner)).status_code == 204


async def test_staff_feed_merges_events_holidays_and_todos(
    client: httpx.AsyncClient, headers_for: Headers, factory: Factory
) -> None:
    year = await factory.current_academic_year()
    headers = await headers_for(*CAL, "annual_calendar:view", "annual_calendar:add")
    day = in_year(year.start_date, 15)
    holiday = await holiday_type_id(client, headers, "Holiday")
    entry = await create_entry(
        client, headers, holiday_type_id=holiday, title="Founders day", start_date=day.isoformat()
    )
    event = await make_event(client, headers, title="PTA", start_date=day.isoformat())
    res = await client.post(
        f"{API}/todos", json={"title": "Prepare hall", "due_date": day.isoformat()}, headers=headers
    )
    todo = res.json()
    outside = await make_event(
        client, headers, title="Later", start_date=(day + timedelta(days=40)).isoformat()
    )

    feed = await client.get(
        f"{API}/feed",
        params={
            "start": (day - timedelta(days=3)).isoformat(),
            "end": (day + timedelta(days=3)).isoformat(),
        },
        headers=headers,
    )
    assert feed.status_code == 200, feed.text
    items = {(i["kind"], i["id"]): i for i in feed.json()["items"]}
    assert ("holiday", entry["id"]) in items
    assert items[("holiday", entry["id"])]["counts_as_holiday"] is True
    assert items[("event", event["id"])]["can_edit"] is True
    assert items[("todo", todo["id"])]["is_done"] is False
    assert ("event", outside["id"]) not in items

    too_long = await client.get(
        f"{API}/feed",
        params={"start": day.isoformat(), "end": (day + timedelta(days=200)).isoformat()},
        headers=headers,
    )
    assert too_long.status_code == 422
    assert code(too_long) == "invalid_range"
    assert (
        await client.get(
            f"{API}/feed",
            params={"start": day.isoformat(), "end": day.isoformat()},
            headers=await headers_for("annual_calendar:view"),
        )
    ).status_code == 403


async def test_option_pickers(
    client: httpx.AsyncClient, headers_for: Headers, factory: Factory
) -> None:
    cs = await factory.class_section("Grade 12", "Z")
    role = await factory.role(name="Librarians (cal)")
    headers = await headers_for("calendar_todo:view")
    res = await client.get(
        f"{API}/options/class-sections", params={"q": "Grade 12"}, headers=headers
    )
    assert [c["id"] for c in res.json()["items"]] == [cs.id]
    res = await client.get(f"{API}/options/roles", params={"q": "Librarians"}, headers=headers)
    assert [r["id"] for r in res.json()["items"]] == [role.id]
    denied = await client.get(
        f"{API}/options/roles", headers=await headers_for("annual_calendar:view")
    )
    assert denied.status_code == 403
