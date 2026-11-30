"""Portal calendar: ownership, class-section events/holidays, feature toggle, own to-dos."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.academic_years.models import AcademicYear
from app.modules.core_academics.models import ClassSection
from app.modules.core_students.models import Student
from app.modules.users.models import UserType
from tests.factories import Factory, auth_headers
from tests.modules.calendar.conftest import (
    API,
    code,
    create_entry,
    holiday_type_id,
    in_year,
    set_flags,
)

PORTAL = "/api/v1/portal"


@dataclass
class Family:
    year: AcademicYear
    cs: ClassSection
    other_cs: ClassSection
    kid: Student
    stranger: Student
    parent: dict[str, str]
    pupil: dict[str, str]


@pytest.fixture
async def family(factory: Factory) -> Family:
    year = await factory.current_academic_year()
    cs = await factory.class_section("Grade 6", "A")
    other_cs = await factory.class_section("Grade 8", "B")
    kid = await factory.student(first_name="Ann")
    stranger = await factory.student(first_name="Cy")
    await factory.enrollment(kid, year=year, class_section=cs)
    await factory.enrollment(stranger, year=year, class_section=other_cs)
    guardian = await factory.guardian(children=[kid])
    parent = auth_headers(await factory.user(user_type=UserType.PARENT, guardian=guardian))
    pupil = auth_headers(await factory.user(user_type=UserType.STUDENT, student=kid))
    return Family(year, cs, other_cs, kid, stranger, parent, pupil)


async def test_portal_feed_shows_class_events_and_holidays(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], family: Family
) -> None:
    day = in_year(family.year.start_date, 30)
    holiday = await holiday_type_id(client, superadmin_headers, "Holiday")
    school_wide = await create_entry(
        client,
        superadmin_headers,
        holiday_type_id=holiday,
        title="Holiday",
        start_date=day.isoformat(),
    )
    mine = await create_entry(
        client,
        superadmin_headers,
        holiday_type_id=holiday,
        title="Grade 6 off",
        start_date=day.isoformat(),
        audience="class_sections",
        class_section_ids=[family.cs.id],
    )
    theirs = await create_entry(
        client,
        superadmin_headers,
        holiday_type_id=holiday,
        title="Grade 8 off",
        start_date=day.isoformat(),
        audience="class_sections",
        class_section_ids=[family.other_cs.id],
    )

    async def event(**body: object) -> int:
        res = await client.post(
            f"{API}/events",
            json={"title": "E", "start_date": day.isoformat(), **body},
            headers=superadmin_headers,
        )
        assert res.status_code == 201, res.text
        return int(res.json()["id"])

    public = await event(audience="public")
    students = await event(audience="students")
    staff_only = await event(audience="staff")
    private = await event()
    my_class = await event(audience="class_sections", class_section_ids=[family.cs.id])
    other_class = await event(audience="class_sections", class_section_ids=[family.other_cs.id])

    params = {"start": day.isoformat(), "end": (day + timedelta(days=1)).isoformat()}
    for headers in (family.parent, family.pupil):
        res = await client.get(
            f"{PORTAL}/students/{family.kid.id}/calendar", params=params, headers=headers
        )
        assert res.status_code == 200, res.text
        seen = {(i["kind"], i["id"]) for i in res.json()["items"]}
        assert {("event", public), ("event", students), ("event", my_class)} <= seen
        assert not {("event", staff_only), ("event", private), ("event", other_class)} & seen
        assert {("holiday", school_wide["id"]), ("holiday", mine["id"])} <= seen
        assert ("holiday", theirs["id"]) not in seen
        assert all(not i["can_edit"] for i in res.json()["items"] if i["kind"] != "todo")


async def test_portal_ownership_and_feature_toggle(
    client: httpx.AsyncClient, family: Family, db: AsyncSession
) -> None:
    day = in_year(family.year.start_date, 3)
    params = {"start": day.isoformat(), "end": day.isoformat()}
    other = await client.get(
        f"{PORTAL}/students/{family.stranger.id}/calendar", params=params, headers=family.parent
    )
    assert other.status_code == 404
    other = await client.get(
        f"{PORTAL}/students/{family.stranger.id}/calendar", params=params, headers=family.pupil
    )
    assert other.status_code == 404

    await set_flags(db, parent={"calendar_to_do_list": False})
    off = await client.get(
        f"{PORTAL}/students/{family.kid.id}/calendar", params=params, headers=family.parent
    )
    assert off.status_code == 403
    assert code(off) == "feature_disabled"
    todos = await client.get(f"{PORTAL}/calendar/todos", headers=family.parent)
    assert todos.status_code == 403
    # The student panel is unaffected.
    on = await client.get(
        f"{PORTAL}/students/{family.kid.id}/calendar", params=params, headers=family.pupil
    )
    assert on.status_code == 200

    await set_flags(db, modules={"calendar_to_do_list": False})
    off = await client.get(
        f"{PORTAL}/students/{family.kid.id}/calendar", params=params, headers=family.pupil
    )
    assert off.status_code == 403


async def test_portal_todos_belong_to_the_signed_in_user(
    client: httpx.AsyncClient, family: Family, superadmin_headers: dict[str, str]
) -> None:
    day = in_year(family.year.start_date, 4)
    res = await client.post(
        f"{PORTAL}/calendar/todos",
        json={"title": "Science fair poster", "due_date": day.isoformat()},
        headers=family.pupil,
    )
    assert res.status_code == 201, res.text
    todo = res.json()

    # The parent (another account) cannot see or change the student's to-do.
    assert (await client.get(f"{PORTAL}/calendar/todos", headers=family.parent)).json()[
        "total"
    ] == 0
    denied = await client.patch(
        f"{PORTAL}/calendar/todos/{todo['id']}", json={"is_done": True}, headers=family.parent
    )
    assert denied.status_code == 404
    # Staff endpoints do not reach portal to-dos either.
    staff = await client.patch(
        f"{API}/todos/{todo['id']}", json={"is_done": True}, headers=superadmin_headers
    )
    assert staff.status_code == 404
    # Staff cannot use the portal endpoints.
    assert (
        await client.get(f"{PORTAL}/calendar/todos", headers=superadmin_headers)
    ).status_code == 403

    feed = await client.get(
        f"{PORTAL}/students/{family.kid.id}/calendar",
        params={"start": day.isoformat(), "end": day.isoformat()},
        headers=family.pupil,
    )
    assert ("todo", todo["id"]) in {(i["kind"], i["id"]) for i in feed.json()["items"]}

    res = await client.patch(
        f"{PORTAL}/calendar/todos/{todo['id']}", json={"is_done": True}, headers=family.pupil
    )
    assert res.json()["is_done"] is True
    invalid = await client.post(
        f"{PORTAL}/calendar/todos", json={"title": "x"}, headers=family.pupil
    )
    assert invalid.status_code == 422
    res = await client.delete(f"{PORTAL}/calendar/todos/{todo['id']}", headers=family.pupil)
    assert res.status_code == 204
