from __future__ import annotations

from datetime import date, timedelta

import pytest

from tests.modules.fees.helpers import API, build, collect, line_ids

TODAY = date.today()
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


@pytest.mark.parametrize(("kind", "plural"), [("income", "incomes"), ("expense", "expenses")])
async def test_ledger_crud(client, superadmin_headers, headers_for, kind: str, plural: str) -> None:
    h = superadmin_headers
    r = await client.post(f"{API}/{kind}-heads", json={"name": "Donations"}, headers=h)
    assert r.status_code == 201
    head = r.json()["id"]
    assert (
        await client.post(f"{API}/{kind}-heads", json={"name": "donations"}, headers=h)
    ).status_code == 409
    up = await client.post(
        f"{API}/{plural}/attachments",
        headers=h,
        files={"file": ("bill.pdf", PDF, "application/pdf")},
    )
    assert up.status_code == 201, up.text
    body = {
        "head_id": head,
        "name": "Gift",
        "entry_date": TODAY.isoformat(),
        "amount": "250.50",
        "invoice_no": "INV-9",
        "attachment_file_id": up.json()["file_id"],
    }
    r = await client.post(f"{API}/{plural}", json=body, headers=h)
    assert r.status_code == 201, r.text
    entry = r.json()
    assert entry["head_name"] == "Donations"
    assert entry["attachment_name"] == "bill.pdf"
    assert (
        await client.post(f"{API}/{plural}", json={**body, "amount": "-1"}, headers=h)
    ).status_code == 422
    assert (
        await client.post(f"{API}/{plural}", json={**body, "head_id": 999999}, headers=h)
    ).status_code == 422
    await client.post(
        f"{API}/{plural}",
        json={**body, "name": "Other", "amount": "100.00", "attachment_file_id": None},
        headers=h,
    )
    searcher = await headers_for(f"search_{kind}:view")
    r = await client.get(f"{API}/{plural}", params={"q": "gift", "head_id": head}, headers=searcher)
    assert r.json()["total"] == 1
    assert r.json()["total_amount"] == "250.50"
    r = await client.get(
        f"{API}/{plural}",
        params={"date_from": TODAY.isoformat(), "date_to": TODAY.isoformat(), "size": 1},
        headers=searcher,
    )
    assert r.json()["total"] == 2
    assert r.json()["total_amount"] == "350.50"
    signed = await client.get(f"{API}/{plural}/{entry['id']}/attachment-url", headers=searcher)
    assert signed.json()["url"].startswith("http://testserver/api/v1/files/signed/")
    dl = await client.get(f"{API}/{plural}/{entry['id']}/attachment", headers=searcher)
    assert dl.status_code == 200
    assert dl.content.startswith(b"%PDF")
    assert (await client.post(f"{API}/{plural}", json=body, headers=searcher)).status_code == 403
    r = await client.patch(f"{API}/{plural}/{entry['id']}", json={"amount": "300.00"}, headers=h)
    assert r.json()["amount"] == "300.00"
    r = await client.delete(f"{API}/{kind}-heads/{head}", headers=h)
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "in_use"
    assert (
        await client.delete(f"{API}/{plural}/{entry['id']}", headers=searcher)
    ).status_code == 403
    assert (await client.delete(f"{API}/{plural}/{entry['id']}", headers=h)).status_code == 204
    assert (await client.get(f"{API}/{plural}/{entry['id']}", headers=h)).status_code == 404
    logs = await client.get(
        f"{API}/audit-logs", headers=h, params={"entity_type": kind, "entity_id": str(entry["id"])}
    )
    assert {e["action"] for e in logs.json()["items"]} == {"create", "update", "delete"}
    assert (await client.get(f"{API}/{kind}-heads", headers=await headers_for())).status_code == 403


async def test_inactive_head_rejected(client, superadmin_headers) -> None:
    h = superadmin_headers
    head = (
        await client.post(
            f"{API}/income-heads", json={"name": "Old", "is_active": False}, headers=h
        )
    ).json()
    r = await client.post(
        f"{API}/incomes",
        json={
            "head_id": head["id"],
            "name": "X",
            "entry_date": TODAY.isoformat(),
            "amount": "1.00",
        },
        headers=h,
    )
    assert r.json()["error"]["code"] == "head_inactive"


async def _data(client, factory):  # type: ignore[no-untyped-def]
    s = await build(client, factory)
    first, second = line_ids(s.invoice)
    await collect(client, s.headers, s.student.id, [{"line_id": first, "amount": "600.00"}])
    p2 = (
        await collect(
            client,
            s.headers,
            s.student.id,
            [{"line_id": second, "amount": "200.00"}],
            method="upi",
            reference="U1",
        )
    ).json()
    rev = (
        await collect(client, s.headers, s.student.id, [{"line_id": second, "amount": "50.00"}])
    ).json()
    await client.post(
        f"{API}/fee-payments/{rev['id']}/reverse", json={"reason": "typo"}, headers=s.headers
    )
    head = (
        await client.post(f"{API}/income-heads", json={"name": "Rent"}, headers=s.headers)
    ).json()["id"]
    await client.post(
        f"{API}/incomes",
        json={"head_id": head, "name": "Hall", "entry_date": TODAY.isoformat(), "amount": "100.00"},
        headers=s.headers,
    )
    ehead = (
        await client.post(f"{API}/expense-heads", json={"name": "Power"}, headers=s.headers)
    ).json()["id"]
    await client.post(
        f"{API}/expenses",
        json={
            "head_id": ehead,
            "name": "Bill",
            "entry_date": TODAY.isoformat(),
            "amount": "300.00",
        },
        headers=s.headers,
    )
    return s, p2


RANGE = {"date_from": TODAY.isoformat(), "date_to": TODAY.isoformat()}


async def test_fee_collection_reports(client, factory, headers_for) -> None:
    s, p2 = await _data(client, factory)
    h = await headers_for("fees_collection_report:view")
    r = await client.get(
        f"{API}/finance-reports/fee-collection",
        params={**RANGE, "class_section_id": s.cs.id},
        headers=h,
    )
    data = r.json()
    assert data["total"] == "800.00"
    assert data["count"] == 2
    assert data["reversed_total"] == "50.00"
    assert {g["key"]: g["amount"] for g in data["groups"]} == {"cash": "600.00", "upi": "200.00"}
    r = await client.get(
        f"{API}/finance-reports/fee-collection",
        params={**RANGE, "class_section_id": s.cs.id, "group_by": "fee_type"},
        headers=h,
    )
    assert sorted(g["amount"] for g in r.json()["groups"]) == ["200.00", "600.00"]
    r = await client.get(
        f"{API}/finance-reports/fee-collection",
        params={**RANGE, "method": "upi", "format": "csv"},
        headers=h,
    )
    assert r.headers["content-type"].startswith("text/csv")
    assert p2["receipt_no"] in r.text
    assert r.text.splitlines()[0].startswith("receipt_no")
    bad = await client.get(
        f"{API}/finance-reports/fee-collection",
        params={"date_from": "2026-02-01", "date_to": "2026-01-01"},
        headers=h,
    )
    assert bad.json()["error"]["code"] == "invalid_range"
    assert (
        await client.get(
            f"{API}/finance-reports/fee-collection",
            params=RANGE,
            headers=await headers_for("collect_fees:view"),
        )
    ).status_code == 403
    daily = await client.get(
        f"{API}/finance-reports/daily-collection",
        params=RANGE,
        headers=await headers_for("daily_collection_report:view"),
    )
    row = daily.json()["rows"][0]
    assert row["day"] == TODAY.isoformat()
    assert row["by_method"]["upi"] == "200.00"
    online = await client.get(
        f"{API}/finance-reports/online-collection",
        params=RANGE,
        headers=await headers_for("online_fees_collection_report:view"),
    )
    assert online.json()["total"] == "0.00"  # counter UPI is NOT online


async def test_balance_and_statement_reports(client, factory, headers_for) -> None:
    s, _ = await _data(client, factory)
    h = await headers_for("balance_fees_report:view")
    r = await client.get(
        f"{API}/finance-reports/balances", params={"class_section_id": s.cs.id}, headers=h
    )
    row = r.json()["rows"][0]
    assert row["balance"] == "700.00"
    assert row["total_paid"] == "800.00"
    assert r.json()["by_class"][0]["amount"] == "700.00"
    csv = await client.get(
        f"{API}/finance-reports/balances",
        params={"class_section_id": s.cs.id, "format": "csv"},
        headers=h,
    )
    assert s.student.admission_no in csv.text
    st = await client.get(
        f"{API}/finance-reports/fee-statement/{s.student.id}",
        headers=await headers_for("fees_statement:view"),
    )
    assert st.json()["total_paid"] == "800.00"
    assert len(st.json()["payments"]) == 3
    assert (
        await client.get(f"{API}/finance-reports/fee-statement/{s.student.id}", headers=h)
    ).status_code == 403


async def test_income_expense_reports(client, factory, headers_for) -> None:
    await _data(client, factory)
    inc = await client.get(
        f"{API}/finance-reports/income",
        params=RANGE,
        headers=await headers_for("income_report:view"),
    )
    assert inc.json()["total"] == "100.00"
    assert inc.json()["by_head"][0]["label"] == "Rent"
    exp = await client.get(
        f"{API}/finance-reports/expense",
        params={**RANGE, "format": "csv"},
        headers=await headers_for("expense_group_report:view"),
    )
    assert "Bill" in exp.text
    only_income = await headers_for("income_report:view")
    r = await client.get(
        f"{API}/finance-reports/income-vs-expense", params=RANGE, headers=only_income
    )
    assert r.status_code == 403
    both = await headers_for("income_report:view", "expense_report:view")
    r = await client.get(f"{API}/finance-reports/income-vs-expense", params=RANGE, headers=both)
    data = r.json()
    assert data["total_income"] == "100.00"
    assert data["fee_collections"] == "800.00"
    assert data["total_expense"] == "300.00"
    assert data["net"] == "600.00"
    assert "Fee collections" in data["fee_collections_label"]
    assert data["months"][0]["fee_collections"] == "800.00"


async def test_csv_formula_injection_neutralised() -> None:
    from app.modules.finance.reports import to_csv

    out = to_csv(["a", "b"], [["=HYPERLINK(1)", "-12.50"]])
    assert "'=HYPERLINK" in out
    assert ",-12.50" in out


async def test_long_range_rejected(client, superadmin_headers) -> None:
    r = await client.get(
        f"{API}/finance-reports/daily-collection",
        params={
            "date_from": (TODAY - timedelta(days=5000)).isoformat(),
            "date_to": TODAY.isoformat(),
        },
        headers=superadmin_headers,
    )
    assert r.json()["error"]["code"] == "range_too_long"
