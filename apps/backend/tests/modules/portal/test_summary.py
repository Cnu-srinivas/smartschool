"""GET /portal/students/{id}/summary: sections, toggles and ownership."""

from __future__ import annotations

from datetime import date, timedelta

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.communications.models import Notification
from app.modules.users.models import UserType
from tests.factories import Factory, auth_headers
from tests.modules.attendance.conftest import SHEET, type_ids, working_day
from tests.modules.exams.conftest import build as build_exam
from tests.modules.exams.conftest import enter, ok
from tests.modules.fees.helpers import build as build_fees
from tests.modules.portal.conftest import API, Family, error_code, set_modules, set_portal


def url(student_id: int) -> str:
    return f"{API}/students/{student_id}/summary"


async def test_summary_sections_for_parent_and_student(
    client: httpx.AsyncClient, family: Family, db: AsyncSession
):
    response = await client.get(url(family.kid.id), headers=family.parent)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["student"]["id"] == family.kid.id
    assert body["student"]["full_name"] == "Ann Lee"
    assert body["student"]["class_section_label"].startswith("Grade 7")
    assert body["student"]["roll_no"] == "1"
    assert body["academic_year"]["id"] == family.year.id
    assert body["attendance"] == {
        "working_days": 0,
        "present_days": "0.00",
        "percentage": None,
        "today_status": None,
    }
    assert body["fees"]["total_balance"] == "0.00"
    assert body["upcoming_exams"] == []
    assert body["latest_result"] is None
    assert body["latest_notices"] == []
    assert body["pending_leave_requests"] == 0
    assert body["unread_notifications"] == 0

    # The parent can switch to the sibling; the student sees themself.
    assert (await client.get(url(family.sibling.id), headers=family.parent)).status_code == 200
    assert (await client.get(url(family.kid.id), headers=family.pupil)).status_code == 200


async def test_summary_ownership(client: httpx.AsyncClient, family: Family, superadmin_headers):
    not_mine = await client.get(url(family.stranger.id), headers=family.parent)
    assert not_mine.status_code == 404
    assert error_code(not_mine.json()) == "not_found"
    assert (await client.get(url(family.sibling.id), headers=family.pupil)).status_code == 404
    assert (await client.get(url(family.kid.id), headers=family.stranger_pupil)).status_code == 404
    assert (await client.get(url(999_999_999), headers=family.parent)).status_code == 404
    staff = await client.get(url(family.kid.id), headers=superadmin_headers)
    assert staff.status_code == 403
    assert (await client.get(url(family.kid.id))).status_code == 401


async def test_summary_validation(client: httpx.AsyncClient, family: Family):
    response = await client.get(f"{API}/students/abc/summary", headers=family.parent)
    assert response.status_code == 422
    assert error_code(response.json()) == "validation_error"


async def test_summary_hides_disabled_sections(
    client: httpx.AsyncClient, family: Family, db: AsyncSession
):
    await set_portal(db, "parent", fees=False, apply_leave=False)
    await set_modules(db, student_attendance=False)
    body = (await client.get(url(family.kid.id), headers=family.parent)).json()
    assert body["fees"] is None
    assert body["attendance"] is None
    assert body["pending_leave_requests"] is None
    assert body["latest_notices"] == []
    # The student panel keeps its own toggles.
    student_body = (await client.get(url(family.kid.id), headers=family.pupil)).json()
    assert student_body["fees"] is not None
    assert student_body["pending_leave_requests"] is None  # module off for everyone


async def test_summary_fees_and_notifications(
    client: httpx.AsyncClient, factory: Factory, db: AsyncSession
):
    due = date.today() + timedelta(days=10)
    setup = await build_fees(client, factory, amounts=("1000.00", "500.00"), due=due)
    guardian = await factory.guardian(children=[setup.student])
    parent_user = await factory.user(user_type=UserType.PARENT, guardian=guardian)
    db.add(Notification(user_id=parent_user.id, title="Fees due"))
    db.add(Notification(user_id=parent_user.id, title="Old", read_at=None))
    await db.flush()

    body = (await client.get(url(setup.student.id), headers=auth_headers(parent_user))).json()
    fees = body["fees"]
    assert fees["total_balance"] == "1500.00"
    assert fees["overdue_amount"] == "0.00"
    assert fees["next_due_date"] == due.isoformat()
    assert fees["next_due_amount"] == "1500.00"
    assert fees["currency"]
    assert body["unread_notifications"] == 2


async def test_summary_exams_and_attendance(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers, db: AsyncSession
):
    sc = await build_exam(client, factory, superadmin_headers)
    kid = sc.students[0]
    guardian = await factory.guardian(children=[kid])
    parent = auth_headers(await factory.user(user_type=UserType.PARENT, guardian=guardian))

    body = (await client.get(url(kid.id), headers=parent)).json()
    assert [e["subject_name"] for e in body["upcoming_exams"]] == [s.name for s in sc.subjects]
    assert body["upcoming_exams"][0]["exam_date"] == "2030-03-01"
    assert body["latest_result"] is None  # not published yet

    await ok(await enter(client, sc, 0, ["80", "60", "70"]))
    await ok(await enter(client, sc, 1, ["40", "30", "20"]))
    await ok(await client.post(sc.url("/publish"), headers=superadmin_headers))
    body = (await client.get(url(kid.id), headers=parent)).json()
    assert body["latest_result"]["exam_id"] == sc.exam["id"]
    assert body["latest_result"]["percentage"] == "80.00"

    await set_portal(db, "parent", examinations=False)
    body = (await client.get(url(kid.id), headers=parent)).json()
    assert body["upcoming_exams"] is None
    assert body["latest_result"] is None


async def test_summary_attendance_year_to_date(
    client: httpx.AsyncClient, family: Family, superadmin_headers
):
    types = await type_ids(client, superadmin_headers)
    day = working_day(1)
    family.enrollment.enrolled_on = family.year.start_date
    for type_code, when in (
        ("present", day),
        ("absent", working_day((date.today() - day).days + 1)),
    ):
        saved = await client.put(
            SHEET,
            headers=superadmin_headers,
            json={
                "class_section_id": family.cs.id,
                "date": when.isoformat(),
                "records": [
                    {"enrollment_id": family.enrollment.id, "attendance_type_id": types[type_code]}
                ],
            },
        )
        assert saved.status_code == 200, saved.text
    body = (await client.get(url(family.kid.id), headers=family.pupil)).json()
    assert body["attendance"]["working_days"] == 2
    assert body["attendance"]["percentage"] == "50.00"
