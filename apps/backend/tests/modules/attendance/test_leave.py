from __future__ import annotations

from datetime import timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.attendance.models import AttendanceSource, StudentAttendance
from app.modules.settings.models import SchoolSettings
from app.modules.users.models import UserType
from tests.factories import Factory, auth_headers
from tests.modules.attendance.conftest import SHEET, Roster, today, type_ids, working_day

STAFF = "/api/v1/attendance/leave-requests"


def portal(student_id: int) -> str:
    return f"/api/v1/portal/students/{student_id}/leave-requests"


async def _leave_rows(db: AsyncSession, leave_id: int) -> list[StudentAttendance]:
    stmt = select(StudentAttendance).where(StudentAttendance.leave_request_id == leave_id)
    return list((await db.execute(stmt)).scalars().all())


async def test_portal_apply_and_ownership(
    client: httpx.AsyncClient, factory: Factory, roster: Roster
):
    kid, other = roster.students[0], roster.students[1]
    family = await factory.guardian(children=[kid])
    parent = auth_headers(await factory.user(user_type=UserType.PARENT, guardian=family))
    start = today() + timedelta(days=1)
    body = {"from_date": start.isoformat(), "to_date": start.isoformat(), "reason": "Wedding"}

    created = await client.post(portal(kid.id), headers=parent, json=body)
    assert created.status_code == 201, created.text
    assert created.json()["status"] == "pending"
    assert created.json()["student_id"] == kid.id

    listed = await client.get(portal(kid.id), headers=parent)
    assert listed.json()["total"] == 1

    # Not their child -> 404 (existence not revealed).
    assert (await client.post(portal(other.id), headers=parent, json=body)).status_code == 404
    assert (await client.get(portal(other.id), headers=parent)).status_code == 404

    pupil = auth_headers(await factory.user(user_type=UserType.STUDENT, student=other))
    assert (await client.get(portal(kid.id), headers=pupil)).status_code == 404

    overlapping = await client.post(portal(kid.id), headers=parent, json=body)
    assert overlapping.status_code == 409
    assert overlapping.json()["error"]["code"] == "overlapping_leave"

    past = await client.post(
        portal(kid.id),
        headers=parent,
        json={**body, "from_date": (today() - timedelta(days=2)).isoformat()},
    )
    assert past.status_code == 422

    cancel = await client.post(f"{portal(kid.id)}/{created.json()['id']}/cancel", headers=parent)
    assert cancel.json()["status"] == "cancelled"

    # Staff tokens cannot use portal endpoints.
    staff = auth_headers(await factory.user(superadmin=True))
    assert (await client.get(portal(kid.id), headers=staff)).status_code == 403


async def test_portal_feature_toggle(
    client: httpx.AsyncClient, factory: Factory, roster: Roster, db: AsyncSession
):
    kid = roster.students[0]
    pupil = auth_headers(await factory.user(user_type=UserType.STUDENT, student=kid))
    row = (await db.execute(select(SchoolSettings))).scalar_one()
    row.student_portal = {**(row.student_portal or {}), "apply_leave": False}
    await db.flush()
    response = await client.get(portal(kid.id), headers=pupil)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "feature_disabled"


async def test_approve_writes_leave_attendance_and_reject_removes_it(
    client: httpx.AsyncClient, superadmin_headers, roster: Roster, db: AsyncSession
):
    types = await type_ids(client, superadmin_headers)
    start, end = working_day(2), working_day()
    enrollment = roster.enrollments[0]
    # A day the student was actually present must not be overwritten.
    await client.put(
        SHEET,
        headers=superadmin_headers,
        json={
            "class_section_id": roster.cs.id,
            "date": end.isoformat(),
            "records": [{"enrollment_id": enrollment.id, "attendance_type_id": types["present"]}],
        },
    )
    created = await client.post(
        STAFF,
        headers=superadmin_headers,
        json={
            "enrollment_id": enrollment.id,
            "from_date": start.isoformat(),
            "to_date": end.isoformat(),
            "reason": "Fever",
        },
    )
    assert created.status_code == 201, created.text
    leave_id = created.json()["id"]

    approved = await client.post(
        f"{STAFF}/{leave_id}/approve", headers=superadmin_headers, json={"note": "OK"}
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    rows = await _leave_rows(db, leave_id)
    working = [
        start + timedelta(days=i)
        for i in range((end - start).days + 1)
        if (start + timedelta(days=i)).weekday() != 6 and start + timedelta(days=i) != end
    ]
    assert sorted(r.date for r in rows) == working
    assert all(r.attendance_type_id == types["leave"] for r in rows)
    assert all(r.source is AttendanceSource.LEAVE for r in rows)

    sheet = await client.get(
        SHEET,
        headers=superadmin_headers,
        params={"class_section_id": roster.cs.id, "date": start.isoformat()},
    )
    row = next(r for r in sheet.json()["rows"] if r["enrollment_id"] == enrollment.id)
    assert row["on_leave"] is True
    assert row["attendance_type_id"] == types["leave"]

    again = await client.post(f"{STAFF}/{leave_id}/approve", headers=superadmin_headers, json={})
    assert again.status_code == 409

    rejected = await client.post(f"{STAFF}/{leave_id}/reject", headers=superadmin_headers, json={})
    assert rejected.json()["status"] == "rejected"
    assert await _leave_rows(db, leave_id) == []

    assert (
        await client.delete(f"{STAFF}/{leave_id}", headers=superadmin_headers)
    ).status_code == 204


async def test_staff_permissions_and_validation(
    client: httpx.AsyncClient, headers_for, roster: Roster
):
    day = working_day().isoformat()
    body = {
        "enrollment_id": roster.enrollments[0].id,
        "from_date": day,
        "to_date": day,
        "reason": "Trip",
    }
    viewer = await headers_for("student_leave:view")
    assert (await client.get(STAFF, headers=viewer)).status_code == 200
    assert (await client.post(STAFF, headers=viewer, json=body)).status_code == 403
    adder = await headers_for("student_leave:view", "student_leave:add")
    created = await client.post(STAFF, headers=adder, json=body)
    assert created.status_code == 201
    leave_id = created.json()["id"]
    assert (
        await client.post(f"{STAFF}/{leave_id}/approve", headers=adder, json={})
    ).status_code == 403
    assert (await client.delete(f"{STAFF}/{leave_id}", headers=adder)).status_code == 403
    assert (await client.get(STAFF, headers=await headers_for())).status_code == 403

    backwards = await client.post(
        STAFF,
        headers=adder,
        json={**body, "from_date": day, "to_date": (working_day(3)).isoformat()},
    )
    assert backwards.status_code == 422

    editor = await headers_for("student_leave:edit")
    patched = await client.patch(
        f"{STAFF}/{leave_id}", headers=editor, json={"reason": "School trip"}
    )
    assert patched.json()["reason"] == "School trip"
    listed = await client.get(STAFF, headers=viewer, params={"status": "pending", "q": "Ann"})
    assert [item["id"] for item in listed.json()["items"]] == [leave_id]
