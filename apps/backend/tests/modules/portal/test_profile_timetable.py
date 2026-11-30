"""Profile (documents, timeline) and timetable portal endpoints."""

from __future__ import annotations

from datetime import date, time
from pathlib import Path

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.storage import LocalStorage
from app.modules.academics.models import TimetableEntry
from app.modules.core_academics.models import Subject
from app.modules.files.models import StoredFile
from app.modules.students.models import StudentDocument, StudentTimelineEntry
from tests.core.test_storage import PDF_BYTES
from tests.factories import Factory
from tests.modules.portal.conftest import API, Family, error_code, set_portal


async def _stored_file(db: AsyncSession, storage_dir: Path, name: str) -> StoredFile:
    storage = LocalStorage(storage_dir)
    key = f"test/{name}"
    await storage.save(key, PDF_BYTES, "application/pdf")
    stored = StoredFile(
        storage_key=key,
        original_name=name,
        content_type="application/pdf",
        extension="pdf",
        size_bytes=len(PDF_BYTES),
        sha256="0" * 64,
        category="student_document",
    )
    db.add(stored)
    await db.flush()
    return stored


async def test_profile_read_only_with_documents_and_timeline(
    client: httpx.AsyncClient, family: Family, db: AsyncSession, storage_dir: Path
):
    doc_file = await _stored_file(db, storage_dir, "birth.pdf")
    doc = StudentDocument(student_id=family.kid.id, title="Birth certificate", file_id=doc_file.id)
    other_doc = StudentDocument(student_id=family.stranger.id, title="X", file_id=doc_file.id)
    visible = StudentTimelineEntry(
        student_id=family.kid.id,
        title="Won the chess cup",
        entry_date=date(2026, 5, 1),
        file_id=doc_file.id,
        is_visible_to_student=True,
    )
    hidden = StudentTimelineEntry(
        student_id=family.kid.id, title="Staff note", entry_date=date(2026, 5, 2)
    )
    db.add_all([doc, other_doc, visible, hidden])
    await db.flush()

    base = f"{API}/students/{family.kid.id}"
    response = await client.get(f"{base}/profile", headers=family.parent)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["full_name"] == "Ann Lee"
    assert body["can_edit"] is False
    assert body["enrollment"]["roll_no"] == "1"
    assert body["guardians"][0]["father_name"] == "Sam Lee"
    assert [d["title"] for d in body["documents"]] == ["Birth certificate"]
    assert [t["title"] for t in body["timeline"]] == ["Won the chess cup"]
    assert body["timeline"][0]["has_file"] is True

    download = await client.get(f"{base}/documents/{doc.id}/download", headers=family.pupil)
    assert download.status_code == 200
    assert download.content == PDF_BYTES
    # Another student's document through my id -> 404.
    assert (
        await client.get(f"{base}/documents/{other_doc.id}/download", headers=family.parent)
    ).status_code == 404
    timeline_file = await client.get(f"{base}/timeline/{visible.id}/file", headers=family.parent)
    assert timeline_file.status_code == 200
    assert (
        await client.get(f"{base}/timeline/{hidden.id}/file", headers=family.parent)
    ).status_code == 404

    # Timeline feature off -> hidden in the profile, file endpoint 403.
    await set_portal(db, "parent", student_timeline=False)
    body = (await client.get(f"{base}/profile", headers=family.parent)).json()
    assert body["timeline"] is None
    off = await client.get(f"{base}/timeline/{visible.id}/file", headers=family.parent)
    assert off.status_code == 403
    assert error_code(off.json()) == "feature_disabled"


async def test_profile_ownership(client: httpx.AsyncClient, family: Family, superadmin_headers):
    stranger = f"{API}/students/{family.stranger.id}/profile"
    assert (await client.get(stranger, headers=family.parent)).status_code == 404
    assert (await client.get(stranger, headers=family.pupil)).status_code == 404
    mine = f"{API}/students/{family.kid.id}/profile"
    assert (await client.get(mine, headers=superadmin_headers)).status_code == 403
    assert (
        await client.get(
            f"{API}/students/{family.stranger.id}/documents/1/download", headers=family.parent
        )
    ).status_code == 404


async def test_timetable_week(
    client: httpx.AsyncClient, family: Family, factory: Factory, db: AsyncSession
):
    subject = Subject(name="Physics 7A", code="PHY")
    db.add(subject)
    teacher = await factory.staff(first_name="Maria")
    await db.flush()
    db.add_all(
        [
            TimetableEntry(
                academic_year_id=family.year.id,
                class_section_id=family.cs.id,
                day_of_week=0,
                start_time=time(9, 0),
                end_time=time(9, 45),
                subject_id=subject.id,
                staff_id=teacher.id,
                room="B2",
            ),
            TimetableEntry(
                academic_year_id=family.year.id,
                class_section_id=family.cs.id,
                day_of_week=2,
                start_time=time(10, 0),
                end_time=time(10, 45),
                subject_id=subject.id,
            ),
        ]
    )
    await db.flush()

    url = f"{API}/students/{family.kid.id}/timetable"
    response = await client.get(url, headers=family.pupil)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["class_section_label"].startswith("Grade 7")
    assert [(e["day_of_week"], e["start_time"], e["subject_name"]) for e in body["entries"]] == [
        (0, "09:00:00", "Physics 7A"),
        (2, "10:00:00", "Physics 7A"),
    ]
    assert body["entries"][0]["teacher_name"].startswith("Maria")
    assert body["entries"][0]["room"] == "B2"
    assert body["entries"][1]["teacher_name"] is None

    assert (
        await client.get(f"{API}/students/{family.stranger.id}/timetable", headers=family.parent)
    ).status_code == 404

    await set_portal(db, "student", class_timetable=False)
    off = await client.get(url, headers=family.pupil)
    assert off.status_code == 403
    assert error_code(off.json()) == "feature_disabled"


async def test_timetable_without_enrollment(
    client: httpx.AsyncClient, factory: Factory, family: Family
):
    from app.modules.users.models import UserType
    from tests.factories import auth_headers

    loner = await factory.student(first_name="Lone")
    headers = auth_headers(await factory.user(user_type=UserType.STUDENT, student=loner))
    body = (await client.get(f"{API}/students/{loner.id}/timetable", headers=headers)).json()
    assert body["entries"] == []
    assert body["class_section_label"] is None
