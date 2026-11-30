"""Portal lesson plan + syllabus status: ownership, feature toggles, comments."""

from __future__ import annotations

from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from tests.modules.homework.helpers import School, error_code, set_portal
from tests.modules.lesson_plan.test_lessons_topics import make_lessons, make_topics

API = "/api/v1"


async def plan(
    client: httpx.AsyncClient, headers: dict[str, str], school: School
) -> dict[str, Any]:
    lesson = (await make_lessons(client, headers, school, "Algebra"))[0]
    topic = (await make_topics(client, headers, lesson["id"], "Linear"))[0]
    created = await client.post(
        f"{API}/lesson-plan/entries",
        headers=headers,
        json={
            "topic_id": topic["id"],
            "plan_date": school.today.isoformat(),
            "time_from": "08:00",
            "time_to": "09:00",
            "teaching_method": "<p>Board <script>x</script></p>",
        },
    )
    assert created.status_code == 201, created.text
    return dict(created.json())


def base(school: School, student_id: int | None = None) -> str:
    return f"{API}/portal/students/{student_id or school.kid.id}"


async def test_list_detail_and_comments(
    client: httpx.AsyncClient, school: School, superadmin_headers: dict
) -> None:
    entry = await plan(client, superadmin_headers, school)
    for headers in (school.pupil, school.parent):
        listed = await client.get(f"{base(school)}/lesson-plan", headers=headers)
        assert listed.status_code == 200, listed.text
        assert [e["id"] for e in listed.json()["items"]] == [entry["id"]]
    sibling = await client.get(
        f"{base(school, school.sibling.id)}/lesson-plan", headers=school.parent
    )
    assert sibling.json()["items"] == []
    detail = await client.get(f"{base(school)}/lesson-plan/{entry['id']}", headers=school.pupil)
    assert detail.json()["teaching_method"] == "<p>Board </p>"
    assert detail.json()["comments"] == []

    mine = await client.post(
        f"{base(school)}/lesson-plan/{entry['id']}/comments",
        headers=school.pupil,
        json={"message": "Can we revise?"},
    )
    assert mine.status_code == 201
    assert mine.json()["author_kind"] == "student"
    theirs = await client.post(
        f"{base(school)}/lesson-plan/{entry['id']}/comments",
        headers=school.parent,
        json={"message": "Thanks"},
    )
    assert theirs.json()["author_kind"] == "parent"
    thread = await client.get(f"{base(school)}/lesson-plan/{entry['id']}", headers=school.pupil)
    assert [c["is_mine"] for c in thread.json()["comments"]] == [True, False]
    # Only your own comment can be deleted.
    foreign = await client.delete(
        f"{base(school)}/lesson-plan/{entry['id']}/comments/{theirs.json()['id']}",
        headers=school.pupil,
    )
    assert foreign.status_code == 404
    own = await client.delete(
        f"{base(school)}/lesson-plan/{entry['id']}/comments/{mine.json()['id']}",
        headers=school.pupil,
    )
    assert own.status_code == 204
    # Staff see the portal comments in the thread.
    staff_thread = await client.get(
        f"{API}/lesson-plan/entries/{entry['id']}/comments", headers=superadmin_headers
    )
    assert [c["message"] for c in staff_thread.json()["items"]] == ["Thanks"]


async def test_ownership_and_toggles(
    client: httpx.AsyncClient, db: AsyncSession, school: School, superadmin_headers: dict
) -> None:
    entry = await plan(client, superadmin_headers, school)
    assert (
        await client.get(f"{base(school)}/lesson-plan", headers=school.stranger_pupil)
    ).status_code == 404
    other_class = await client.get(
        f"{base(school, school.stranger.id)}/lesson-plan/{entry['id']}",
        headers=school.stranger_pupil,
    )
    assert other_class.status_code == 404
    comment = await client.post(
        f"{base(school, school.stranger.id)}/lesson-plan/{entry['id']}/comments",
        headers=school.stranger_pupil,
        json={"message": "hi"},
    )
    assert comment.status_code == 404
    assert (
        await client.get(f"{base(school)}/lesson-plan", headers=superadmin_headers)
    ).status_code == 403

    status = await client.get(f"{base(school)}/syllabus-status", headers=school.parent)
    assert status.status_code == 200
    assert status.json()["subjects"][0]["topics_total"] == 1
    await set_portal(db, "parent", syllabus_status=False)
    off = await client.get(f"{base(school)}/syllabus-status", headers=school.parent)
    assert off.status_code == 403
    assert error_code(off) == "feature_disabled"
    await set_portal(db, "student", lesson_plan=False)
    plan_off = await client.get(f"{base(school)}/lesson-plan", headers=school.pupil)
    assert plan_off.status_code == 403
    bad_range = await client.get(
        f"{base(school)}/lesson-plan",
        headers=school.parent,
        params={"date_from": "2030-02-01", "date_to": "2030-01-01"},
    )
    assert bad_range.status_code == 422
