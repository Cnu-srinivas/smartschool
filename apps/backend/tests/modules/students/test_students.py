"""Student admission, profile, list/search, disable/enable, delete, guardians and logins."""

from __future__ import annotations

from typing import Any

import httpx

from app.modules.core_academics.models import ClassSection
from app.modules.students.models import StudentCategory
from tests.core.test_storage import PDF_BYTES, PNG_BYTES
from tests.factories import Factory

API = "/api/v1"


def _payload(cs: ClassSection, **overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "admission_no": "A-1001",
        "first_name": "Asha",
        "last_name": "Verma",
        "gender": "female",
        "date_of_birth": "2015-06-01",
        "class_section_id": cs.id,
        "roll_no": "1",
        "guardian": {"guardian_name": "Ravi Verma", "guardian_phone": "+91 99999 00000"},
    }
    body.update(overrides)
    return body


async def test_admit_student_with_logins(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers, email_outbox
):
    cs = await factory.class_section("Grade 1")
    body = _payload(
        cs,
        email="asha@example.com",
        custom_fields={"bus": "Route 4"},
        guardian={"guardian_name": "Ravi", "guardian_email": "ravi@example.com"},
        create_student_login=True,
        create_parent_login=True,
        send_credentials=True,
    )
    response = await client.post(f"{API}/students", headers=superadmin_headers, json=body)
    assert response.status_code == 201, response.text
    data = response.json()
    student = data["student"]
    assert student["admission_no"] == "A-1001"
    assert student["full_name"] == "Asha Verma"
    assert student["enrollment"]["class_section_id"] == cs.id
    assert student["enrollment"]["roll_no"] == "1"
    assert student["guardian"]["guardian_name"] == "Ravi"
    assert student["custom_fields"] == {"bus": "Route 4"}
    kinds = {c["kind"]: c for c in data["credentials"]}
    assert set(kinds) == {"student", "parent"}
    assert all(c["password"] and c["created"] for c in kinds.values())
    assert all(c["emailed_to"] for c in kinds.values())
    # credentials go out as a set-password link (login_credential), never the password
    links = [m for m in email_outbox if "reset-password?token=" in m.text_body]
    assert {m.to[0] for m in links} == {"asha@example.com", "ravi@example.com"}
    assert all(kinds["student"]["password"] not in m.text_body for m in email_outbox)
    assert all(kinds["parent"]["password"] not in m.text_body for m in email_outbox)
    # and the admission itself is notified to the student and the guardian
    welcome = [m for m in email_outbox if "A-1001" in m.text_body]
    assert {m.to[0] for m in welcome} == {"asha@example.com", "ravi@example.com"}

    # the new student can log in with the one-time password and must change it
    login = await client.post(
        f"{API}/auth/login",
        json={"username": kinds["student"]["username"], "password": kinds["student"]["password"]},
    )
    assert login.status_code == 200, login.text
    assert login.json()["user"]["must_change_password"] is True
    assert login.json()["user"]["student_id"] == student["id"]

    detail = await client.get(f"{API}/students/{student['id']}", headers=superadmin_headers)
    assert detail.json()["login"]["username"] == kinds["student"]["username"]
    assert detail.json()["guardian"]["login"]["username"] == kinds["parent"]["username"]

    logs = await client.get(
        f"{API}/audit-logs",
        headers=superadmin_headers,
        params={"entity_type": "student", "entity_id": str(student["id"])},
    )
    assert "create" in {row["action"] for row in logs.json()["items"]}


async def test_admission_number_setting(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers
):
    cs = await factory.class_section("Grade 2")
    missing = await client.post(
        f"{API}/students", headers=superadmin_headers, json=_payload(cs, admission_no=None)
    )
    assert missing.status_code == 422
    assert missing.json()["error"]["code"] == "validation_error"

    settings = await client.put(
        f"{API}/students/settings",
        headers=superadmin_headers,
        json={
            "auto_admission_no": True,
            "admission_no_prefix": "ZZ",
            "admission_no_digits": 4,
            "admission_no_next": 7,
        },
    )
    assert settings.status_code == 200
    assert settings.json()["next_admission_no_preview"] == "ZZ0007"
    await factory.student(admission_no="ZZ0008")  # already taken: must be skipped

    first = await client.post(
        f"{API}/students", headers=superadmin_headers, json=_payload(cs, admission_no=None)
    )
    second = await client.post(
        f"{API}/students",
        headers=superadmin_headers,
        json=_payload(cs, admission_no=None, roll_no="2"),
    )
    assert first.json()["student"]["admission_no"] == "ZZ0007"
    assert second.json()["student"]["admission_no"] == "ZZ0009"
    current = await client.get(f"{API}/students/settings", headers=superadmin_headers)
    assert current.json()["admission_no_next"] == 10


async def test_settings_permissions(client: httpx.AsyncClient, headers_for):
    viewer = await headers_for("student:view")
    assert (await client.get(f"{API}/students/settings", headers=viewer)).status_code == 200
    denied = await client.put(
        f"{API}/students/settings", headers=viewer, json={"auto_admission_no": True}
    )
    assert denied.status_code == 403


async def test_admission_conflicts_and_validation(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers
):
    cs = await factory.class_section("Grade 3")
    await factory.student(admission_no="DUP-1")
    dup = await client.post(
        f"{API}/students", headers=superadmin_headers, json=_payload(cs, admission_no="DUP-1")
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["details"]["field"] == "admission_no"

    ok = await client.post(f"{API}/students", headers=superadmin_headers, json=_payload(cs))
    assert ok.status_code == 201
    roll = await client.post(
        f"{API}/students", headers=superadmin_headers, json=_payload(cs, admission_no="A-2")
    )
    assert roll.status_code == 409
    assert roll.json()["error"]["details"]["field"] == "roll_no"

    for bad in (
        {"gender": "unknown"},
        {"date_of_birth": "2999-01-01"},
        {"email": "not-an-email"},
        {"guardian": None},
        {"guardian_id": 1},  # both guardian and guardian_id
        {"custom_fields": {"x": {"nested": True}}},
        {"class_section_id": 0},
    ):
        response = await client.post(
            f"{API}/students",
            headers=superadmin_headers,
            json=_payload(cs, admission_no="V-1", roll_no=None, **bad),
        )
        assert response.status_code == 422, (bad, response.text)
    unknown_cs = await client.post(
        f"{API}/students",
        headers=superadmin_headers,
        json=_payload(cs, admission_no="V-2", class_section_id=99999999),
    )
    assert unknown_cs.status_code == 422
    bad_category = await client.post(
        f"{API}/students",
        headers=superadmin_headers,
        json=_payload(cs, admission_no="V-3", roll_no=None, category_id=99999999),
    )
    assert bad_category.status_code == 422


async def test_student_permissions(client: httpx.AsyncClient, factory: Factory, headers_for):
    cs = await factory.class_section()
    kid = await factory.student()
    nobody = await headers_for()
    assert (await client.get(f"{API}/students", headers=nobody)).status_code == 403
    assert (await client.get(f"{API}/students/{kid.id}", headers=nobody)).status_code == 403
    viewer = await headers_for("student:view")
    assert (await client.get(f"{API}/students/{kid.id}", headers=viewer)).status_code == 200
    for method, url, body in (
        ("post", f"{API}/students", _payload(cs)),
        ("patch", f"{API}/students/{kid.id}", {"first_name": "X"}),
        ("delete", f"{API}/students/{kid.id}", None),
        ("post", f"{API}/students/{kid.id}/disable", {}),
        ("post", f"{API}/students/bulk/delete", {"student_ids": [kid.id]}),
        ("post", f"{API}/students/{kid.id}/logins", {}),
    ):
        kwargs = {"json": body} if body is not None else {}
        response = await client.request(method.upper(), url, headers=viewer, **kwargs)
        assert response.status_code == 403, (method, url)
        assert response.json()["error"]["code"] == "permission_denied"


async def test_list_filters_and_search(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers
):
    cs_a = await factory.class_section("Grade 6", "A")
    cs_b = await factory.class_section("Grade 7", "B")
    category = StudentCategory(name="Scholarship")
    factory.db.add(category)
    await factory.db.flush()
    ann = await factory.student(first_name="Annabel", category_id=category.id)
    bob = await factory.student(first_name="Bobby")
    gone = await factory.student(first_name="Gone", is_active=False)
    await factory.enrollment(ann, class_section=cs_a, roll_no="5")
    await factory.enrollment(bob, class_section=cs_b)
    await factory.enrollment(gone, class_section=cs_a)

    by_cs = await client.get(
        f"{API}/students", headers=superadmin_headers, params={"class_section_id": cs_a.id}
    )
    assert [s["id"] for s in by_cs.json()["items"]] == [ann.id]
    row = by_cs.json()["items"][0]
    assert row["class_section_label"] == cs_a.label
    assert row["roll_no"] == "5"
    assert row["category"] == "Scholarship"

    by_class = await client.get(
        f"{API}/students", headers=superadmin_headers, params={"class_id": cs_b.class_id}
    )
    assert [s["id"] for s in by_class.json()["items"]] == [bob.id]
    by_category = await client.get(
        f"{API}/students", headers=superadmin_headers, params={"category_id": category.id}
    )
    assert [s["id"] for s in by_category.json()["items"]] == [ann.id]
    search = await client.get(f"{API}/students", headers=superadmin_headers, params={"q": "annab"})
    assert [s["id"] for s in search.json()["items"]] == [ann.id]
    disabled = await client.get(
        f"{API}/students",
        headers=superadmin_headers,
        params={"status": "disabled", "class_section_id": cs_a.id},
    )
    assert [s["id"] for s in disabled.json()["items"]] == [gone.id]
    sorted_desc = await client.get(
        f"{API}/students",
        headers=superadmin_headers,
        params={"sort": "-first_name", "class_id": cs_a.class_id, "status": "all"},
    )
    assert [s["first_name"] for s in sorted_desc.json()["items"]] == ["Gone", "Annabel"]
    bad_sort = await client.get(
        f"{API}/students", headers=superadmin_headers, params={"sort": "password"}
    )
    assert bad_sort.status_code == 422


async def test_update_student(client: httpx.AsyncClient, factory: Factory, superadmin_headers):
    kid = await factory.student(first_name="Old")
    other = await factory.student(admission_no="TAKEN-1")
    updated = await client.patch(
        f"{API}/students/{kid.id}",
        headers=superadmin_headers,
        json={"first_name": "New", "blood_group": "O+", "height_cm": "120.5", "is_rte": True},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["first_name"] == "New"
    assert updated.json()["height_cm"] == "120.5"
    conflict = await client.patch(
        f"{API}/students/{kid.id}", headers=superadmin_headers, json={"admission_no": "TAKEN-1"}
    )
    assert conflict.status_code == 409
    empty = await client.patch(
        f"{API}/students/{kid.id}", headers=superadmin_headers, json={"first_name": None}
    )
    assert empty.status_code == 422
    assert other.id != kid.id
    missing = await client.patch(
        f"{API}/students/99999999", headers=superadmin_headers, json={"first_name": "X"}
    )
    assert missing.status_code == 404


async def test_disable_enable_with_reason(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers, headers_for
):
    kid = await factory.student()
    reason = await client.post(
        f"{API}/disable-reasons", headers=superadmin_headers, json={"name": "Transferred"}
    )
    reason_id = reason.json()["id"]
    disabled = await client.post(
        f"{API}/students/{kid.id}/disable",
        headers=superadmin_headers,
        json={"disable_reason_id": reason_id, "note": "Moved city"},
    )
    assert disabled.status_code == 200
    body = disabled.json()
    assert body["is_active"] is False
    assert body["disable_reason"]["name"] == "Transferred"
    assert body["disabled_note"] == "Moved city"
    again = await client.post(
        f"{API}/students/{kid.id}/disable", headers=superadmin_headers, json={}
    )
    assert again.status_code == 409

    # a user with only disable_student:view sees the disabled list only
    viewer = await headers_for("disable_student:view")
    listed = await client.get(f"{API}/students", headers=viewer, params={"status": "active"})
    assert kid.id in [s["id"] for s in listed.json()["items"]]
    assert all(not s["is_active"] for s in listed.json()["items"])

    in_use = await client.delete(f"{API}/disable-reasons/{reason_id}", headers=superadmin_headers)
    assert in_use.status_code == 409

    enabled = await client.post(f"{API}/students/{kid.id}/enable", headers=superadmin_headers)
    assert enabled.json()["is_active"] is True
    assert enabled.json()["disable_reason"] is None
    bad_reason = await client.post(
        f"{API}/students/{kid.id}/disable",
        headers=superadmin_headers,
        json={"disable_reason_id": 99999999},
    )
    assert bad_reason.status_code == 422


async def test_soft_delete_and_bulk(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers
):
    from app.modules.users.models import UserType

    kid = await factory.student()
    family = await factory.guardian(children=[kid])
    parent = await factory.user(user_type=UserType.PARENT, guardian=family)
    pupil = await factory.user(user_type=UserType.STUDENT, student=kid)
    deleted = await client.delete(f"{API}/students/{kid.id}", headers=superadmin_headers)
    assert deleted.status_code == 204
    assert (
        await client.get(f"{API}/students/{kid.id}", headers=superadmin_headers)
    ).status_code == 404
    await factory.db.refresh(parent)
    await factory.db.refresh(pupil)
    assert pupil.is_active is False
    assert parent.is_active is False

    a = await factory.student()
    b = await factory.student()
    disabled = await client.post(
        f"{API}/students/bulk/disable",
        headers=superadmin_headers,
        json={"student_ids": [a.id, b.id, 99999999], "note": "End of year"},
    )
    assert disabled.json() == {"affected": 2, "skipped": [99999999]}
    removed = await client.post(
        f"{API}/students/bulk/delete",
        headers=superadmin_headers,
        json={"student_ids": [a.id, b.id]},
    )
    assert removed.json()["affected"] == 2
    empty = await client.post(
        f"{API}/students/bulk/delete", headers=superadmin_headers, json={"student_ids": []}
    )
    assert empty.status_code == 422


async def test_siblings_link_and_separate(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers
):
    cs = await factory.class_section("Grade 8")
    older = (
        await client.post(f"{API}/students", headers=superadmin_headers, json=_payload(cs))
    ).json()["student"]
    family_id = older["guardian"]["id"]
    younger = await client.post(
        f"{API}/students",
        headers=superadmin_headers,
        json=_payload(cs, admission_no="A-1002", roll_no="2", guardian=None, guardian_id=family_id),
    )
    assert younger.status_code == 201, younger.text
    young = younger.json()["student"]
    assert young["guardian"]["id"] == family_id
    assert {c["id"] for c in young["guardian"]["children"]} == {older["id"], young["id"]}

    sibs = await client.get(f"{API}/students/{young['id']}/siblings", headers=superadmin_headers)
    assert [s["id"] for s in sibs.json()] == [older["id"]]

    search = await client.get(
        f"{API}/guardians", headers=superadmin_headers, params={"q": "A-1002"}
    )
    assert family_id in [g["id"] for g in search.json()["items"]]

    patched = await client.patch(
        f"{API}/guardians/{family_id}",
        headers=superadmin_headers,
        json={"mother_name": "Meera", "guardian_email": "family@example.com"},
    )
    assert patched.json()["mother_name"] == "Meera"

    separated = await client.post(
        f"{API}/students/{young['id']}/guardian/separate", headers=superadmin_headers
    )
    assert separated.status_code == 200
    new_family = separated.json()["guardian"]
    assert new_family["id"] != family_id
    assert new_family["mother_name"] == "Meera"
    again = await client.post(
        f"{API}/students/{young['id']}/guardian/separate", headers=superadmin_headers
    )
    assert again.status_code == 409

    relinked = await client.put(
        f"{API}/students/{young['id']}/guardian",
        headers=superadmin_headers,
        json={"guardian_id": family_id},
    )
    assert relinked.json()["guardian"]["id"] == family_id
    # the orphaned copy is retired
    assert (
        await client.get(f"{API}/guardians/{new_family['id']}", headers=superadmin_headers)
    ).status_code == 404


async def test_create_logins_and_reset_password(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers
):
    kid = await factory.student(admission_no="LOG-1")
    await factory.guardian(children=[kid])
    created = await client.post(
        f"{API}/students/{kid.id}/logins",
        headers=superadmin_headers,
        json={"student": True, "parent": True},
    )
    assert created.status_code == 200
    creds = {c["kind"]: c for c in created.json()["credentials"]}
    assert creds["student"]["username"] == "log-1"
    assert creds["parent"]["username"] == "plog-1"
    repeat = await client.post(
        f"{API}/students/{kid.id}/logins",
        headers=superadmin_headers,
        json={"student": True, "parent": True},
    )
    assert all(
        c["created"] is False and c["password"] is None for c in repeat.json()["credentials"]
    )

    reset = await client.post(
        f"{API}/students/{kid.id}/logins/reset-password",
        headers=superadmin_headers,
        json={"target": "parent"},
    )
    assert reset.status_code == 200
    new_password = reset.json()["password"]
    assert new_password != creds["parent"]["password"]
    login = await client.post(
        f"{API}/auth/login", json={"username": "plog-1", "password": new_password}
    )
    assert login.status_code == 200
    assert login.json()["user"]["children"][0]["student_id"] == kid.id

    orphan = await factory.student()
    no_login = await client.post(
        f"{API}/students/{orphan.id}/logins/reset-password",
        headers=superadmin_headers,
        json={"target": "student"},
    )
    assert no_login.status_code == 404
    bad_target = await client.post(
        f"{API}/students/{orphan.id}/logins/reset-password",
        headers=superadmin_headers,
        json={"target": "teacher"},
    )
    assert bad_target.status_code == 422


async def test_photo_documents_timeline(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers, headers_for
):
    kid = await factory.student()
    photo = await client.post(
        f"{API}/students/{kid.id}/photo",
        headers=superadmin_headers,
        files={"file": ("me.png", PNG_BYTES, "image/png")},
    )
    assert photo.status_code == 200, photo.text
    url = photo.json()["photo_url"]
    assert "/files/signed/" in url
    served = await client.get(url.replace("http://testserver", ""))
    assert served.status_code == 200
    not_image = await client.post(
        f"{API}/students/{kid.id}/photo",
        headers=superadmin_headers,
        files={"file": ("x.pdf", PDF_BYTES, "application/pdf")},
    )
    assert not_image.status_code == 422

    doc = await client.post(
        f"{API}/students/{kid.id}/documents",
        headers=superadmin_headers,
        data={"title": "Birth certificate"},
        files={"file": ("birth.pdf", PDF_BYTES, "application/pdf")},
    )
    assert doc.status_code == 201, doc.text
    docs = await client.get(f"{API}/students/{kid.id}/documents", headers=superadmin_headers)
    assert [d["title"] for d in docs.json()] == ["Birth certificate"]
    other = await factory.student()
    wrong_owner = await client.delete(
        f"{API}/students/{other.id}/documents/{doc.json()['id']}", headers=superadmin_headers
    )
    assert wrong_owner.status_code == 404
    removed = await client.delete(
        f"{API}/students/{kid.id}/documents/{doc.json()['id']}", headers=superadmin_headers
    )
    assert removed.status_code == 204

    entry = await client.post(
        f"{API}/students/{kid.id}/timeline",
        headers=superadmin_headers,
        data={
            "title": "Won chess cup",
            "entry_date": "2025-01-10",
            "is_visible_to_student": "true",
        },
        files={"file": ("cup.png", PNG_BYTES, "image/png")},
    )
    assert entry.status_code == 201, entry.text
    assert entry.json()["file_name"] == "cup.png"
    edited = await client.patch(
        f"{API}/students/{kid.id}/timeline/{entry.json()['id']}",
        headers=superadmin_headers,
        json={"title": "Won the chess cup"},
    )
    assert edited.json()["title"] == "Won the chess cup"
    timeline_viewer = await headers_for("student_timeline:view")
    listed = await client.get(f"{API}/students/{kid.id}/timeline", headers=timeline_viewer)
    assert len(listed.json()) == 1
    denied = await client.delete(
        f"{API}/students/{kid.id}/timeline/{entry.json()['id']}", headers=timeline_viewer
    )
    assert denied.status_code == 403
    gone = await client.delete(
        f"{API}/students/{kid.id}/timeline/{entry.json()['id']}", headers=superadmin_headers
    )
    assert gone.status_code == 204
    no_title = await client.post(
        f"{API}/students/{kid.id}/timeline",
        headers=superadmin_headers,
        data={"title": "", "entry_date": "2025-01-10"},
    )
    assert no_title.status_code == 422
