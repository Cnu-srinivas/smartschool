"""Members, candidates and borrowing policies."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from httpx import AsyncClient

from app.modules.library.models import LibraryFine, LibraryFineReason, LibraryMemberType
from tests.factories import Factory
from tests.modules.library.conftest import API, LibFactory

MEMBERS = f"{API}/library/members"


async def test_add_student_member_with_generated_card(
    client: AsyncClient, headers_for: Any, factory: Factory, superadmin_headers: dict[str, str]
) -> None:
    kid = await factory.student(first_name="Ann", last_name="Lee")
    cs = await factory.class_section("Class 5", "A")
    await factory.enrollment(kid, class_section=cs)
    headers = await headers_for("library_member_student:add", "library_member_student:view")

    candidates = await client.get(
        f"{MEMBERS}/student-candidates", headers=headers, params={"class_section_id": cs.id}
    )
    assert candidates.status_code == 200
    assert [c["student_id"] for c in candidates.json()["items"]] == [kid.id]
    assert candidates.json()["items"][0]["member_id"] is None

    r = await client.post(f"{MEMBERS}/students", headers=headers, json={"student_id": kid.id})
    assert r.status_code == 201, r.text
    member = r.json()
    assert member["card_no"] == f"LS{member['id']:05d}"
    assert member["full_name"] == "Ann Lee"
    assert member["class_section"] == cs.label
    assert member["member_code"] == kid.admission_no

    again = await client.post(f"{MEMBERS}/students", headers=headers, json={"student_id": kid.id})
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "already_member"

    listed = await client.get(
        f"{MEMBERS}/students", headers=headers, params={"class_section_id": cs.id, "q": "ann"}
    )
    assert [m["id"] for m in listed.json()["items"]] == [member["id"]]
    candidates = await client.get(
        f"{MEMBERS}/student-candidates", headers=headers, params={"q": kid.admission_no}
    )
    assert candidates.json()["items"][0]["member_id"] == member["id"]

    logs = await client.get(
        f"{API}/audit-logs",
        headers=superadmin_headers,
        params={"entity_type": "library_member", "entity_id": str(member["id"])},
    )
    assert logs.json()["total"] == 1


async def test_add_staff_member_and_card_rules(
    client: AsyncClient, headers_for: Any, factory: Factory, lib: LibFactory
) -> None:
    await lib.student_member(card_no="CARD-1")
    staff = await factory.staff(first_name="Maria")
    headers = await headers_for("library_member_staff:add", "library_member_staff:view")
    taken = await client.post(
        f"{MEMBERS}/staff", headers=headers, json={"staff_id": staff.id, "card_no": "card-1"}
    )
    assert taken.status_code == 409
    assert taken.json()["error"]["code"] == "card_no_taken"
    r = await client.post(
        f"{MEMBERS}/staff", headers=headers, json={"staff_id": staff.id, "card_no": "T-77"}
    )
    assert r.status_code == 201
    assert r.json()["card_no"] == "T-77"
    assert r.json()["member_type"] == "staff"

    cands = await client.get(f"{MEMBERS}/staff-candidates", headers=headers, params={"q": "maria"})
    assert cands.json()["items"][0]["member_id"] == r.json()["id"]

    disabled = await factory.staff(is_active=False)
    inactive = await client.post(
        f"{MEMBERS}/staff", headers=headers, json={"staff_id": disabled.id}
    )
    assert inactive.status_code == 422
    assert inactive.json()["error"]["code"] == "person_inactive"
    missing = await client.post(f"{MEMBERS}/staff", headers=headers, json={"staff_id": 999999})
    assert missing.status_code == 404
    bad = await client.post(f"{MEMBERS}/staff", headers=headers, json={"staff_id": "x"})
    assert bad.status_code == 422


async def test_member_permissions_are_per_type(
    client: AsyncClient, headers_for: Any, factory: Factory, lib: LibFactory
) -> None:
    student_admin = await headers_for("library_member_student:add", "library_member_student:view")
    staff = await factory.staff()
    denied = await client.post(
        f"{MEMBERS}/staff", headers=student_admin, json={"staff_id": staff.id}
    )
    assert denied.status_code == 403
    assert (await client.get(f"{MEMBERS}/staff", headers=student_admin)).status_code == 403
    assert (await client.get(MEMBERS, headers=student_admin)).status_code == 403  # issue desk

    staff_member = await lib.staff_member()
    patch = await client.patch(
        f"{MEMBERS}/{staff_member.id}", headers=student_admin, json={"is_active": False}
    )
    assert patch.status_code == 403
    detail = await client.get(f"{MEMBERS}/{staff_member.id}", headers=student_admin)
    assert detail.status_code == 403


async def test_update_and_detail(client: AsyncClient, headers_for: Any, lib: LibFactory) -> None:
    member = await lib.student_member()
    headers = await headers_for("library_member_student:add", "book_issue_return:view")
    r = await client.patch(
        f"{MEMBERS}/{member.id}", headers=headers, json={"is_active": False, "card_no": "NEW-9"}
    )
    assert r.status_code == 200
    assert r.json()["is_active"] is False
    assert r.json()["card_no"] == "NEW-9"
    detail = await client.get(f"{MEMBERS}/{member.id}", headers=headers)
    assert detail.status_code == 200
    body = detail.json()
    assert body["can_borrow"] is False
    assert body["blocked_reason"] == "membership_suspended"
    assert body["policy"]["member_type"] == "student"
    assert body["policy"]["is_default"] is True
    empty = await client.patch(f"{MEMBERS}/{member.id}", headers=headers, json={"card_no": ""})
    assert empty.status_code == 422


async def test_surrender_rules(
    client: AsyncClient, headers_for: Any, lib: LibFactory, db: Any
) -> None:
    member = await lib.student_member()
    _, copies = await lib.book()
    loan = await lib.loan(member, copies[0])
    headers = await headers_for("library_member_student:delete", "book_issue_return:view")
    blocked = await client.delete(f"{MEMBERS}/{member.id}", headers=headers)
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "member_has_loans"

    returned = await client.post(
        f"{API}/library/loans/{loan.id}/return",
        headers=await headers_for("book_issue_return:edit"),
        json={},
    )
    assert returned.status_code == 200
    db.add(
        LibraryFine(
            loan_id=loan.id, member_id=member.id, reason=LibraryFineReason.DAMAGED,
            amount=Decimal("3.00"),
        )
    )  # fmt: skip
    await db.flush()
    fines = await client.delete(f"{MEMBERS}/{member.id}", headers=headers)
    assert fines.status_code == 409
    assert fines.json()["error"]["code"] == "member_has_fines"

    clean = await lib.student_member()
    ok = await client.delete(f"{MEMBERS}/{clean.id}", headers=headers)
    assert ok.status_code == 204
    assert (await client.get(f"{MEMBERS}/{clean.id}", headers=headers)).status_code == 404
    wrong_type = await lib.staff_member()
    denied = await client.delete(f"{MEMBERS}/{wrong_type.id}", headers=headers)
    assert denied.status_code == 403


async def test_policies(client: AsyncClient, headers_for: Any, superadmin_headers: Any) -> None:
    viewer = await headers_for("book_issue_return:view")
    listed = await client.get(f"{API}/library/policies", headers=viewer)
    assert listed.status_code == 200
    assert {p["member_type"] for p in listed.json()} == {"student", "staff"}
    body = {
        "max_books": 4,
        "loan_days": 10,
        "max_renewals": 2,
        "fine_per_day": "1.50",
        "max_fine": "30.00",
        "card_prefix": "STU",
    }
    denied = await client.put(f"{API}/library/policies/student", headers=viewer, json=body)
    assert denied.status_code == 403
    editor = await headers_for("book_issue_return:edit")
    r = await client.put(f"{API}/library/policies/student", headers=editor, json=body)
    assert r.status_code == 200
    assert r.json()["fine_per_day"] == "1.50"
    assert r.json()["is_default"] is False
    again = await client.put(
        f"{API}/library/policies/student", headers=editor, json={**body, "max_books": 6}
    )
    assert again.json()["max_books"] == 6
    bad = await client.put(
        f"{API}/library/policies/student", headers=editor, json={**body, "loan_days": 0}
    )
    assert bad.status_code == 422
    unknown = await client.put(f"{API}/library/policies/alien", headers=editor, json=body)
    assert unknown.status_code == 422
    logs = await client.get(
        f"{API}/audit-logs",
        headers=superadmin_headers,
        params={"entity_type": "library_policy", "entity_id": LibraryMemberType.STUDENT.value},
    )
    assert logs.json()["total"] == 2


async def test_module_switched_off(client: AsyncClient, headers_for: Any, db: Any) -> None:
    from sqlalchemy import select

    from app.modules.settings.models import SchoolSettings

    row = (await db.execute(select(SchoolSettings))).scalar_one()
    row.modules = {**(row.modules or {}), "library": False}
    await db.flush()
    r = await client.get(f"{API}/library/books", headers=await headers_for("book:view"))
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "module_disabled"
    unauth = await client.get(f"{API}/library/books")
    assert unauth.status_code == 401
