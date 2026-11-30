"""Portal homework: visibility, ownership, submission rules, files, feature toggles."""

from __future__ import annotations

from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from tests.modules.homework.helpers import (
    PDF_BYTES,
    School,
    error_code,
    portal_upload,
    set_modules,
    set_portal,
)
from tests.modules.homework.test_homework import create

API = "/api/v1"


def portal(school: School, student_id: int | None = None) -> str:
    return f"{API}/portal/students/{student_id or school.kid.id}"


async def test_list_and_detail_for_student_and_parent(
    client: httpx.AsyncClient, school: School, superadmin_headers: dict
) -> None:
    hw = await create(client, superadmin_headers, school)
    future = await create(
        client,
        superadmin_headers,
        school,
        title="Next week",
        assign_date=school.in_year(5).isoformat(),
        due_date=school.in_year(9).isoformat(),
    )
    other = await create(client, superadmin_headers, school, class_section_id=school.other_cs.id)
    for headers in (school.pupil, school.parent):
        listed = await client.get(f"{portal(school)}/homework", headers=headers)
        assert listed.status_code == 200, listed.text
        ids = [h["id"] for h in listed.json()["items"]]
        assert hw["id"] in ids
        assert future["id"] not in ids
        assert other["id"] not in ids
        item = next(h for h in listed.json()["items"] if h["id"] == hw["id"])
        assert (item["state"], item["can_submit"], item["submission"]) == ("pending", True, None)
    detail = await client.get(f"{portal(school)}/homework/{hw['id']}", headers=school.parent)
    assert detail.status_code == 200
    assert detail.json()["description"] == "<p>Do <b>page 4</b></p>"
    hidden = await client.get(f"{portal(school)}/homework/{future['id']}", headers=school.pupil)
    assert hidden.status_code == 404
    # The parent's other child is in another class-section.
    wrong_class = await client.get(
        f"{portal(school, school.sibling.id)}/homework/{hw['id']}", headers=school.parent
    )
    assert wrong_class.status_code == 404
    sibling_list = await client.get(
        f"{portal(school, school.sibling.id)}/homework", headers=school.parent
    )
    assert other["id"] in [h["id"] for h in sibling_list.json()["items"]]


async def test_ownership_and_staff_denied(
    client: httpx.AsyncClient, school: School, superadmin_headers: dict
) -> None:
    hw = await create(client, superadmin_headers, school)
    assert (
        await client.get(f"{portal(school)}/homework", headers=school.stranger_pupil)
    ).status_code == 404
    assert (
        await client.get(f"{portal(school, school.stranger.id)}/homework", headers=school.parent)
    ).status_code == 404
    submit = await client.put(
        f"{portal(school)}/homework/{hw['id']}/submission",
        headers=school.classmate_pupil,
        json={"message": "not mine"},
    )
    assert submit.status_code == 404
    staff = await client.get(f"{portal(school)}/homework", headers=superadmin_headers)
    assert staff.status_code == 403


async def test_submit_resubmit_and_files(
    client: httpx.AsyncClient, school: School, superadmin_headers: dict
) -> None:
    hw = await create(client, superadmin_headers, school)
    url = f"{portal(school)}/homework/{hw['id']}/submission"
    empty = await client.put(url, headers=school.pupil, json={"message": "  "})
    assert empty.status_code == 422
    first_file = await portal_upload(client, school.pupil)
    first = await client.put(
        url, headers=school.pupil, json={"message": "v1", "file_ids": [first_file]}
    )
    assert first.status_code == 200, first.text
    sub = first.json()["submission"]
    assert (sub["revision"], sub["is_late"], first.json()["state"]) == (1, False, "submitted")
    # A parent may resubmit for the child; the old file can be kept, a new one added.
    second_file = await portal_upload(client, school.parent, "more.pdf")
    second = await client.put(
        url,
        headers=school.parent,
        json={"message": "v2", "file_ids": [first_file, second_file]},
    )
    assert second.status_code == 200, second.text
    assert second.json()["submission"]["revision"] == 2
    assert len(second.json()["submission"]["files"]) == 2
    download = await client.get(
        f"{portal(school)}/homework/{hw['id']}/submission/files/{second_file}",
        headers=school.pupil,
    )
    assert download.status_code == 200
    assert download.content == PDF_BYTES
    # Someone else's upload, or a file already attached elsewhere, is refused.
    foreign = await portal_upload(client, school.classmate_pupil)
    refused = await client.put(
        url, headers=school.pupil, json={"message": "v3", "file_ids": [foreign]}
    )
    assert refused.status_code == 422
    assert "file_ids" in refused.json()["error"]["details"]
    other_hw = await create(client, superadmin_headers, school, title="Other")
    reused = await client.put(
        f"{portal(school)}/homework/{other_hw['id']}/submission",
        headers=school.pupil,
        json={"message": "same file", "file_ids": [first_file]},
    )
    assert reused.status_code == 422
    # The classmate cannot download the kid's submission file through their own record.
    leak = await client.get(
        f"{portal(school, school.classmate.id)}/homework/{hw['id']}/submission/files/{first_file}",
        headers=school.classmate_pupil,
    )
    assert leak.status_code == 404


async def test_resubmission_disabled_and_after_evaluation(
    client: httpx.AsyncClient, school: School, superadmin_headers: dict
) -> None:
    hw = await create(client, superadmin_headers, school, allow_resubmission=False)
    url = f"{portal(school)}/homework/{hw['id']}/submission"
    assert (await client.put(url, headers=school.pupil, json={"message": "a"})).status_code == 200
    again = await client.put(url, headers=school.pupil, json={"message": "b"})
    assert again.status_code == 409
    assert error_code(again) == "resubmission_not_allowed"

    open_hw = await create(client, superadmin_headers, school, title="Open")
    await client.put(
        f"{API}/homework/{open_hw['id']}/evaluations",
        headers=superadmin_headers,
        json={
            "evaluated_on": school.today.isoformat(),
            "items": [{"student_id": school.kid.id, "status": "incomplete"}],
        },
    )
    detail = await client.get(f"{portal(school)}/homework/{open_hw['id']}", headers=school.pupil)
    assert (detail.json()["state"], detail.json()["can_submit"]) == ("evaluated", False)
    assert detail.json()["evaluation"]["status"] == "incomplete"
    after = await client.put(
        f"{portal(school)}/homework/{open_hw['id']}/submission",
        headers=school.pupil,
        json={"message": "late"},
    )
    assert after.status_code == 409
    assert error_code(after) == "homework_already_evaluated"


async def test_late_submission(
    client: httpx.AsyncClient, school: School, superadmin_headers: dict
) -> None:
    past = {
        "assign_date": school.in_year(-6).isoformat(),
        "due_date": school.in_year(-2).isoformat(),
    }
    closed = await create(client, superadmin_headers, school, **past)
    refused = await client.put(
        f"{portal(school)}/homework/{closed['id']}/submission",
        headers=school.pupil,
        json={"message": "sorry"},
    )
    assert refused.status_code == 409
    assert error_code(refused) == "submission_closed"
    late_ok = await create(
        client, superadmin_headers, school, title="Late ok", allow_late_submission=True, **past
    )
    url = f"{portal(school)}/homework/{late_ok['id']}/submission"
    late = await client.put(url, headers=school.pupil, json={"message": "sorry"})
    assert late.status_code == 200
    assert (late.json()["state"], late.json()["submission"]["is_late"]) == ("late", True)
    # A late submission cannot be replaced after the due date.
    replaced = await client.put(url, headers=school.pupil, json={"message": "again"})
    assert replaced.status_code == 409
    report = await client.get(f"{API}/homework/{late_ok['id']}", headers=superadmin_headers)
    assert report.json()["stats"]["late"] == 1


async def test_attachment_download_and_feature_toggles(
    client: httpx.AsyncClient, db: AsyncSession, school: School, superadmin_headers: dict
) -> None:
    upload = await client.post(
        f"{API}/homework/attachments",
        headers=superadmin_headers,
        files={"file": ("sheet.pdf", PDF_BYTES, "application/pdf")},
    )
    file_id = upload.json()["file_id"]
    hw = await create(client, superadmin_headers, school, attachment_file_ids=[file_id])
    ok = await client.get(
        f"{portal(school)}/homework/{hw['id']}/attachments/{file_id}", headers=school.pupil
    )
    assert ok.status_code == 200
    stranger = await client.get(
        f"{portal(school, school.stranger.id)}/homework/{hw['id']}/attachments/{file_id}",
        headers=school.stranger_pupil,
    )
    assert stranger.status_code == 404

    await set_portal(db, "student", homework=False)
    off: Any = await client.get(f"{portal(school)}/homework", headers=school.pupil)
    assert off.status_code == 403
    assert error_code(off) == "feature_disabled"
    assert (
        await client.get(f"{portal(school)}/homework", headers=school.parent)
    ).status_code == 200
    await set_modules(db, homework=False)
    parent_off = await client.get(f"{portal(school)}/homework", headers=school.parent)
    assert parent_off.status_code == 403
