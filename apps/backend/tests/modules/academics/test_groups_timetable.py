"""Subject groups, class teachers and the timetable."""

from __future__ import annotations

import httpx

from app.modules.core_academics.models import Subject
from tests.factories import Factory, auth_headers

API = "/api/v1"


async def _subject(factory: Factory, name: str) -> Subject:
    subject = Subject(name=name)
    factory.db.add(subject)
    await factory.db.flush()
    return subject


async def test_subject_group_crud_and_one_group_per_class_section(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers
):
    cs1 = await factory.class_section("G1")
    cs2 = await factory.class_section("G2")
    math = await _subject(factory, "Maths A")
    sci = await _subject(factory, "Science A")
    created = await client.post(
        f"{API}/subject-groups",
        headers=superadmin_headers,
        json={"name": "Core", "subject_ids": [math.id, sci.id], "class_section_ids": [cs1.id]},
    )
    assert created.status_code == 201, created.text
    group = created.json()
    assert {s["name"] for s in group["subjects"]} == {"Maths A", "Science A"}

    clash = await client.post(
        f"{API}/subject-groups",
        headers=superadmin_headers,
        json={"name": "Other", "subject_ids": [math.id], "class_section_ids": [cs1.id]},
    )
    assert clash.status_code == 409
    assert clash.json()["error"]["code"] == "class_section_has_group"

    updated = await client.patch(
        f"{API}/subject-groups/{group['id']}",
        headers=superadmin_headers,
        json={"subject_ids": [math.id], "class_section_ids": [cs1.id, cs2.id]},
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert [s["id"] for s in body["subjects"]] == [math.id]
    assert {c["id"] for c in body["class_sections"]} == {cs1.id, cs2.id}

    listed = await client.get(
        f"{API}/subject-groups", headers=superadmin_headers, params={"class_section_id": cs2.id}
    )
    assert [g["id"] for g in listed.json()["items"]] == [group["id"]]

    # subject in a group cannot be deleted
    refused = await client.delete(f"{API}/subjects/{math.id}", headers=superadmin_headers)
    assert refused.status_code == 409

    empty = await client.post(
        f"{API}/subject-groups",
        headers=superadmin_headers,
        json={"name": "Empty", "subject_ids": [], "class_section_ids": [cs1.id]},
    )
    assert empty.status_code == 422

    deleted = await client.delete(f"{API}/subject-groups/{group['id']}", headers=superadmin_headers)
    assert deleted.status_code == 204
    assert (
        await client.delete(f"{API}/subjects/{math.id}", headers=superadmin_headers)
    ).status_code == 204


async def test_subject_group_permissions(client: httpx.AsyncClient, headers_for):
    viewer = await headers_for("subject_group:view")
    assert (await client.get(f"{API}/subject-groups", headers=viewer)).status_code == 200
    denied = await client.post(
        f"{API}/subject-groups",
        headers=viewer,
        json={"name": "x", "subject_ids": [1], "class_section_ids": [1]},
    )
    assert denied.status_code == 403


async def test_class_teachers(client: httpx.AsyncClient, factory: Factory, superadmin_headers):
    cs = await factory.class_section("G5")
    teacher = await factory.staff(first_name="Maria")
    created = await client.post(
        f"{API}/class-teachers",
        headers=superadmin_headers,
        json={"class_section_id": cs.id, "staff_id": teacher.id},
    )
    assert created.status_code == 201, created.text
    row = created.json()
    assert row["staff"]["full_name"] == "Maria"
    dup = await client.post(
        f"{API}/class-teachers",
        headers=superadmin_headers,
        json={"class_section_id": cs.id, "staff_id": teacher.id},
    )
    assert dup.status_code == 409
    bad = await client.post(
        f"{API}/class-teachers",
        headers=superadmin_headers,
        json={"class_section_id": cs.id, "staff_id": 99999999},
    )
    assert bad.status_code == 422
    listed = await client.get(
        f"{API}/class-teachers", headers=superadmin_headers, params={"staff_id": teacher.id}
    )
    assert listed.json()["total"] == 1
    options = await client.get(
        f"{API}/academics/staff-options", headers=superadmin_headers, params={"q": "maria"}
    )
    assert teacher.id in [s["id"] for s in options.json()["items"]]
    removed = await client.delete(f"{API}/class-teachers/{row['id']}", headers=superadmin_headers)
    assert removed.status_code == 204


async def test_class_teacher_permissions(client: httpx.AsyncClient, headers_for):
    viewer = await headers_for("class_teacher:view")
    assert (await client.get(f"{API}/class-teachers", headers=viewer)).status_code == 200
    assert (await client.get(f"{API}/academics/staff-options", headers=viewer)).status_code == 200
    nobody = await headers_for()
    assert (await client.get(f"{API}/academics/staff-options", headers=nobody)).status_code == 403
    denied = await client.post(
        f"{API}/class-teachers", headers=viewer, json={"class_section_id": 1, "staff_id": 1}
    )
    assert denied.status_code == 403


def _period(day: int, start: str, end: str, subject_id: int, **extra) -> dict:
    return {
        "day_of_week": day,
        "start_time": start,
        "end_time": end,
        "subject_id": subject_id,
        **extra,
    }


async def test_timetable_save_update_and_conflicts(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers
):
    cs_a = await factory.class_section("T1")
    cs_b = await factory.class_section("T2")
    teacher = await factory.staff(first_name="Tariq")
    subject = await _subject(factory, "History T")
    url_a = f"{API}/timetables/class/{cs_a.id}"
    url_b = f"{API}/timetables/class/{cs_b.id}"

    saved = await client.put(
        url_a,
        headers=superadmin_headers,
        json={
            "entries": [
                _period(0, "08:00", "08:45", subject.id, staff_id=teacher.id, room="101"),
                _period(0, "08:45", "09:30", subject.id),
            ]
        },
    )
    assert saved.status_code == 200, saved.text
    entries = saved.json()["entries"]
    assert len(entries) == 2
    first_id = entries[0]["id"]

    # teacher double-booked in another class
    clash = await client.put(
        url_b,
        headers=superadmin_headers,
        json={"entries": [_period(0, "08:30", "09:00", subject.id, staff_id=teacher.id)]},
    )
    assert clash.status_code == 409
    error = clash.json()["error"]
    assert error["code"] == "timetable_conflict"
    assert error["details"]["conflicts"][0]["type"] == "teacher_double_booked"

    # room double-booked in another class
    room = await client.put(
        url_b,
        headers=superadmin_headers,
        json={"entries": [_period(0, "08:10", "08:20", subject.id, room="101")]},
    )
    assert room.status_code == 409
    assert room.json()["error"]["details"]["conflicts"][0]["type"] == "room_double_booked"

    # overlapping periods inside the class
    overlap = await client.put(
        url_b,
        headers=superadmin_headers,
        json={
            "entries": [
                _period(1, "08:00", "09:00", subject.id),
                _period(1, "08:30", "09:30", subject.id),
            ]
        },
    )
    assert overlap.status_code == 409
    assert overlap.json()["error"]["details"]["conflicts"][0]["type"] == "class_overlap"

    # a different day is fine
    ok = await client.put(
        url_b,
        headers=superadmin_headers,
        json={"entries": [_period(2, "08:30", "09:00", subject.id, staff_id=teacher.id)]},
    )
    assert ok.status_code == 200

    # update in place keeps the id; removing the second period deletes it
    updated = await client.put(
        url_a,
        headers=superadmin_headers,
        json={"entries": [{**_period(0, "08:00", "08:40", subject.id), "id": first_id}]},
    )
    assert updated.status_code == 200
    assert [e["id"] for e in updated.json()["entries"]] == [first_id]
    assert updated.json()["entries"][0]["end_time"] == "08:40:00"

    teacher_view = await client.get(
        f"{API}/timetables/teacher/{teacher.id}", headers=superadmin_headers
    )
    assert [e["class_section"]["id"] for e in teacher_view.json()["entries"]] == [cs_b.id]


async def test_timetable_validation(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers
):
    cs = await factory.class_section("T3")
    subject = await _subject(factory, "Geo T")
    other = await _subject(factory, "Other T")
    url = f"{API}/timetables/class/{cs.id}"
    backwards = await client.put(
        url,
        headers=superadmin_headers,
        json={"entries": [_period(0, "09:00", "08:00", subject.id)]},
    )
    assert backwards.status_code == 422
    bad_day = await client.put(
        url,
        headers=superadmin_headers,
        json={"entries": [_period(7, "08:00", "09:00", subject.id)]},
    )
    assert bad_day.status_code == 422
    # with a subject group, only its subjects can be scheduled
    await client.post(
        f"{API}/subject-groups",
        headers=superadmin_headers,
        json={"name": "TG", "subject_ids": [subject.id], "class_section_ids": [cs.id]},
    )
    not_offered = await client.put(
        url, headers=superadmin_headers, json={"entries": [_period(0, "08:00", "09:00", other.id)]}
    )
    assert not_offered.status_code == 422
    subjects = await client.get(f"{url}/subjects", headers=superadmin_headers)
    assert [s["id"] for s in subjects.json()] == [subject.id]
    foreign = await client.put(
        url,
        headers=superadmin_headers,
        json={"entries": [{**_period(0, "08:00", "09:00", subject.id), "id": 987654}]},
    )
    assert foreign.status_code == 422
    missing = await client.get(f"{API}/timetables/class/9999999", headers=superadmin_headers)
    assert missing.status_code == 404


async def test_timetable_permissions_and_my_timetable(
    client: httpx.AsyncClient, factory: Factory, headers_for
):
    cs = await factory.class_section("T4")
    viewer = await headers_for("class_timetable:view")
    assert (await client.get(f"{API}/timetables/class/{cs.id}", headers=viewer)).status_code == 200
    denied = await client.put(
        f"{API}/timetables/class/{cs.id}", headers=viewer, json={"entries": []}
    )
    assert denied.status_code == 403
    assert (await client.get(f"{API}/timetables/teacher/1", headers=viewer)).status_code == 403

    teacher_user = await factory.user(permissions=["teacher_timetable:view"])
    mine = await client.get(f"{API}/timetables/teacher/me", headers=auth_headers(teacher_user))
    assert mine.status_code == 200
    assert mine.json()["staff"]["id"] == teacher_user.staff_id
