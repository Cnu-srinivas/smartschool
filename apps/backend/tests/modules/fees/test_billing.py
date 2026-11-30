from __future__ import annotations

from datetime import date, timedelta

from tests.modules.fees.helpers import API, build, collect, line_ids

YESTERDAY = date.today() - timedelta(days=1)


async def test_assignment_preview_and_idempotency(client, factory, headers_for) -> None:
    s = await build(client, factory)
    other = await factory.student()
    await factory.enrollment(other, year=s.year, class_section=s.cs)
    body = {"fee_structure_id": s.structure["id"]}
    preview = await client.post(f"{API}/fee-assignments/preview", json=body, headers=s.headers)
    assert preview.status_code == 200
    data = preview.json()
    assert data["to_create"] == 1
    assert data["already_assigned"] == 1
    assert data["total_per_student"] == "1500.00"
    r = await client.post(f"{API}/fee-assignments", json=body, headers=s.headers)
    assert r.json() == {"created": 1, "skipped": 1, "invoice_ids": r.json()["invoice_ids"]}
    again = await client.post(f"{API}/fee-assignments", json=body, headers=s.headers)
    assert again.json()["created"] == 0
    assert again.json()["skipped"] == 2
    stranger = await factory.student()
    bad = await client.post(
        f"{API}/fee-assignments", json={**body, "student_ids": [stranger.id]}, headers=s.headers
    )
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "not_eligible"
    viewer = await headers_for("fees_group_assign:view")
    assert (
        await client.post(f"{API}/fee-assignments", json=body, headers=viewer)
    ).status_code == 403
    assert (
        await client.post(f"{API}/fee-assignments/preview", json=body, headers=viewer)
    ).status_code == 200


async def test_invoice_is_a_snapshot_until_resync(client, factory) -> None:
    s = await build(client, factory)
    paid_line, free_line = line_ids(s.invoice)
    r = await collect(client, s.headers, s.student.id, [{"line_id": paid_line, "amount": "100.00"}])
    assert r.status_code == 201
    new_lines = [
        {"fee_type_id": line["fee_type_id"], "amount": "2000.00", "due_date": line["due_date"]}
        for line in s.structure["lines"]
    ]
    r = await client.patch(
        f"{API}/fee-structures/{s.structure['id']}", json={"lines": new_lines}, headers=s.headers
    )
    assert r.status_code == 200
    invoice = (await client.get(f"{API}/fee-invoices/{s.invoice['id']}", headers=s.headers)).json()
    assert [line["amount"] for line in invoice["lines"]] == ["1000.00", "500.00"]
    r = await client.post(f"{API}/fee-invoices/{s.invoice['id']}/resync", headers=s.headers)
    assert r.json()["updated_lines"] == 1
    assert r.json()["skipped_lines"] == 1
    invoice = (await client.get(f"{API}/fee-invoices/{s.invoice['id']}", headers=s.headers)).json()
    amounts = {line["id"]: line["amount"] for line in invoice["lines"]}
    assert amounts == {paid_line: "1000.00", free_line: "2000.00"}
    r = await client.post(f"{API}/fee-structures/{s.structure['id']}/resync", headers=s.headers)
    assert r.json()["invoices"] == 1


async def test_discounts_server_computed_and_limited(client, factory, headers_for) -> None:
    s = await build(client, factory)
    first, second = line_ids(s.invoice)
    body = {
        "name": "Merit",
        "code": "MER",
        "kind": "percentage",
        "value": "10",
        "fee_type_ids": [s.type_ids[0]],
        "max_uses": 1,
    }
    did = (await client.post(f"{API}/fee-discounts", json=body, headers=s.headers)).json()["id"]
    r = await client.post(
        f"{API}/fee-invoices/{s.invoice['id']}/discounts",
        json={"fee_discount_id": did},
        headers=s.headers,
    )
    assert r.status_code == 200, r.text
    lines = {line["id"]: line for line in r.json()["lines"]}
    assert lines[first]["discount_amount"] == "100.00"
    assert lines[first]["balance"] == "900.00"
    assert lines[second]["discount_amount"] == "0.00"  # other fee type
    assert r.json()["total_discount"] == "100.00"
    # max_uses=1: a second student cannot use it
    other = await factory.student()
    await factory.enrollment(other, year=s.year, class_section=s.cs)
    res = await client.post(
        f"{API}/fee-assignments", json={"fee_structure_id": s.structure["id"]}, headers=s.headers
    )
    other_invoice = res.json()["invoice_ids"][0]
    r = await client.post(
        f"{API}/fee-invoices/{other_invoice}/discounts",
        json={"fee_discount_id": did},
        headers=s.headers,
    )
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "discount_exhausted"
    # a fixed discount never exceeds what is unpaid
    fixed = {"name": "Big", "code": "BIG", "kind": "fixed", "value": "5000.00"}
    fid = (await client.post(f"{API}/fee-discounts", json=fixed, headers=s.headers)).json()["id"]
    await collect(client, s.headers, s.student.id, [{"line_id": second, "amount": "200.00"}])
    r = await client.post(
        f"{API}/fee-invoices/{s.invoice['id']}/discounts",
        json={"fee_discount_id": fid, "line_ids": [second]},
        headers=s.headers,
    )
    line = next(ln for ln in r.json()["lines"] if ln["id"] == second)
    assert line["discount_amount"] == "300.00"
    assert line["balance"] == "0.00"
    # same discount twice on the same lines -> nothing applicable
    r = await client.post(
        f"{API}/fee-invoices/{s.invoice['id']}/discounts",
        json={"fee_discount_id": fid, "line_ids": [second]},
        headers=s.headers,
    )
    assert r.json()["error"]["code"] == "discount_not_applicable"
    # remove the merit discount
    invoice = (await client.get(f"{API}/fee-invoices/{s.invoice['id']}", headers=s.headers)).json()
    app_id = next(d["id"] for d in invoice["discounts"] if d["fee_discount_id"] == did)
    denied = await client.delete(
        f"{API}/fee-invoices/{s.invoice['id']}/discounts/{app_id}", headers=await headers_for()
    )
    assert denied.status_code == 403
    r = await client.delete(
        f"{API}/fee-invoices/{s.invoice['id']}/discounts/{app_id}", headers=s.headers
    )
    assert next(ln for ln in r.json()["lines"] if ln["id"] == first)["balance"] == "1000.00"


async def test_expired_discount_rejected(client, factory) -> None:
    s = await build(client, factory)
    body = {
        "name": "Old",
        "code": "OLD",
        "kind": "fixed",
        "value": "10.00",
        "valid_until": (date.today() - timedelta(days=1)).isoformat(),
    }
    did = (await client.post(f"{API}/fee-discounts", json=body, headers=s.headers)).json()["id"]
    r = await client.post(
        f"{API}/fee-invoices/{s.invoice['id']}/discounts",
        json={"fee_discount_id": did},
        headers=s.headers,
    )
    assert r.json()["error"]["code"] == "discount_expired"


async def test_fines_accrue_and_can_be_posted(client, factory) -> None:
    due = date.today() - timedelta(days=10)
    rule = {"kind": "per_day", "amount": "5.00", "cap": "40.00"}
    s = await build(client, factory, amounts=("1000.00",), due=due, fine_rule=rule)
    (line_id,) = line_ids(s.invoice)
    assert s.invoice["lines"][0]["accrued_fine"] == "40.00"  # 50 capped at 40
    assert s.invoice["lines"][0]["is_overdue"] is True
    as_of = (due + timedelta(days=3)).isoformat()
    r = await client.get(
        f"{API}/fee-invoices/{s.invoice['id']}", params={"as_of": as_of}, headers=s.headers
    )
    assert r.json()["lines"][0]["accrued_fine"] == "15.00"
    future = (date.today() + timedelta(days=2)).isoformat()
    r = await client.get(
        f"{API}/fee-invoices/{s.invoice['id']}", params={"as_of": future}, headers=s.headers
    )
    assert r.json()["error"]["code"] == "future_date"
    r = await client.post(
        f"{API}/fee-invoices/{s.invoice['id']}/fines", json={"as_of": as_of}, headers=s.headers
    )
    assert r.status_code == 200
    fine = next(ln for ln in r.json()["lines"] if ln["kind"] == "fine")
    assert fine["amount"] == "15.00"
    assert fine["parent_line_id"] == line_id
    parent = next(ln for ln in r.json()["lines"] if ln["id"] == line_id)
    assert parent["accrued_fine"] == "0.00"  # as of the posting date
    r = await client.get(f"{API}/fee-invoices/{s.invoice['id']}", headers=s.headers)
    parent = next(ln for ln in r.json()["lines"] if ln["id"] == line_id)
    assert parent["accrued_fine"] == "25.00"  # 40 cap - 15 posted
    again = await client.post(
        f"{API}/fee-invoices/{s.invoice['id']}/fines", json={"as_of": as_of}, headers=s.headers
    )
    assert again.json()["error"]["code"] == "no_fines"


async def test_cancel_invoice_rules(client, factory, headers_for) -> None:
    s = await build(client, factory)
    assert (
        await client.delete(f"{API}/fee-invoices/{s.invoice['id']}", headers=await headers_for())
    ).status_code == 403
    await collect(
        client, s.headers, s.student.id, [{"line_id": line_ids(s.invoice)[0], "amount": "1.00"}]
    )
    r = await client.delete(f"{API}/fee-invoices/{s.invoice['id']}", headers=s.headers)
    assert r.json()["error"]["code"] == "has_payments"
    s2 = await build(client, factory)
    assert (
        await client.delete(f"{API}/fee-invoices/{s2.invoice['id']}", headers=s2.headers)
    ).status_code == 204
    # cancelled -> can be assigned again
    again = await client.post(
        f"{API}/fee-assignments", json={"fee_structure_id": s2.structure["id"]}, headers=s2.headers
    )
    assert again.json()["created"] == 1


async def test_invoice_list_and_due_search(client, factory, headers_for) -> None:
    s = await build(client, factory)
    h = await headers_for("search_due_fees:view")
    r = await client.get(
        f"{API}/fee-invoices",
        params={"only_due": True, "class_section_id": s.cs.id},
        headers=h,
    )
    assert r.status_code == 200
    row = r.json()["items"][0]
    assert row["total_balance"] == "1500.00"
    assert row["student_name"] == s.student.full_name
    await collect(
        client,
        s.headers,
        s.student.id,
        [
            {"line_id": i, "amount": a}
            for i, a in zip(line_ids(s.invoice), ("1000.00", "500.00"), strict=True)
        ],
    )
    r = await client.get(
        f"{API}/fee-invoices", params={"only_due": True, "class_section_id": s.cs.id}, headers=h
    )
    assert r.json()["total"] == 0
    assert (await client.get(f"{API}/fee-invoices", headers=await headers_for())).status_code == 403


async def test_student_search_and_account(client, factory, headers_for) -> None:
    s = await build(client, factory)
    h = await headers_for("collect_fees:view")
    r = await client.get(f"{API}/fee-collection/students", params={"q": "Asha"}, headers=h)
    row = next(x for x in r.json()["items"] if x["student_id"] == s.student.id)
    assert row["total_balance"] == "1500.00"
    assert row["class_section_label"] == s.cs.label
    r = await client.get(f"{API}/fee-collection/students/{s.student.id}", headers=h)
    assert r.json()["total_balance"] == "1500.00"
    assert len(r.json()["invoices"]) == 1
    assert (await client.get(f"{API}/fee-collection/students/999999", headers=h)).status_code == 404
    denied = await headers_for("search_due_fees:view")
    assert (await client.get(f"{API}/fee-collection/students", headers=denied)).status_code == 403
