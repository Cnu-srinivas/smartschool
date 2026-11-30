"""Payroll: salary structures, preview, idempotent generation, lifecycle, PDF, report."""

from __future__ import annotations

from datetime import date
from typing import Any

import httpx
import pytest

from app.core.pdf import render_html
from app.modules.hr import payroll_service
from app.modules.hr.models import CalcType, ComponentKind, LeaveStatus
from tests.factories import Factory, auth_headers
from tests.modules.hr.conftest import API, HrFactory, error_code

# June 2026: 22 working days with a Sat/Sun weekend.
YEAR, MONTH = 2026, 6


@pytest.fixture(autouse=True)
def fake_pdf(monkeypatch: pytest.MonkeyPatch) -> None:
    """WeasyPrint needs system Pango; render the HTML (catches template errors) and fake the PDF."""

    async def _render(template: str, context: dict[str, Any]) -> bytes:
        html = render_html(template, context)
        return b"%PDF-1.7 fake\n" + html.encode()

    monkeypatch.setattr(payroll_service, "render_pdf", _render)


async def paid_staff(hr: HrFactory, basic: str = "22000.00", **fields: Any) -> Any:
    staff = await hr.staff(basic_salary=basic, **fields)
    await hr.component(staff, "HRA", ComponentKind.EARNING, CalcType.PERCENT_OF_BASIC, "10")
    await hr.component(staff, "PF", ComponentKind.DEDUCTION, CalcType.FIXED, "200")
    return staff


async def test_salary_structure_get_and_replace(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], hr: HrFactory, headers_for: Any
) -> None:
    staff = await hr.staff(basic_salary="1000.00")
    body = {
        "basic_salary": "1500.00",
        "components": [
            {"name": "DA", "kind": "earning", "calc_type": "percent_of_basic", "value": "20"},
            {"name": "Loan", "kind": "deduction", "calc_type": "fixed", "value": "50"},
        ],
    }
    res = await client.put(
        f"{API}/staff/{staff.id}/salary-structure", json=body, headers=superadmin_headers
    )
    assert res.status_code == 200, res.text
    assert res.json()["basic_salary"] == "1500.00"
    assert [c["name"] for c in res.json()["components"]] == ["DA", "Loan"]
    got = await client.get(f"{API}/staff/{staff.id}/salary-structure", headers=superadmin_headers)
    assert len(got.json()["components"]) == 2

    too_much = {
        "components": [
            {"name": "X", "kind": "earning", "calc_type": "percent_of_basic", "value": "150"}
        ]
    }
    assert (
        await client.put(
            f"{API}/staff/{staff.id}/salary-structure", json=too_much, headers=superadmin_headers
        )
    ).status_code == 422
    dup = {"components": [{"name": "X", "kind": "earning", "calc_type": "fixed", "value": "1"}] * 2}
    assert (
        await client.put(
            f"{API}/staff/{staff.id}/salary-structure", json=dup, headers=superadmin_headers
        )
    ).status_code == 422
    viewer = await headers_for("staff_payroll:view")
    assert (
        await client.put(f"{API}/staff/{staff.id}/salary-structure", json=body, headers=viewer)
    ).status_code == 403


async def test_preview_computes_on_server_with_lwp_and_tax(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], hr: HrFactory
) -> None:
    await hr.set_hr_settings(payroll_tax_percent="10")
    dep = await hr.department()
    staff = await paid_staff(hr, department_id=dep.id)
    lwp = await hr.leave_type(is_paid=False)
    paid = await hr.leave_type(is_paid=True)
    # Unpaid leave Fri 29 May - Tue 2 Jun: only Mon 1 + Tue 2 June count (2 days).
    await hr.leave(staff, lwp, date(2026, 5, 29), date(2026, 6, 2), 3)
    await hr.leave(staff, paid, date(2026, 6, 10), date(2026, 6, 10), 1)  # paid: no deduction
    await hr.leave(
        staff, lwp, date(2026, 6, 15), date(2026, 6, 15), 1, status=LeaveStatus.PENDING
    )  # ignored

    res = await client.post(
        f"{API}/payroll/preview",
        json={"year": YEAR, "month": MONTH, "department_id": dep.id},
        headers=superadmin_headers,
    )
    assert res.status_code == 200, res.text
    item = res.json()["items"][0]
    assert item["working_days"] == 22
    assert item["lwp_days"] == "2"
    assert item["gross"] == "24200.00"  # 22000 + 10% HRA
    assert item["lwp_deduction"] == "2200.00"  # 24200 / 22 * 2
    assert item["tax"] == "2200.00"  # 10% of 22000
    assert item["total_deductions"] == "4600.00"  # 200 + 2200 + 2200
    assert item["net"] == "19600.00"
    assert item["existing_payslip_id"] is None
    assert res.json()["total_net"] == "19600.00"


async def test_generate_is_idempotent_and_lifecycle(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], hr: HrFactory, db: Any
) -> None:
    a = await paid_staff(hr)
    b = await paid_staff(hr, basic="1000.00")
    disabled = await hr.staff(is_active=False, basic_salary="10")
    body = {"year": YEAR, "month": MONTH, "staff_ids": [a.id, b.id, disabled.id, 999999]}
    res = await client.post(f"{API}/payroll/generate", json=body, headers=superadmin_headers)
    assert res.status_code == 200, res.text
    out = res.json()
    assert len(out["created"]) == 2
    assert {s["reason"] for s in out["skipped"]} == {"staff_disabled", "not_found"}

    again = await client.post(f"{API}/payroll/generate", json=body, headers=superadmin_headers)
    assert again.json()["created"] == []
    assert {s["reason"] for s in again.json()["skipped"]} >= {"exists_draft"}

    # Change the structure, regenerate drafts: amounts follow the server computation.
    await client.put(
        f"{API}/staff/{b.id}/salary-structure",
        json={"basic_salary": "2000.00", "components": []},
        headers=superadmin_headers,
    )
    regen = await client.post(
        f"{API}/payroll/generate",
        json={**body, "regenerate_drafts": True},
        headers=superadmin_headers,
    )
    assert len(regen.json()["regenerated"]) == 2
    slips = await client.get(
        f"{API}/payslips",
        headers=superadmin_headers,
        params={"year": YEAR, "month": MONTH, "staff_id": b.id},
    )
    slip = slips.json()["items"][0]
    assert slip["net"] == "2000.00"
    assert slip["status"] == "draft"
    sid = slip["id"]

    detail = await client.get(f"{API}/payslips/{sid}", headers=superadmin_headers)
    assert detail.json()["lines"] == []
    pay_draft = await client.post(
        f"{API}/payslips/{sid}/pay",
        json={"payment_method": "cash", "paid_on": "2026-07-01"},
        headers=superadmin_headers,
    )
    assert pay_draft.status_code == 409

    fin = await client.post(
        f"{API}/payslips/bulk-finalize", json={"ids": out["created"]}, headers=superadmin_headers
    )
    assert sorted(fin.json()["done"]) == sorted(out["created"])
    twice = await client.post(f"{API}/payslips/{sid}/finalize", headers=superadmin_headers)
    assert twice.status_code == 409
    assert error_code(twice) == "invalid_status"

    regen2 = await client.post(
        f"{API}/payroll/generate",
        json={**body, "regenerate_drafts": True},
        headers=superadmin_headers,
    )
    assert regen2.json()["regenerated"] == []  # finalized payslips are never touched

    future = await client.post(
        f"{API}/payslips/{sid}/pay",
        json={"payment_method": "cash", "paid_on": "2999-01-01"},
        headers=superadmin_headers,
    )
    assert future.status_code == 422
    paid = await client.post(
        f"{API}/payslips/{sid}/pay",
        json={"payment_method": "bank_transfer", "paid_on": "2026-07-01", "reference": "TX-1"},
        headers=superadmin_headers,
    )
    assert paid.status_code == 200
    assert paid.json()["status"] == "paid"
    assert paid.json()["payment_reference"] == "TX-1"

    delete_paid = await client.delete(f"{API}/payslips/{sid}", headers=superadmin_headers)
    assert delete_paid.status_code == 409
    rev = await client.post(f"{API}/payslips/{sid}/revert", headers=superadmin_headers)
    assert rev.json()["status"] == "finalized"
    assert rev.json()["paid_on"] is None
    rev = await client.post(f"{API}/payslips/{sid}/revert", headers=superadmin_headers)
    assert rev.json()["status"] == "draft"
    assert (
        await client.post(f"{API}/payslips/{sid}/revert", headers=superadmin_headers)
    ).status_code == 409
    assert (
        await client.delete(f"{API}/payslips/{sid}", headers=superadmin_headers)
    ).status_code == 204

    logs = await client.get(
        f"{API}/audit-logs",
        headers=superadmin_headers,
        params={"entity_type": "payslip", "entity_id": str(sid)},
    )
    assert {"finalize", "pay", "revert", "delete"} <= {r["action"] for r in logs.json()["items"]}


async def test_negative_net_is_not_generated(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], hr: HrFactory
) -> None:
    staff = await hr.staff(basic_salary="100.00")
    await hr.component(staff, "Loan", ComponentKind.DEDUCTION, CalcType.FIXED, "500")
    res = await client.post(
        f"{API}/payroll/generate",
        json={"year": YEAR, "month": MONTH, "staff_ids": [staff.id]},
        headers=superadmin_headers,
    )
    assert res.json()["skipped"] == [{"staff_id": staff.id, "reason": "negative_net"}]


async def test_approving_leave_in_locked_month_is_refused(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], hr: HrFactory, factory: Factory
) -> None:
    staff = await paid_staff(hr)
    res = await client.post(
        f"{API}/payroll/generate",
        json={"year": YEAR, "month": MONTH, "staff_ids": [staff.id]},
        headers=superadmin_headers,
    )
    await client.post(
        f"{API}/payslips/{res.json()['created'][0]}/finalize", headers=superadmin_headers
    )
    lwp = await hr.leave_type(is_paid=False)
    req = await hr.leave(
        staff, lwp, date(2026, 6, 8), date(2026, 6, 8), 1, status=LeaveStatus.PENDING
    )
    blocked = await client.post(
        f"{API}/leave-requests/{req.id}/approve", json={}, headers=superadmin_headers
    )
    assert blocked.status_code == 409
    assert error_code(blocked) == "payroll_locked"


async def test_payroll_permissions_and_validation(
    client: httpx.AsyncClient, headers_for: Any, hr: HrFactory
) -> None:
    staff = await paid_staff(hr)
    viewer = await headers_for("staff_payroll:view")
    assert (
        await client.post(
            f"{API}/payroll/preview", json={"year": YEAR, "month": MONTH}, headers=viewer
        )
    ).status_code == 200
    denied = await client.post(
        f"{API}/payroll/generate",
        json={"year": YEAR, "month": MONTH, "staff_ids": [staff.id]},
        headers=viewer,
    )
    assert denied.status_code == 403
    adder = await headers_for("staff_payroll:add")
    bad = await client.post(
        f"{API}/payroll/generate",
        json={"year": YEAR, "month": 13, "staff_ids": [staff.id]},
        headers=adder,
    )
    assert bad.status_code == 422
    empty = await client.post(
        f"{API}/payroll/generate",
        json={"year": YEAR, "month": MONTH, "staff_ids": []},
        headers=adder,
    )
    assert empty.status_code == 422
    # Totals are never accepted from the client.
    extra = await client.post(
        f"{API}/payroll/generate",
        json={"year": YEAR, "month": MONTH, "staff_ids": [staff.id], "net": "1"},
        headers=adder,
    )
    assert extra.status_code == 422
    assert (await client.get(f"{API}/payslips", headers=await headers_for())).status_code == 403


async def test_pdf_and_signed_link(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], hr: HrFactory
) -> None:
    staff = await paid_staff(hr)
    res = await client.post(
        f"{API}/payroll/generate",
        json={"year": YEAR, "month": MONTH, "staff_ids": [staff.id]},
        headers=superadmin_headers,
    )
    sid = res.json()["created"][0]
    pdf = await client.get(f"{API}/payslips/{sid}/pdf", headers=superadmin_headers)
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert b"Net pay" in pdf.content
    assert b"HRA" in pdf.content

    link = await client.get(f"{API}/payslips/{sid}/pdf-link", headers=superadmin_headers)
    url = httpx.URL(link.json()["url"])
    signed = await client.get(f"{url.path}?{url.query.decode()}")
    assert signed.status_code == 200
    assert signed.content.startswith(b"%PDF")
    forged = await client.get(f"{url.path}?expires=9999999999&signature=abc")
    assert forged.status_code == 404


async def test_my_payslips_hide_drafts(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], hr: HrFactory, factory: Factory
) -> None:
    staff = await paid_staff(hr)
    user = await factory.user(staff=staff)
    res = await client.post(
        f"{API}/payroll/generate",
        json={"year": YEAR, "month": MONTH, "staff_ids": [staff.id]},
        headers=superadmin_headers,
    )
    sid = res.json()["created"][0]
    me = auth_headers(user)
    assert (await client.get(f"{API}/payslips/mine", headers=me)).json()["items"] == []
    assert (await client.get(f"{API}/payslips/mine/{sid}", headers=me)).status_code == 404
    await client.post(f"{API}/payslips/{sid}/finalize", headers=superadmin_headers)
    assert [
        p["id"] for p in (await client.get(f"{API}/payslips/mine", headers=me)).json()["items"]
    ] == [sid]
    assert (await client.get(f"{API}/payslips/mine/{sid}", headers=me)).status_code == 200
    other = await factory.user()
    assert (
        await client.get(f"{API}/payslips/mine/{sid}", headers=auth_headers(other))
    ).status_code == 404


async def test_payroll_report_by_department_and_csv(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], hr: HrFactory, headers_for: Any
) -> None:
    dep = await hr.department("Report Dept")
    a = await paid_staff(hr, department_id=dep.id)
    b = await paid_staff(hr, basic="1000.00", department_id=dep.id)
    res = await client.post(
        f"{API}/payroll/generate",
        json={"year": YEAR, "month": MONTH, "staff_ids": [a.id, b.id]},
        headers=superadmin_headers,
    )
    ids = res.json()["created"]
    await client.post(
        f"{API}/payslips/bulk-finalize", json={"ids": ids}, headers=superadmin_headers
    )
    headers = await headers_for("payroll_report:view")
    rep = await client.get(
        f"{API}/hr/reports/payroll",
        headers=headers,
        params={"year": YEAR, "month": MONTH, "department_id": dep.id},
    )
    assert rep.status_code == 200
    body = rep.json()
    assert len(body["rows"]) == 2
    group = body["by_department"][0]
    assert group["department"] == "Report Dept"
    assert group["count"] == 2
    assert body["total_net"] == group["net"]
    csv_res = await client.get(
        f"{API}/hr/reports/payroll",
        headers=headers,
        params={"year": YEAR, "month": MONTH, "department_id": dep.id, "format": "csv"},
    )
    assert csv_res.headers["content-type"].startswith("text/csv")
    assert "TOTAL" in csv_res.text
    assert (
        await client.get(
            f"{API}/hr/reports/payroll",
            headers=await headers_for("staff_payroll:view"),
            params={"year": YEAR},
        )
    ).status_code == 403


async def test_pdf_renderer_unavailable_gives_503(
    client: httpx.AsyncClient,
    superadmin_headers: dict[str, str],
    hr: HrFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _broken(template: str, context: dict[str, Any]) -> bytes:
        raise OSError("cannot load library 'pango'")

    monkeypatch.setattr(payroll_service, "render_pdf", _broken)
    staff = await paid_staff(hr)
    res = await client.post(
        f"{API}/payroll/generate",
        json={"year": YEAR, "month": MONTH, "staff_ids": [staff.id]},
        headers=superadmin_headers,
    )
    pdf = await client.get(
        f"{API}/payslips/{res.json()['created'][0]}/pdf", headers=superadmin_headers
    )
    assert pdf.status_code == 503
    assert error_code(pdf) == "service_unavailable"


async def test_attendance_report_staff_filter(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], hr: HrFactory
) -> None:
    a = await hr.staff()
    await hr.staff()
    res = await client.get(
        f"{API}/staff-attendance/report",
        headers=superadmin_headers,
        params={"year": YEAR, "month": MONTH, "staff_id": a.id},
    )
    assert res.status_code == 200
    assert [r["staff_id"] for r in res.json()["rows"]] == [a.id]
