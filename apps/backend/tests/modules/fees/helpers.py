"""Builders shared by the fees / payments / finance tests."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import httpx

from app.modules.academic_years.models import AcademicYear
from app.modules.core_academics.models import ClassSection
from app.modules.core_students.models import Enrollment, Student
from app.modules.users.models import User
from tests.factories import Factory, auth_headers

API = "/api/v1"


@dataclass
class Setup:
    admin: User
    headers: dict[str, str]
    year: AcademicYear
    cs: ClassSection
    student: Student
    enrollment: Enrollment
    structure: dict[str, Any]
    invoice: dict[str, Any]
    type_ids: list[int]


async def make_types(client: httpx.AsyncClient, headers: dict[str, str], *names: str) -> list[int]:
    ids = []
    for name in names:
        r = await client.post(
            f"{API}/fee-types", json={"name": name, "code": name.upper()[:10]}, headers=headers
        )
        assert r.status_code == 201, r.text
        ids.append(r.json()["id"])
    return ids


async def make_group(client: httpx.AsyncClient, headers: dict[str, str], name: str) -> int:
    r = await client.post(f"{API}/fee-groups", json={"name": name}, headers=headers)
    assert r.status_code == 201, r.text
    return int(r.json()["id"])


async def make_structure(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    group_id: int,
    cs_id: int,
    lines: list[dict[str, Any]],
) -> dict[str, Any]:
    r = await client.post(
        f"{API}/fee-structures",
        json={"fee_group_id": group_id, "class_section_id": cs_id, "lines": lines},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    return dict(r.json())


async def assign(
    client: httpx.AsyncClient, headers: dict[str, str], structure_id: int, **extra: Any
) -> dict[str, Any]:
    r = await client.post(
        f"{API}/fee-assignments", json={"fee_structure_id": structure_id, **extra}, headers=headers
    )
    assert r.status_code == 200, r.text
    return dict(r.json())


async def build(
    client: httpx.AsyncClient,
    factory: Factory,
    *,
    amounts: tuple[str, ...] = ("1000.00", "500.00"),
    due: date | None = None,
    fine_rule: dict[str, Any] | None = None,
) -> Setup:
    """Superadmin + one student enrolled in a class-section with an assigned structure."""
    admin = await factory.user(superadmin=True)
    headers = auth_headers(admin)
    year = await factory.current_academic_year()
    cs = await factory.class_section()
    student = await factory.student(first_name="Asha", email="asha@example.com")
    enrollment = await factory.enrollment(student, year=year, class_section=cs, roll_no="1")
    names = [f"Fee{i}x{factory_seq()}" for i in range(len(amounts))]
    type_ids = await make_types(client, headers, *names)
    group_id = await make_group(client, headers, f"Group {factory_seq()}")
    due_date = due or (date.today() + timedelta(days=30))
    lines = [
        {
            "fee_type_id": tid,
            "amount": amt,
            "due_date": due_date.isoformat(),
            "fine_rule": fine_rule or {"kind": "none"},
        }
        for tid, amt in zip(type_ids, amounts, strict=True)
    ]
    structure = await make_structure(client, headers, group_id, cs.id, lines)
    result = await assign(client, headers, structure["id"])
    assert result["created"] == 1
    r = await client.get(f"{API}/fee-invoices/{result['invoice_ids'][0]}", headers=headers)
    return Setup(admin, headers, year, cs, student, enrollment, structure, r.json(), type_ids)


_counter = [0]


def factory_seq() -> int:
    _counter[0] += 1
    return _counter[0]


def line_ids(invoice: dict[str, Any]) -> list[int]:
    return [line["id"] for line in invoice["lines"]]


async def collect(
    client: httpx.AsyncClient,
    headers: dict[str, str],
    student_id: int,
    allocations: list[dict[str, Any]],
    **extra: Any,
) -> httpx.Response:
    body = {"student_id": student_id, "method": "cash", "allocations": allocations, **extra}
    return await client.post(f"{API}/fee-payments", json=body, headers=headers)


def money(value: str) -> Decimal:
    return Decimal(value)
