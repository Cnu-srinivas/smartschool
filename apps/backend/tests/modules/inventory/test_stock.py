"""Stock-in entries, attachments, adjustments and the ledger."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from httpx import AsyncClient
from sqlalchemy import func, select

from app.modules.inventory.models import InventoryStockBalance, InventoryStockMovement
from tests.modules.inventory.conftest import INV, InvFactory

STOCK = ("item_stock:view", "item_stock:add", "item_stock:edit", "item_stock:delete")
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


async def _quantity(client: AsyncClient, headers: Any, item_id: int) -> int:
    r = await client.get(f"{INV}/items/{item_id}/stock", headers=headers)
    return int(r.json()["quantity"])


async def _assert_ledger_matches_balances(db: Any, item_id: int) -> None:
    ledger = dict(
        (
            await db.execute(
                select(InventoryStockMovement.store_id, func.sum(InventoryStockMovement.quantity))
                .where(InventoryStockMovement.item_id == item_id)
                .group_by(InventoryStockMovement.store_id)
            )
        ).all()
    )
    balances = dict(
        (
            await db.execute(
                select(InventoryStockBalance.store_id, InventoryStockBalance.quantity).where(
                    InventoryStockBalance.item_id == item_id
                )
            )
        ).all()
    )
    assert {k: int(v) for k, v in ledger.items()} == balances


async def test_stock_entry_lifecycle(
    client: AsyncClient, headers_for: Any, inv: InvFactory, db: Any, superadmin_headers: Any
) -> None:
    item, store, supplier = await inv.item(), await inv.store(), await inv.supplier()
    headers = await headers_for(*STOCK, "item:view")
    today = await inv.today()
    r = await client.post(
        f"{INV}/stock-entries",
        headers=headers,
        json={
            "item_id": item.id, "store_id": store.id, "supplier_id": supplier.id,
            "quantity": 12, "unit_price": "2.35", "entry_date": today.isoformat(),
            "reference": "INV-7",
        },
    )  # fmt: skip
    assert r.status_code == 201, r.text
    entry = r.json()
    assert entry["total_amount"] == "28.20"
    assert entry["supplier_name"] == supplier.name
    assert await _quantity(client, headers, item.id) == 12

    yesterday = (today - timedelta(days=1)).isoformat()
    edited = await client.patch(
        f"{INV}/stock-entries/{entry['id']}",
        headers=headers,
        json={"unit_price": "3.00", "entry_date": yesterday},
    )
    assert edited.status_code == 200
    assert edited.json()["total_amount"] == "36.00"
    movements = await client.get(f"{INV}/movements", headers=headers, params={"item_id": item.id})
    assert movements.json()["items"][0]["movement_date"] == yesterday
    assert movements.json()["items"][0]["movement_type"] == "in"
    fixed = await client.patch(
        f"{INV}/stock-entries/{entry['id']}", headers=headers, json={"quantity": 99}
    )
    assert fixed.status_code == 422  # quantity is immutable

    listed = await client.get(f"{INV}/stock-entries", headers=headers, params={"q": "INV-7"})
    assert listed.json()["total"] == 1

    deleted = await client.delete(f"{INV}/stock-entries/{entry['id']}", headers=headers)
    assert deleted.status_code == 204
    assert await _quantity(client, headers, item.id) == 0
    assert (
        await client.get(f"{INV}/stock-entries/{entry['id']}", headers=headers)
    ).status_code == 404
    kinds = [
        m["movement_type"]
        for m in (
            await client.get(f"{INV}/movements", headers=headers, params={"item_id": item.id})
        ).json()["items"]
    ]
    assert sorted(kinds) == ["adjustment", "in"]  # nothing removed from the ledger
    await _assert_ledger_matches_balances(db, item.id)
    logs = await client.get(
        "/api/v1/audit-logs",
        headers=superadmin_headers,
        params={"entity_type": "inventory_stock_entry", "entity_id": str(entry["id"])},
    )
    assert {e["action"] for e in logs.json()["items"]} == {"create", "update", "delete"}


async def test_stock_entry_validation(
    client: AsyncClient, headers_for: Any, inv: InvFactory
) -> None:
    item, store = await inv.item(), await inv.store()
    headers = await headers_for("item_stock:add")
    base = {
        "item_id": item.id, "store_id": store.id, "quantity": 1, "unit_price": "1.00",
        "entry_date": (await inv.today()).isoformat(),
    }  # fmt: skip
    future = {**base, "entry_date": (await inv.today() + timedelta(days=1)).isoformat()}
    assert (
        await client.post(f"{INV}/stock-entries", headers=headers, json=future)
    ).status_code == 422
    zero = {**base, "quantity": 0}
    assert (
        await client.post(f"{INV}/stock-entries", headers=headers, json=zero)
    ).status_code == 422
    price = {**base, "unit_price": "1.234"}
    assert (
        await client.post(f"{INV}/stock-entries", headers=headers, json=price)
    ).status_code == 422
    inactive = await inv.item(is_active=False)
    r = await client.post(
        f"{INV}/stock-entries", headers=headers, json={**base, "item_id": inactive.id}
    )
    assert r.status_code == 422
    viewer = await headers_for("item_stock:view")
    assert (await client.post(f"{INV}/stock-entries", headers=viewer, json=base)).status_code == 403


async def test_reverse_refused_once_issued(
    client: AsyncClient, headers_for: Any, inv: InvFactory, factory: Any
) -> None:
    item, store = await inv.item(), await inv.store()
    headers = await headers_for(*STOCK, "issue_item:add")
    entry = (
        await client.post(
            f"{INV}/stock-entries",
            headers=headers,
            json={
                "item_id": item.id,
                "store_id": store.id,
                "quantity": 5,
                "unit_price": "1.00",
                "entry_date": (await inv.today()).isoformat(),
            },
        )
    ).json()
    staff = await factory.staff()
    issued = await client.post(
        f"{INV}/issues",
        headers=headers,
        json={
            "item_id": item.id, "store_id": store.id, "quantity": 3, "recipient_type": "staff",
            "recipient_id": staff.id, "issued_on": (await inv.today()).isoformat(),
        },
    )  # fmt: skip
    assert issued.status_code == 201
    r = await client.delete(f"{INV}/stock-entries/{entry['id']}", headers=headers)
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "insufficient_stock"
    assert r.json()["error"]["details"] == {"available": 2, "requested": 5}


async def test_attachment_upload_download_and_permissions(
    client: AsyncClient, headers_for: Any, inv: InvFactory
) -> None:
    item, store = await inv.item(), await inv.store()
    adder = await headers_for("item_stock:add", "item_stock:view")
    entry = (
        await client.post(
            f"{INV}/stock-entries",
            headers=adder,
            json={
                "item_id": item.id,
                "store_id": store.id,
                "quantity": 1,
                "unit_price": "1.00",
                "entry_date": (await inv.today()).isoformat(),
            },
        )
    ).json()
    url = f"{INV}/stock-entries/{entry['id']}/attachment"
    up = await client.post(
        url, headers=adder, files={"file": ("invoice.pdf", PDF, "application/pdf")}
    )
    assert up.status_code == 200, up.text
    assert up.json()["attachment_name"] == "invoice.pdf"
    down = await client.get(url, headers=adder)
    assert down.status_code == 200
    assert down.headers["content-disposition"].startswith("attachment;")
    assert down.content == PDF

    replace = await client.post(
        url, headers=adder, files={"file": ("again.pdf", PDF, "application/pdf")}
    )
    assert replace.status_code == 403  # replacing needs item_stock:edit
    editor = await headers_for("item_stock:edit", "item_stock:view")
    evil = await client.post(
        url, headers=editor, files={"file": ("x.html", b"<html><script>", "text/html")}
    )
    assert evil.status_code == 422
    assert evil.json()["error"]["code"] == "file_rejected"
    assert (await client.delete(url, headers=editor)).status_code == 204
    assert (await client.get(url, headers=editor)).status_code == 404
    assert (await client.get(url, headers=await headers_for("item:view"))).status_code == 403


async def test_adjustments(client: AsyncClient, headers_for: Any, inv: InvFactory, db: Any) -> None:
    item, store = await inv.item(), await inv.store()
    await inv.stock_in(item, store, 4)
    headers = await headers_for("item_stock:edit", "item_stock:view")
    today = (await inv.today()).isoformat()
    body = {"item_id": item.id, "store_id": store.id, "adjustment_date": today, "reason": "Count"}
    down = await client.post(
        f"{INV}/stock-adjustments", headers=headers, json={**body, "quantity": -3}
    )
    assert down.status_code == 201
    assert down.json()["quantity"] == -3
    too_much = await client.post(
        f"{INV}/stock-adjustments", headers=headers, json={**body, "quantity": -2}
    )
    assert too_much.status_code == 409
    assert too_much.json()["error"]["code"] == "insufficient_stock"
    zero = await client.post(
        f"{INV}/stock-adjustments", headers=headers, json={**body, "quantity": 0}
    )
    assert zero.status_code == 422
    found = await client.post(
        f"{INV}/stock-adjustments", headers=headers, json={**body, "quantity": 2}
    )
    assert found.status_code == 201
    adder = await headers_for("item_stock:add")
    denied = await client.post(
        f"{INV}/stock-adjustments", headers=adder, json={**body, "quantity": 1}
    )
    assert denied.status_code == 403
    ledger = await client.get(
        f"{INV}/movements",
        headers=headers,
        params={"item_id": item.id, "movement_type": "adjustment"},
    )
    assert ledger.json()["total"] == 2
    await _assert_ledger_matches_balances(db, item.id)
