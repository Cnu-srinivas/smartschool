"""Issue, return, renew, lost and fines."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from httpx import AsyncClient

from app.modules.library.models import LibraryMemberType
from tests.factories import Factory
from tests.modules.library.conftest import API, LibFactory

LOANS = f"{API}/library/loans"
DESK = ("book_issue_return:view", "book_issue_return:add", "book_issue_return:edit")


async def test_issue_and_return_on_time(
    client: AsyncClient, headers_for: Any, lib: LibFactory, superadmin_headers: Any
) -> None:
    await lib.policy(loan_days=7, fine_per_day="2.00")
    book, copies = await lib.book(copies=2, title="Chemistry")
    member = await lib.student_member()
    headers = await headers_for(*DESK)
    today = await lib.today()

    r = await client.post(
        LOANS, headers=headers, json={"member_id": member.id, "copy_id": copies[0].id}
    )
    assert r.status_code == 201, r.text
    loan = r.json()
    assert loan["due_on"] == (today + timedelta(days=7)).isoformat()
    assert loan["status"] == "issued"
    assert loan["book_title"] == "Chemistry"
    assert loan["fine_estimate"] == "0.00"
    assert loan["issued_by"]

    detail = await client.get(
        f"{API}/library/books/{book.id}", headers=await headers_for("book:view")
    )
    assert detail.json()["available_copies"] == 1
    assert detail.json()["issued_copies"] == 1

    back = await client.post(f"{LOANS}/{loan['id']}/return", headers=headers, json={})
    assert back.status_code == 200
    assert back.json()["status"] == "returned"
    assert back.json()["fines"] == []
    again = await client.post(f"{LOANS}/{loan['id']}/return", headers=headers, json={})
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "loan_closed"

    logs = await client.get(
        f"{API}/audit-logs",
        headers=superadmin_headers,
        params={"entity_type": "library_loan", "entity_id": str(loan["id"])},
    )
    assert {e["action"] for e in logs.json()["items"]} == {"issue", "return"}


async def test_issue_by_code_and_rules(
    client: AsyncClient, headers_for: Any, lib: LibFactory, factory: Factory
) -> None:
    await lib.policy(max_books=1)
    _, copies = await lib.book(copies=2)
    other_book, other_copies = await lib.book()
    member = await lib.student_member()
    headers = await headers_for(*DESK)

    by_code = await client.post(
        LOANS, headers=headers, json={"member_id": member.id, "code": copies[0].accession_no}
    )
    assert by_code.status_code == 201
    busy = await client.post(
        LOANS, headers=headers, json={"member_id": (await lib.student_member()).id,
                                     "copy_id": copies[0].id}
    )  # fmt: skip
    assert busy.status_code == 409
    assert busy.json()["error"]["code"] == "copy_not_available"
    limit = await client.post(
        LOANS, headers=headers, json={"member_id": member.id, "copy_id": other_copies[0].id}
    )
    assert limit.status_code == 409
    assert limit.json()["error"]["code"] == "loan_limit_reached"

    staff_member = await lib.staff_member()
    await lib.policy(LibraryMemberType.STAFF, max_books=5, card_prefix="LT")
    first = await client.post(
        LOANS, headers=headers, json={"member_id": staff_member.id, "copy_id": other_copies[0].id}
    )
    assert first.status_code == 201
    same_title = await client.post(
        LOANS, headers=headers, json={"member_id": staff_member.id, "copy_id": copies[1].id}
    )
    assert same_title.status_code == 201  # different title from other_book
    _ = other_book

    suspended = await lib.student_member(is_active=False)
    r = await client.post(
        LOANS, headers=headers, json={"member_id": suspended.id, "copy_id": copies[1].id}
    )
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "member_inactive"
    disabled_kid = await factory.student(is_active=False)
    inactive_person = await lib.student_member(disabled_kid)
    r = await client.post(
        LOANS, headers=headers, json={"member_id": inactive_person.id, "copy_id": copies[1].id}
    )
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "member_inactive"

    unknown = await client.post(LOANS, headers=headers, json={"member_id": member.id, "code": "??"})
    assert unknown.status_code == 404
    both = await client.post(
        LOANS, headers=headers, json={"member_id": member.id, "copy_id": 1, "code": "x"}
    )
    assert both.status_code == 422
    past = await client.post(
        LOANS,
        headers=headers,
        json={
            "member_id": (await lib.student_member()).id,
            "copy_id": (await lib.book())[1][0].id,
            "due_on": (await lib.today() - timedelta(days=1)).isoformat(),
        },
    )
    assert past.status_code == 422


async def test_same_member_cannot_borrow_two_copies_of_a_title(
    client: AsyncClient, headers_for: Any, lib: LibFactory
) -> None:
    _, copies = await lib.book(copies=2)
    member = await lib.student_member()
    headers = await headers_for(*DESK)
    assert (
        await client.post(
            LOANS, headers=headers, json={"member_id": member.id, "copy_id": copies[0].id}
        )
    ).status_code == 201
    r = await client.post(
        LOANS, headers=headers, json={"member_id": member.id, "copy_id": copies[1].id}
    )
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "already_borrowed"


async def test_overdue_return_computes_capped_fine(
    client: AsyncClient, headers_for: Any, lib: LibFactory
) -> None:
    await lib.policy(fine_per_day="1.50", max_fine="6.00")
    _, copies = await lib.book()
    member = await lib.student_member()
    loan = await lib.loan(member, copies[0], issued_days_ago=20, due_days_ago=3)
    headers = await headers_for(*DESK)

    listed = await client.get(LOANS, headers=headers, params={"overdue": "true"})
    row = next(item for item in listed.json()["items"] if item["id"] == loan.id)
    assert row["days_overdue"] == 3
    assert row["fine_estimate"] == "4.50"

    # Back-dated return one day after the due date: 1 day late.
    returned_on = (await lib.today() - timedelta(days=2)).isoformat()
    r = await client.post(
        f"{LOANS}/{loan.id}/return", headers=headers, json={"returned_on": returned_on}
    )
    assert r.status_code == 200
    assert r.json()["days_overdue"] == 1
    assert [(f["reason"], f["amount"]) for f in r.json()["fines"]] == [("overdue", "1.50")]

    capped = await lib.loan(member, (await lib.book())[1][0], issued_days_ago=40, due_days_ago=30)
    r = await client.post(f"{LOANS}/{capped.id}/return", headers=headers, json={})
    assert [(f["reason"], f["amount"]) for f in r.json()["fines"]] == [("overdue", "6.00")]

    member_detail = await client.get(f"{API}/library/members/{member.id}", headers=headers)
    assert member_detail.json()["unpaid_fines"] == "7.50"


async def test_return_validation_and_damage(
    client: AsyncClient, headers_for: Any, lib: LibFactory
) -> None:
    book, copies = await lib.book()
    member = await lib.student_member()
    loan = await lib.loan(member, copies[0], issued_days_ago=5, due_days_ago=-5)
    headers = await headers_for(*DESK)
    future = await client.post(
        f"{LOANS}/{loan.id}/return",
        headers=headers,
        json={"returned_on": (await lib.today() + timedelta(days=1)).isoformat()},
    )
    assert future.status_code == 422
    early = await client.post(
        f"{LOANS}/{loan.id}/return",
        headers=headers,
        json={"returned_on": (await lib.today() - timedelta(days=6)).isoformat()},
    )
    assert early.status_code == 422
    damaged = await client.post(
        f"{LOANS}/{loan.id}/return",
        headers=headers,
        json={"condition": "damaged", "damage_charge": "12.00", "note": "Torn"},
    )
    assert damaged.status_code == 200
    assert [(f["reason"], f["amount"]) for f in damaged.json()["fines"]] == [("damaged", "12.00")]
    detail = await client.get(
        f"{API}/library/books/{book.id}", headers=await headers_for("book:view")
    )
    assert detail.json()["copies"][0]["status"] == "damaged"

    viewer = await headers_for("book_issue_return:view")
    denied = await client.post(f"{LOANS}/{loan.id}/return", headers=viewer, json={})
    assert denied.status_code == 403
    missing = await client.post(f"{LOANS}/999999/return", headers=headers, json={})
    assert missing.status_code == 404


async def test_renew(client: AsyncClient, headers_for: Any, lib: LibFactory) -> None:
    await lib.policy(loan_days=7, max_renewals=1)
    _, copies = await lib.book(copies=2)
    member = await lib.student_member()
    headers = await headers_for(*DESK)
    loan = (
        await client.post(
            LOANS, headers=headers, json={"member_id": member.id, "copy_id": copies[0].id}
        )
    ).json()
    r = await client.post(f"{LOANS}/{loan['id']}/renew", headers=headers, json={})
    assert r.status_code == 200
    assert r.json()["renew_count"] == 1
    assert r.json()["due_on"] == (await lib.today() + timedelta(days=14)).isoformat()
    limit = await client.post(f"{LOANS}/{loan['id']}/renew", headers=headers, json={})
    assert limit.status_code == 409
    assert limit.json()["error"]["code"] == "renewal_limit_reached"

    overdue = await lib.loan(await lib.student_member(), copies[1], due_days_ago=1)
    late = await client.post(f"{LOANS}/{overdue.id}/renew", headers=headers, json={})
    assert late.status_code == 409
    assert late.json()["error"]["code"] == "loan_overdue"


async def test_lost_charges_price_and_fines_settle(
    client: AsyncClient, headers_for: Any, lib: LibFactory, superadmin_headers: Any
) -> None:
    await lib.policy(fine_per_day="1.00")
    book, copies = await lib.book(price="25.00")
    member = await lib.student_member()
    loan = await lib.loan(member, copies[0], issued_days_ago=10, due_days_ago=2)
    headers = await headers_for(*DESK)
    r = await client.post(f"{LOANS}/{loan.id}/lost", headers=headers, json={})
    assert r.status_code == 200
    assert r.json()["status"] == "lost"
    fines = sorted((f["reason"], f["amount"]) for f in r.json()["fines"])
    assert fines == [("lost", "25.00"), ("overdue", "2.00")]
    detail = await client.get(
        f"{API}/library/books/{book.id}", headers=await headers_for("book:view")
    )
    assert detail.json()["copies"][0]["status"] == "lost"
    assert detail.json()["total_copies"] == 0  # lost copies are out of circulation

    listed = await client.get(
        f"{API}/library/fines", headers=headers, params={"member_id": member.id, "status": "unpaid"}
    )
    assert listed.json()["total"] == 2
    by_reason = {f["reason"]: f["id"] for f in listed.json()["items"]}
    paid = await client.post(
        f"{API}/library/fines/{by_reason['lost']}/pay", headers=headers, json={"note": "Cash"}
    )
    assert paid.status_code == 200
    assert paid.json()["status"] == "paid"
    assert paid.json()["settled_on"] == (await lib.today()).isoformat()
    twice = await client.post(
        f"{API}/library/fines/{by_reason['lost']}/pay", headers=headers, json={}
    )
    assert twice.status_code == 409
    assert twice.json()["error"]["code"] == "fine_settled"
    no_reason = await client.post(
        f"{API}/library/fines/{by_reason['overdue']}/waive", headers=headers, json={}
    )
    assert no_reason.status_code == 422
    waived = await client.post(
        f"{API}/library/fines/{by_reason['overdue']}/waive",
        headers=headers,
        json={"reason": "First time"},
    )
    assert waived.status_code == 200
    assert waived.json()["status"] == "waived"
    viewer = await headers_for("book_issue_return:view")
    assert (
        await client.post(
            f"{API}/library/fines/{by_reason['overdue']}/pay", headers=viewer, json={}
        )
    ).status_code == 403
    logs = await client.get(
        f"{API}/audit-logs",
        headers=superadmin_headers,
        params={"entity_type": "library_fine", "entity_id": str(by_reason["lost"])},
    )
    assert logs.json()["total"] == 1


async def test_loans_list_filters_and_permissions(
    client: AsyncClient, headers_for: Any, lib: LibFactory
) -> None:
    _, copies = await lib.book(title="Unique Title Q")
    member = await lib.student_member()
    await lib.loan(member, copies[0])
    viewer = await headers_for("book_issue_return:view")
    r = await client.get(LOANS, headers=viewer, params={"q": "unique title q", "status": "issued"})
    assert r.status_code == 200
    assert r.json()["total"] == 1
    assert (await client.get(LOANS, headers=await headers_for("book:view"))).status_code == 403
    issue_denied = await client.post(
        LOANS, headers=viewer, json={"member_id": member.id, "copy_id": copies[0].id}
    )
    assert issue_denied.status_code == 403
    bad_status = await client.get(LOANS, headers=viewer, params={"status": "nope"})
    assert bad_status.status_code == 422
