"""Lesson plan entries: periods, sanitising, video links, attachments, comments, delete."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from tests.modules.homework.helpers import PDF_BYTES, School, error_code
from tests.modules.lesson_plan.test_lessons_topics import (
    add_period,
    make_lessons,
    make_topics,
    monday_of,
)

API = "/api/v1/lesson-plan"


async def topic_id(client: httpx.AsyncClient, headers: dict[str, str], school: School) -> int:
    lesson = (await make_lessons(client, headers, school, "Algebra"))[0]
    return int((await make_topics(client, headers, lesson["id"], "Linear equations"))[0]["id"])


async def test_create_with_period_and_rich_text(
    client: httpx.AsyncClient, db: AsyncSession, school: School, superadmin_headers: dict
) -> None:
    tid = await topic_id(client, superadmin_headers, school)
    period = await add_period(db, school, day=0)
    monday = monday_of(school)
    upload = await client.post(
        f"{API}/entries/attachments",
        headers=superadmin_headers,
        files={"file": ("slides.pdf", PDF_BYTES, "application/pdf")},
    )
    file_id = upload.json()["file_id"]
    created = await client.post(
        f"{API}/entries",
        headers=superadmin_headers,
        json={
            "topic_id": tid,
            "plan_date": monday.isoformat(),
            "timetable_entry_id": period.id,
            "sub_topic": "Balancing",
            "teaching_method": '<p onclick="x()">Group <b>work</b></p><img src="javascript:x">',
            "presentation": "<script>steal()</script>",
            "lecture_video_url": "youtu.be/dQw4w9WgXcQ",
            "attachment_file_ids": [file_id],
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert (body["time_from"], body["time_to"]) == ("09:00:00", "10:00:00")
    assert body["staff"]["id"] == school.teacher.id  # from the period
    assert body["teaching_method"] == "<p>Group <b>work</b></p><img>"
    assert body["presentation"] is None
    assert body["lecture_video_url"] == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    assert body["lecture_video_embed_url"] == "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ"
    assert body["lesson_name"] == "Algebra"
    download = await client.get(
        f"{API}/entries/{body['id']}/attachments/{file_id}", headers=superadmin_headers
    )
    assert download.content == PDF_BYTES

    listed = await client.get(
        f"{API}/entries",
        headers=superadmin_headers,
        params={
            "class_section_id": school.cs.id,
            "date_from": monday.isoformat(),
            "date_to": (monday + timedelta(days=6)).isoformat(),
        },
    )
    assert [e["id"] for e in listed.json()["items"]] == [body["id"]]
    by_teacher = await client.get(
        f"{API}/entries", headers=superadmin_headers, params={"staff_id": school.teacher.id}
    )
    assert by_teacher.json()["total"] == 1


async def test_validation(
    client: httpx.AsyncClient, db: AsyncSession, school: School, superadmin_headers: dict
) -> None:
    tid = await topic_id(client, superadmin_headers, school)
    period = await add_period(db, school, day=0)
    monday = monday_of(school)
    base = {"topic_id": tid, "plan_date": monday.isoformat()}
    no_times = await client.post(f"{API}/entries", headers=superadmin_headers, json=base)
    assert no_times.status_code == 422
    assert "time_from" in no_times.json()["error"]["details"]
    wrong_day = await client.post(
        f"{API}/entries",
        headers=superadmin_headers,
        json={
            **base,
            "plan_date": (monday + timedelta(days=1)).isoformat(),
            "timetable_entry_id": period.id,
        },
    )
    assert wrong_day.status_code == 422
    assert "timetable_entry_id" in wrong_day.json()["error"]["details"]
    reversed_times = await client.post(
        f"{API}/entries",
        headers=superadmin_headers,
        json={**base, "time_from": "10:00", "time_to": "09:00"},
    )
    assert reversed_times.status_code == 422
    bad_video = await client.post(
        f"{API}/entries",
        headers=superadmin_headers,
        json={
            **base,
            "time_from": "09:00",
            "time_to": "10:00",
            "lecture_video_url": "https://evil.example.com/watch?v=dQw4w9WgXcQ",
        },
    )
    assert bad_video.status_code == 422
    assert "lecture_video_url" in bad_video.json()["error"]["details"]
    outside = await client.post(
        f"{API}/entries",
        headers=superadmin_headers,
        json={
            **base,
            "plan_date": school.year.end_date.replace(
                year=school.year.end_date.year + 2
            ).isoformat(),
            "time_from": "09:00",
            "time_to": "10:00",
        },
    )
    assert outside.status_code == 422
    missing = await client.post(
        f"{API}/entries",
        headers=superadmin_headers,
        json={**base, "topic_id": 999999, "time_from": "09:00", "time_to": "10:00"},
    )
    assert missing.status_code == 404


async def test_update_comments_and_delete(
    client: httpx.AsyncClient, school: School, superadmin_headers: dict, headers_for: Any
) -> None:
    tid = await topic_id(client, superadmin_headers, school)
    created = await client.post(
        f"{API}/entries",
        headers=superadmin_headers,
        json={
            "topic_id": tid,
            "plan_date": school.today.isoformat(),
            "time_from": "08:00",
            "time_to": "08:45",
        },
    )
    entry = created.json()
    editor = await headers_for("lesson_plan:edit", "lesson_plan:view")
    adder = await headers_for("lesson_plan:add")
    denied = await client.patch(
        f"{API}/entries/{entry['id']}", headers=adder, json={"sub_topic": "x"}
    )
    assert denied.status_code == 403
    updated = await client.patch(
        f"{API}/entries/{entry['id']}",
        headers=editor,
        json={
            "time_to": "09:30",
            "general_objectives": "<em>Solve</em>",
            "lecture_video_url": None,
        },
    )
    assert updated.status_code == 200, updated.text
    assert (updated.json()["time_to"], updated.json()["general_objectives"]) == (
        "09:30:00",
        "<em>Solve</em>",
    )
    vimeo = await client.patch(
        f"{API}/entries/{entry['id']}",
        headers=editor,
        json={"lecture_video_url": "https://vimeo.com/channels/staffpicks/76979871"},
    )
    assert vimeo.json()["lecture_video_embed_url"] == "https://player.vimeo.com/video/76979871"

    commenter = await headers_for("lesson_plan_comment:add", "lesson_plan_comment:view")
    comment = await client.post(
        f"{API}/entries/{entry['id']}/comments", headers=commenter, json={"message": "Nice plan"}
    )
    assert comment.status_code == 201
    assert (comment.json()["author_kind"], comment.json()["is_mine"]) == ("staff", True)
    empty = await client.post(
        f"{API}/entries/{entry['id']}/comments", headers=commenter, json={"message": ""}
    )
    assert empty.status_code == 422
    thread = await client.get(f"{API}/entries/{entry['id']}/comments", headers=commenter)
    assert thread.json()["total"] == 1
    blocked = await client.delete(f"{API}/entries/{entry['id']}", headers=editor)
    assert blocked.status_code == 409
    assert error_code(blocked) == "in_use"
    no_delete = await client.delete(f"{API}/comments/{comment.json()['id']}", headers=commenter)
    assert no_delete.status_code == 403
    deleter = await headers_for("lesson_plan_comment:delete")
    assert (
        await client.delete(f"{API}/comments/{comment.json()['id']}", headers=deleter)
    ).status_code == 204
    assert (await client.delete(f"{API}/entries/{entry['id']}", headers=editor)).status_code == 204
    assert (await client.get(f"{API}/entries/{entry['id']}", headers=editor)).status_code == 404
    # The topic can be deleted once its plans are gone.
    assert (
        await client.delete(f"{API}/topics/{tid}", headers=superadmin_headers)
    ).status_code == 204


async def test_topic_with_plans_cannot_be_deleted(
    client: httpx.AsyncClient, school: School, superadmin_headers: dict
) -> None:
    tid = await topic_id(client, superadmin_headers, school)
    await client.post(
        f"{API}/entries",
        headers=superadmin_headers,
        json={
            "topic_id": tid,
            "plan_date": school.today.isoformat(),
            "time_from": "08:00",
            "time_to": "08:45",
        },
    )
    blocked = await client.delete(f"{API}/topics/{tid}", headers=superadmin_headers)
    assert blocked.status_code == 409
    assert error_code(blocked) == "in_use"
