"""Categories, stores, suppliers, items and the pickers."""

from __future__ import annotations

from typing import Any

from httpx import AsyncClient

from tests.factories import Factory
from tests.modules.inventory.conftest import INV, InvFactory


async def test_category_crud_and_conflicts(
    client: AsyncClient, headers_for: Any, inv: InvFactory, superadmin_headers: Any
) -> None:
    headers = await headers_for(
        "item_category:view", "item_category:add", "item_category:edit", "item_category:delete"
    )
    r = await client.post(f"{INV}/categories", headers=headers, json={"name": "Stationery"})
    assert r.status_code == 201
    category = r.json()
    dup = await client.post(f"{INV}/categories", headers=headers, json={"name": "stationery"})
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "name_taken"
    edited = await client.patch(
        f"{INV}/categories/{category['id']}", headers=headers, json={"description": "Paper"}
    )
    assert edited.json()["description"] == "Paper"
    listed = await client.get(f"{INV}/categories", headers=headers, params={"q": "station"})
    assert listed.json()["total"] == 1

    used = await inv.category()
    await inv.item(category=used)
    blocked = await client.delete(f"{INV}/categories/{used.id}", headers=headers)
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "in_use"
    ok = await client.delete(f"{INV}/categories/{category['id']}", headers=headers)
    assert ok.status_code == 204
    logs = await client.get(
        f"{API_LOGS}",
        headers=superadmin_headers,
        params={"entity_type": "inventory_category", "entity_id": str(category["id"])},
    )
    assert {e["action"] for e in logs.json()["items"]} == {"create", "update", "delete"}

    viewer = await headers_for("item_category:view")
    assert (
        await client.post(f"{INV}/categories", headers=viewer, json={"name": "X"})
    ).status_code == 403
    bad = await client.post(f"{INV}/categories", headers=headers, json={"name": ""})
    assert bad.status_code == 422


API_LOGS = "/api/v1/audit-logs"


async def test_store_and_supplier(client: AsyncClient, headers_for: Any, inv: InvFactory) -> None:
    store_headers = await headers_for(
        "item_store:view", "item_store:add", "item_store:edit", "item_store:delete"
    )
    r = await client.post(
        f"{INV}/stores", headers=store_headers, json={"name": "Main", "code": "MAIN"}
    )
    assert r.status_code == 201
    dup_code = await client.post(
        f"{INV}/stores", headers=store_headers, json={"name": "Other", "code": "main"}
    )
    assert dup_code.status_code == 409
    assert dup_code.json()["error"]["code"] == "code_taken"
    bad_code = await client.post(
        f"{INV}/stores", headers=store_headers, json={"name": "Bad", "code": "a b"}
    )
    assert bad_code.status_code == 422

    used_store = await inv.store()
    await inv.stock_in(await inv.item(), used_store, 3)
    blocked = await client.delete(f"{INV}/stores/{used_store.id}", headers=store_headers)
    assert blocked.status_code == 409
    deactivated = await client.patch(
        f"{INV}/stores/{used_store.id}", headers=store_headers, json={"is_active": False}
    )
    assert deactivated.json()["is_active"] is False
    assert (
        await client.delete(f"{INV}/stores/{r.json()['id']}", headers=store_headers)
    ).status_code == 204

    sup_headers = await headers_for("item_supplier:add", "item_supplier:edit", "item_supplier:view")
    sup = await client.post(
        f"{INV}/suppliers",
        headers=sup_headers,
        json={"name": "Paper Co", "email": "Sales@Paper.example", "phone": "+1 555"},
    )
    assert sup.status_code == 201
    assert sup.json()["email"] == "sales@paper.example"
    bad_email = await client.post(
        f"{INV}/suppliers", headers=sup_headers, json={"name": "X", "email": "nope"}
    )
    assert bad_email.status_code == 422
    denied = await client.delete(f"{INV}/suppliers/{sup.json()['id']}", headers=sup_headers)
    assert denied.status_code == 403


async def test_supplier_delete_refused_with_entries(
    client: AsyncClient, headers_for: Any, inv: InvFactory
) -> None:
    supplier = await inv.supplier()
    item, store = await inv.item(), await inv.store()
    stocker = await headers_for("item_stock:add")
    r = await client.post(
        f"{INV}/stock-entries",
        headers=stocker,
        json={
            "item_id": item.id, "store_id": store.id, "supplier_id": supplier.id, "quantity": 2,
            "unit_price": "5.00", "entry_date": (await inv.today()).isoformat(),
        },
    )  # fmt: skip
    assert r.status_code == 201
    headers = await headers_for("item_supplier:delete")
    blocked = await client.delete(f"{INV}/suppliers/{supplier.id}", headers=headers)
    assert blocked.status_code == 409
    free = await inv.supplier()
    assert (await client.delete(f"{INV}/suppliers/{free.id}", headers=headers)).status_code == 204


async def test_items_with_stock_and_low_stock(
    client: AsyncClient, headers_for: Any, inv: InvFactory
) -> None:
    category = await inv.category("Cleaning")
    headers = await headers_for("item:view", "item:add", "item:edit", "item:delete")
    r = await client.post(
        f"{INV}/items",
        headers=headers,
        json={"category_id": category.id, "name": "Soap", "unit": "bar", "reorder_level": 10},
    )
    assert r.status_code == 201, r.text
    soap = r.json()
    assert soap["quantity"] == 0
    assert soap["low_stock"] is True
    dup = await client.post(
        f"{INV}/items",
        headers=headers,
        json={"category_id": category.id, "name": "SOAP", "unit": "bar"},
    )
    assert dup.status_code == 409
    other_category = await client.post(
        f"{INV}/items",
        headers=headers,
        json={"category_id": (await inv.category()).id, "name": "Soap", "unit": "bar"},
    )
    assert other_category.status_code == 201  # unique per category only
    inactive_category = await inv.category(is_active=False)
    refused = await client.post(
        f"{INV}/items",
        headers=headers,
        json={"category_id": inactive_category.id, "name": "Mop", "unit": "pcs"},
    )
    assert refused.status_code == 422

    s1, s2 = await inv.store("North"), await inv.store("South")
    from app.modules.inventory.models import InventoryItem

    item = await inv.db.get(InventoryItem, soap["id"])
    assert item is not None
    await inv.stock_in(item, s1, 8)
    await inv.stock_in(item, s2, 4)
    listed = await client.get(f"{INV}/items", headers=headers, params={"q": "soap"})
    row = next(i for i in listed.json()["items"] if i["id"] == soap["id"])
    assert row["quantity"] == 12
    assert row["low_stock"] is False
    per_store = await client.get(f"{INV}/items/{soap['id']}/stock", headers=headers)
    assert {s["store_name"]: s["quantity"] for s in per_store.json()["stores"]} == {
        "North": 8,
        "South": 4,
    }
    low = await client.get(f"{INV}/items/low-stock", headers=await headers_for("item_stock:view"))
    assert soap["id"] not in [i["id"] for i in low.json()["items"]]
    raised = await client.patch(
        f"{INV}/items/{soap['id']}", headers=headers, json={"reorder_level": 12}
    )
    assert raised.json()["low_stock"] is True
    low = await client.get(f"{INV}/items/low-stock", headers=await headers_for("item_stock:view"))
    assert soap["id"] in [i["id"] for i in low.json()["items"]]

    blocked = await client.delete(f"{INV}/items/{soap['id']}", headers=headers)
    assert blocked.status_code == 409
    assert (
        await client.delete(f"{INV}/items/{other_category.json()['id']}", headers=headers)
    ).status_code == 204
    assert (await client.get(f"{INV}/items", headers=await headers_for())).status_code == 403


async def test_pickers(
    client: AsyncClient, headers_for: Any, inv: InvFactory, factory: Factory
) -> None:
    category = await inv.category("Lab")
    store = await inv.store("Lab Store")
    await inv.supplier("Lab Supplier")
    item = await inv.item("Beaker", category=category)
    await inv.stock_in(item, store, 6)
    stocker = await headers_for("item_stock:add")
    lookups = await client.get(f"{INV}/lookups", headers=stocker)
    assert lookups.status_code == 403  # item_stock:add alone is not a viewing key
    viewer = await headers_for("issue_item:view")
    lookups = await client.get(f"{INV}/lookups", headers=viewer)
    assert "Lab Store" in [s["name"] for s in lookups.json()["stores"]]

    options = await client.get(
        f"{INV}/item-options",
        headers=stocker,
        params={"store_id": store.id, "q": "beak", "in_stock_only": "true"},
    )
    assert options.status_code == 200
    assert options.json()["items"][0]["available"] == 6

    staff = await factory.staff(first_name="Lena", employee_id="EMP-LENA")
    kid = await factory.student(first_name="Lena")
    issuer = await headers_for("issue_item:add")
    staff_opts = await client.get(
        f"{INV}/recipients", headers=issuer, params={"kind": "staff", "q": "lena"}
    )
    assert [o["id"] for o in staff_opts.json()["items"]] == [staff.id]
    student_opts = await client.get(
        f"{INV}/recipients", headers=issuer, params={"kind": "student", "q": "lena"}
    )
    assert [o["id"] for o in student_opts.json()["items"]] == [kid.id]
    bad_kind = await client.get(f"{INV}/recipients", headers=issuer, params={"kind": "alien"})
    assert bad_kind.status_code == 422


async def test_module_switched_off(client: AsyncClient, headers_for: Any, db: Any) -> None:
    from sqlalchemy import select

    from app.modules.settings.models import SchoolSettings

    row = (await db.execute(select(SchoolSettings))).scalar_one()
    row.modules = {**(row.modules or {}), "inventory": False}
    await db.flush()
    r = await client.get(f"{INV}/items", headers=await headers_for("item:view"))
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "module_disabled"
