"""Alumni records, profiles, photo and the alumni report."""

from __future__ import annotations

from datetime import date

import httpx

from app.modules.core_students.models import EnrollmentStatus
from tests.core.test_storage import PNG_BYTES
from tests.factories import Factory
from tests.modules.alumni.conftest import API, alumnus

URL = f"{API}/alumni"


async def test_alumni_are_derived_from_latest_enrollment(
    client: httpx.AsyncClient, headers_for, factory: Factory
):
    old = await factory.academic_year(
        "2019-20", start_date=date(2019, 4, 1), end_date=date(2020, 3, 31)
    )
    older = await factory.academic_year(
        "2018-19", start_date=date(2018, 4, 1), end_date=date(2019, 3, 31)
    )
    current = await factory.current_academic_year()
    cs = await factory.class_section("Class 12", "A")
    left = await alumnus(factory, old, cs, first_name="Lena", email="lena@old.example")
    graduated = await alumnus(factory, old, cs, EnrollmentStatus.ALUMNI, first_name="Gus")
    # Left in an old year but enrolled again later: not an alumnus.
    returned = await alumnus(factory, older, first_name="Ray")
    await factory.enrollment(returned, year=current)
    # Still studying.
    pupil = await factory.student(first_name="Pia")
    await factory.enrollment(pupil, year=current)

    headers = await headers_for("alumni:view")
    page = await client.get(URL, headers=headers, params={"sort": "name"})
    assert page.status_code == 200
    ids = [a["student_id"] for a in page.json()["items"]]
    assert graduated.id in ids
    assert left.id in ids
    assert returned.id not in ids
    assert pupil.id not in ids
    lena = next(a for a in page.json()["items"] if a["student_id"] == left.id)
    assert lena["pass_out_year"] == "2019-20"
    assert lena["class_section_label"] == cs.label
    assert lena["status"] == "left"
    assert lena["contact_email"] == "lena@old.example"
    assert lena["profile"] is None

    by_year = await client.get(URL, headers=headers, params={"pass_out_year_id": old.id})
    assert {a["student_id"] for a in by_year.json()["items"]} == {left.id, graduated.id}
    by_status = await client.get(
        URL, headers=headers, params={"pass_out_year_id": old.id, "status": "alumni"}
    )
    assert [a["student_id"] for a in by_status.json()["items"]] == [graduated.id]
    by_class = await client.get(URL, headers=headers, params={"class_id": cs.class_id})
    assert {a["student_id"] for a in by_class.json()["items"]} == {left.id, graduated.id}
    bad_sort = await client.get(URL, headers=headers, params={"sort": "password"})
    assert bad_sort.status_code == 422

    filters = await client.get(f"{URL}/filters", headers=headers)
    assert {"id": old.id, "name": "2019-20"} in filters.json()["pass_out_years"]

    one = await client.get(f"{URL}/{left.id}", headers=headers)
    assert one.status_code == 200
    assert (await client.get(f"{URL}/{pupil.id}", headers=headers)).status_code == 404
    assert (await client.get(URL, headers=await headers_for())).status_code == 403


async def test_profile_upsert_photo_and_delete(
    client: httpx.AsyncClient, headers_for, factory: Factory, superadmin_headers
):
    year = await factory.academic_year(
        "2017-18", start_date=date(2017, 4, 1), end_date=date(2018, 3, 31)
    )
    student = await alumnus(factory, year, first_name="Omar", email="omar@school.example")
    pupil = await factory.student()
    await factory.enrollment(pupil)
    writer = await headers_for("alumni:view", "alumni:add")
    body = {
        "current_email": "omar@work.example",
        "current_phone": "+1 555 0177",
        "occupation": "Engineer",
        "organisation": "Acme",
        "address": "1 Main St",
    }
    created = await client.put(f"{URL}/{student.id}/profile", json=body, headers=writer)
    assert created.status_code == 200, created.text
    assert created.json()["profile"]["occupation"] == "Engineer"
    assert created.json()["contact_email"] == "omar@work.example"
    updated = await client.put(
        f"{URL}/{student.id}/profile", json={"occupation": "Architect"}, headers=writer
    )
    assert updated.json()["profile"]["occupation"] == "Architect"
    assert updated.json()["profile"]["organisation"] == "Acme"
    searched = await client.get(URL, headers=writer, params={"q": "archit"})
    assert [a["student_id"] for a in searched.json()["items"]] == [student.id]

    invalid = await client.put(
        f"{URL}/{student.id}/profile", json={"current_email": "nope"}, headers=writer
    )
    assert invalid.status_code == 422
    unknown_field = await client.put(
        f"{URL}/{student.id}/profile", json={"password": "x"}, headers=writer
    )
    assert unknown_field.status_code == 422
    not_alumnus = await client.put(f"{URL}/{pupil.id}/profile", json=body, headers=writer)
    assert not_alumnus.status_code == 404
    viewer = await headers_for("alumni:view")
    denied = await client.put(f"{URL}/{student.id}/profile", json=body, headers=viewer)
    assert denied.status_code == 403

    editor = await headers_for("alumni:view", "alumni:edit", "alumni:delete")
    photo = await client.post(
        f"{URL}/{student.id}/photo",
        files={"file": ("me.png", PNG_BYTES, "image/png")},
        headers=editor,
    )
    assert photo.status_code == 200
    assert photo.json()["profile"]["photo_url"].startswith("http://testserver/")
    bad_photo = await client.post(
        f"{URL}/{student.id}/photo",
        files={"file": ("me.png", b"GIF89a-not-really", "image/png")},
        headers=editor,
    )
    assert bad_photo.status_code == 422
    no_photo = await client.delete(f"{URL}/{student.id}/photo", headers=editor)
    assert no_photo.json()["profile"]["photo_url"] is None

    logs = await client.get(
        f"{API}/audit-logs",
        headers=superadmin_headers,
        params={"entity_type": "alumni_profile", "entity_id": str(student.id)},
    )
    actions = {e["action"] for e in logs.json()["items"]}
    assert {"create", "update", "update_photo", "remove_photo"} <= actions

    assert (await client.delete(f"{URL}/{student.id}/profile", headers=writer)).status_code == 403
    assert (await client.delete(f"{URL}/{student.id}/profile", headers=editor)).status_code == 204
    assert (await client.delete(f"{URL}/{student.id}/profile", headers=editor)).status_code == 404
    after = await client.get(f"{URL}/{student.id}", headers=editor)
    assert after.json()["profile"] is None
    assert after.json()["contact_email"] == "omar@school.example"


async def test_report_and_csv(client: httpx.AsyncClient, headers_for, factory: Factory):
    year = await factory.academic_year(
        "2016-17", start_date=date(2016, 4, 1), end_date=date(2017, 3, 31)
    )
    student = await alumnus(factory, year, first_name="Zed")
    editor = await headers_for("alumni:edit")
    await client.put(
        f"{URL}/{student.id}/profile",
        json={"occupation": '=HYPERLINK("http://evil")', "organisation": "Org, Inc."},
        headers=editor,
    )
    reporter = await headers_for("alumni_report:view")
    page = await client.get(f"{URL}/report", headers=reporter, params={"pass_out_year_id": year.id})
    assert page.status_code == 200
    assert [a["student_id"] for a in page.json()["items"]] == [student.id]
    assert (await client.get(f"{URL}/{student.id}", headers=reporter)).status_code == 200
    assert (await client.get(URL, headers=reporter)).status_code == 403

    export = await client.get(
        f"{URL}/report/export", headers=reporter, params={"pass_out_year_id": year.id}
    )
    assert export.status_code == 200
    assert export.headers["content-type"].startswith("text/csv")
    assert 'filename="alumni-report.csv"' in export.headers["content-disposition"]
    text = export.content.decode("utf-8-sig")
    lines = text.strip().splitlines()
    assert lines[0].startswith("Admission No,Name,Gender,Status,Pass-out year")
    assert len(lines) == 2
    assert "'=HYPERLINK" in lines[1]
    assert '"Org, Inc."' in lines[1]
    denied = await client.get(f"{URL}/report/export", headers=await headers_for("alumni:view"))
    assert denied.status_code == 403
