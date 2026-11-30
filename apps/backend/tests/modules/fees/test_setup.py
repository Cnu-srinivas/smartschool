from __future__ import annotations

from datetime import date, timedelta

import pytest

from tests.modules.fees.helpers import API, build, make_group, make_types

DUE = (date.today() + timedelta(days=30)).isoformat()


async def test_fee_type_crud(client, superadmin_headers, headers_for) -> None:
    h = superadmin_headers
    r = await client.post(f"{API}/fee-types", json={"name": "Tuition", "code": "TUI"}, headers=h)
    assert r.status_code == 201
    tid = r.json()["id"]
    dup = await client.post(f"{API}/fee-types", json={"name": "X", "code": "tui"}, headers=h)
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "duplicate_code"
    bad = await client.post(f"{API}/fee-types", json={"name": "", "code": "a b"}, headers=h)
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "validation_error"
    r = await client.patch(f"{API}/fee-types/{tid}", json={"name": "Tuition fee"}, headers=h)
    assert r.json()["name"] == "Tuition fee"
    listed = await client.get(f"{API}/fee-types", params={"q": "tuition"}, headers=h)
    assert [t["id"] for t in listed.json()["items"]] == [tid]
    assert (await client.get(f"{API}/fee-types/{tid}", headers=h)).status_code == 200
    denied = await client.post(
        f"{API}/fee-types", json={"name": "A", "code": "A"}, headers=await headers_for()
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "permission_denied"
    viewer = await headers_for("fees_type:view")
    assert (await client.delete(f"{API}/fee-types/{tid}", headers=viewer)).status_code == 403
    assert (await client.delete(f"{API}/fee-types/{tid}", headers=h)).status_code == 204
    assert (await client.get(f"{API}/fee-types/{tid}", headers=h)).status_code == 404
    logs = await client.get(
        f"{API}/audit-logs",
        headers=h,
        params={"entity_type": "fee_type", "entity_id": str(tid)},
    )
    assert {e["action"] for e in logs.json()["items"]} >= {"create", "update", "delete"}


async def test_fee_type_in_use_cannot_be_deleted(client, factory) -> None:
    s = await build(client, factory)
    r = await client.delete(f"{API}/fee-types/{s.type_ids[0]}", headers=s.headers)
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "in_use"
    r = await client.delete(f"{API}/fee-groups/{s.structure['fee_group_id']}", headers=s.headers)
    assert r.status_code == 409


async def test_fee_group_crud(client, superadmin_headers, headers_for) -> None:
    h = superadmin_headers
    gid = await make_group(client, h, "Annual")
    assert (
        await client.post(f"{API}/fee-groups", json={"name": "annual"}, headers=h)
    ).status_code == 409
    r = await client.patch(f"{API}/fee-groups/{gid}", json={"is_active": False}, headers=h)
    assert r.json()["is_active"] is False
    assert (await client.get(f"{API}/fee-groups", headers=await headers_for())).status_code == 403
    assert (await client.get(f"{API}/fee-groups/{gid}", headers=h)).status_code == 200
    assert (await client.delete(f"{API}/fee-groups/{gid}", headers=h)).status_code == 204


async def test_structure_crud_and_validation(
    client, factory, superadmin_headers, headers_for
) -> None:
    h = superadmin_headers
    cs = await factory.class_section()
    t1, t2 = await make_types(client, h, "Tuit", "Lab")
    gid = await make_group(client, h, "Term 1")
    body = {
        "fee_group_id": gid,
        "class_section_id": cs.id,
        "lines": [
            {
                "fee_type_id": t1,
                "amount": "1200.00",
                "due_date": DUE,
                "fine_rule": {"kind": "per_day", "amount": "5.00", "cap": "100.00"},
            },
            {"fee_type_id": t2, "amount": "300.00", "due_date": DUE},
        ],
    }
    r = await client.post(f"{API}/fee-structures", json=body, headers=h)
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    assert r.json()["total_amount"] == "1500.00"
    assert r.json()["lines"][0]["fine_rule"]["kind"] in {"per_day", "none"}
    dup = await client.post(f"{API}/fee-structures", json=body, headers=h)
    assert dup.json()["error"]["code"] == "duplicate_structure"
    both = {**body, "class_id": cs.class_id}
    assert (await client.post(f"{API}/fee-structures", json=both, headers=h)).status_code == 422
    bad_rule = {
        **body,
        "lines": [{**body["lines"][0], "fine_rule": {"kind": "percentage", "percent": "500"}}],
    }
    assert (await client.post(f"{API}/fee-structures", json=bad_rule, headers=h)).status_code == 422
    same_type = {**body, "lines": [body["lines"][0], body["lines"][0]]}
    assert (
        await client.post(f"{API}/fee-structures", json=same_type, headers=h)
    ).status_code == 422
    r = await client.patch(
        f"{API}/fee-structures/{sid}",
        json={"lines": [{"fee_type_id": t1, "amount": "1300.00", "due_date": DUE}]},
        headers=h,
    )
    assert r.status_code == 200
    assert r.json()["total_amount"] == "1300.00"
    listed = await client.get(f"{API}/fee-structures", headers=h)
    assert sid in [s["id"] for s in listed.json()["items"]]
    assert (
        await client.get(f"{API}/fee-structures", headers=await headers_for())
    ).status_code == 403
    assert (await client.delete(f"{API}/fee-structures/{sid}", headers=h)).status_code == 204


async def test_discount_crud(client, superadmin_headers, headers_for) -> None:
    h = superadmin_headers
    (tid,) = await make_types(client, h, "Bus")
    body = {
        "name": "Sibling",
        "code": "SIB",
        "kind": "percentage",
        "value": "10",
        "fee_type_ids": [tid],
        "max_uses": 5,
    }
    r = await client.post(f"{API}/fee-discounts", json=body, headers=h)
    assert r.status_code == 201, r.text
    did = r.json()["id"]
    assert r.json()["fee_type_ids"] == [tid]
    over = {**body, "code": "X1", "value": "150"}
    assert (await client.post(f"{API}/fee-discounts", json=over, headers=h)).status_code == 422
    bad_range = {**body, "code": "X2", "valid_from": "2026-05-01", "valid_until": "2026-01-01"}
    assert (await client.post(f"{API}/fee-discounts", json=bad_range, headers=h)).status_code == 422
    r = await client.patch(f"{API}/fee-discounts/{did}", json={"fee_type_ids": []}, headers=h)
    assert r.json()["fee_type_ids"] == []
    assert (await client.get(f"{API}/fee-discounts/{did}", headers=h)).json()["used_count"] == 0
    denied = await client.post(
        f"{API}/fee-discounts", json=body, headers=await headers_for("fees_discount:view")
    )
    assert denied.status_code == 403
    assert (await client.delete(f"{API}/fee-discounts/{did}", headers=h)).status_code == 204


@pytest.mark.parametrize("path", ["/fee-types", "/fee-groups", "/fee-discounts", "/fee-structures"])
async def test_lists_require_auth(client, path: str) -> None:
    r = await client.get(f"{API}{path}")
    assert r.status_code == 401
