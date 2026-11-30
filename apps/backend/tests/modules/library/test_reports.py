"""Library reports (JSON + CSV)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from httpx import AsyncClient

from app.modules.library.models import LibraryCopyStatus
from tests.factories import Factory
from tests.modules.library.conftest import API, LibFactory

REPORTS = f"{API}/library/reports"


async def _setup(lib: LibFactory, factory: Factory) -> dict[str, Any]:
    await lib.policy(fine_per_day="1.00")
    kid = await factory.student(first_name="Rita")
    cs = await factory.class_section("Class 7", "B")
    await factory.enrollment(kid, class_section=cs)
    student = await lib.student_member(kid)
    staff = await lib.staff_member()
    book, copies = await lib.book(title="Report Book", copies=3, subject="Art")
    overdue = await lib.loan(student, copies[0], issued_days_ago=10, due_days_ago=4)
    current = await lib.loan(staff, copies[1], issued_days_ago=2, due_days_ago=-5)
    copies[2].status = LibraryCopyStatus.DAMAGED
    await lib.db.flush()
    return {"book": book, "overdue": overdue, "current": current, "cs": cs}


async def test_issued_and_due_reports(
    client: AsyncClient, headers_for: Any, lib: LibFactory, factory: Factory
) -> None:
    data = await _setup(lib, factory)
    today = await lib.today()
    issued = await client.get(
        f"{REPORTS}/issued",
        headers=await headers_for("book_issue_report:view"),
        params={"date_from": (today - timedelta(days=30)).isoformat(), "q": "Report Book"},
    )
    assert issued.status_code == 200
    assert {r["loan_id"] for r in issued.json()["items"]} == {
        data["overdue"].id,
        data["current"].id,
    }
    student_only = await client.get(
        f"{REPORTS}/issued",
        headers=await headers_for("book_issue_report:view"),
        params={"member_type": "student", "q": "Report Book"},
    )
    row = student_only.json()["items"][0]
    assert row["class_section"] == data["cs"].label
    assert row["fine_estimate"] == "4.00"

    due = await client.get(
        f"{REPORTS}/due",
        headers=await headers_for("book_due_report:view"),
        params={"overdue_only": "true", "q": "Report Book"},
    )
    assert [r["loan_id"] for r in due.json()["items"]] == [data["overdue"].id]
    assert due.json()["items"][0]["days_overdue"] == 4

    csv = await client.get(
        f"{REPORTS}/due",
        headers=await headers_for("book_due_report:view"),
        params={"format": "csv", "q": "Report Book"},
    )
    assert csv.status_code == 200
    assert csv.headers["content-type"].startswith("text/csv")
    assert 'filename="library-due-report.csv"' in csv.headers["content-disposition"]
    lines = csv.text.lstrip("﻿").strip().splitlines()
    assert lines[0].startswith("Book,Author")
    assert len(lines) == 3

    bad_range = await client.get(
        f"{REPORTS}/issued",
        headers=await headers_for("book_issue_report:view"),
        params={"date_from": today.isoformat(), "date_to": (today - timedelta(days=1)).isoformat()},
    )
    assert bad_range.status_code == 422


async def test_history_and_inventory_reports(
    client: AsyncClient, headers_for: Any, lib: LibFactory, factory: Factory
) -> None:
    data = await _setup(lib, factory)
    returned = await client.post(
        f"{API}/library/loans/{data['overdue'].id}/return",
        headers=await headers_for("book_issue_return:edit"),
        json={},
    )
    assert returned.status_code == 200
    history = await client.get(
        f"{REPORTS}/history",
        headers=await headers_for("book_issue_return_report:view"),
        params={"status": "returned", "q": "Report Book"},
    )
    rows = history.json()["items"]
    assert [r["loan_id"] for r in rows] == [data["overdue"].id]
    assert rows[0]["fines_charged"] == "4.00"
    assert rows[0]["fine_estimate"] == "0.00"

    inventory = await client.get(
        f"{REPORTS}/inventory",
        headers=await headers_for("book_inventory_report:view"),
        params={"subject": "art", "q": "Report Book"},
    )
    row = inventory.json()["items"][0]
    assert (row["total_copies"], row["available"], row["issued"], row["damaged"]) == (3, 1, 1, 1)
    csv = await client.get(
        f"{REPORTS}/inventory",
        headers=await headers_for("book_inventory_report:view"),
        params={"format": "csv", "q": "Report Book"},
    )
    assert "attachment" in csv.headers["content-disposition"]
    assert "Report Book" in csv.text


async def test_report_permissions(client: AsyncClient, headers_for: Any) -> None:
    other = await headers_for("book_issue_report:view")
    for path in ("due", "history", "inventory"):
        r = await client.get(f"{REPORTS}/{path}", headers=other)
        assert r.status_code == 403, path
    assert (
        await client.get(f"{REPORTS}/issued", headers=await headers_for("book_due_report:view"))
    ).status_code == 403
    bad_format = await client.get(f"{REPORTS}/issued", headers=other, params={"format": "pdf"})
    assert bad_format.status_code == 422
