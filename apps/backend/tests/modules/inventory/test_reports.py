"""Inventory reports (JSON + CSV)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from httpx import AsyncClient

from app.modules.inventory.models import InventoryMovementType
from app.modules.inventory.stock import post_movement
from tests.factories import Factory
from tests.modules.inventory.conftest import INV, InvFactory

REPORTS = f"{INV}/reports"


async def test_stock_report_from_ledger(
    client: AsyncClient, headers_for: Any, inv: InvFactory
) -> None:
    today = await inv.today()
    item, store = await inv.item("Chalk", reorder_level=5), await inv.store()
    old = today - timedelta(days=20)
    await inv.stock_in(item, store, 10, on=old)
    await post_movement(
        inv.db, None, item_id=item.id, store_id=store.id,
        movement_type=InventoryMovementType.ISSUE, quantity=-4, on=old,
    )  # fmt: skip
    await inv.stock_in(item, store, 6, on=today)
    for kind, quantity in (
        (InventoryMovementType.ISSUE, -5),
        (InventoryMovementType.RETURN, 2),
        (InventoryMovementType.ADJUSTMENT, -1),
    ):
        await post_movement(
            inv.db, None, item_id=item.id, store_id=store.id, movement_type=kind,
            quantity=quantity, on=today,
        )  # fmt: skip
    headers = await headers_for("stock_report:view")
    r = await client.get(
        f"{REPORTS}/stock",
        headers=headers,
        params={"date_from": (today - timedelta(days=7)).isoformat(), "q": "Chalk"},
    )
    assert r.status_code == 200
    row = r.json()["items"][0]
    assert (row["opening"], row["stock_in"], row["issued"], row["returned"], row["adjusted"]) == (
        6, 6, 5, 2, -1,
    )  # fmt: skip
    assert row["closing"] == 8
    assert row["low_stock"] is False
    whole = await client.get(f"{REPORTS}/stock", headers=headers, params={"q": "Chalk"})
    assert whole.json()["items"][0]["opening"] == 0
    assert whole.json()["items"][0]["closing"] == 8
    other_store = await client.get(
        f"{REPORTS}/stock",
        headers=headers,
        params={"q": "Chalk", "store_id": (await inv.store()).id},
    )
    assert other_store.json()["items"][0]["closing"] == 0
    csv = await client.get(
        f"{REPORTS}/stock", headers=headers, params={"format": "csv", "q": "Chalk"}
    )
    assert 'filename="inventory-stock-report.csv"' in csv.headers["content-disposition"]
    assert "Chalk" in csv.text


async def test_stock_in_and_issue_reports(
    client: AsyncClient, headers_for: Any, inv: InvFactory, factory: Factory
) -> None:
    item, store, supplier = await inv.item("Marker"), await inv.store(), await inv.supplier()
    today = (await inv.today()).isoformat()
    writer = await headers_for("item_stock:add", "issue_item:add")
    await client.post(
        f"{INV}/stock-entries",
        headers=writer,
        json={
            "item_id": item.id, "store_id": store.id, "supplier_id": supplier.id, "quantity": 10,
            "unit_price": "1.50", "entry_date": today, "reference": "=HYPERLINK()",
        },
    )  # fmt: skip
    await client.post(
        f"{INV}/issues",
        headers=writer,
        json={
            "item_id": item.id, "store_id": store.id, "quantity": 2, "recipient_type": "staff",
            "recipient_id": (await factory.staff()).id, "issued_on": today,
        },
    )  # fmt: skip
    added = await client.get(
        f"{REPORTS}/stock-in",
        headers=await headers_for("add_item_report:view"),
        params={"supplier_id": supplier.id},
    )
    assert added.json()["items"][0]["total_amount"] == "15.00"
    csv = await client.get(
        f"{REPORTS}/stock-in",
        headers=await headers_for("add_item_report:view"),
        params={"supplier_id": supplier.id, "format": "csv"},
    )
    assert "'=HYPERLINK()" in csv.text  # formula injection neutralised

    issued = await client.get(
        f"{REPORTS}/issues",
        headers=await headers_for("issue_item_report:view"),
        params={"q": "Marker", "date_from": today, "date_to": today},
    )
    assert issued.json()["total"] == 1
    csv = await client.get(
        f"{REPORTS}/issues",
        headers=await headers_for("issue_item_report:view"),
        params={"q": "Marker", "format": "csv"},
    )
    assert csv.headers["content-type"].startswith("text/csv")
    assert csv.text.lstrip("﻿").startswith("Issued on,Item")


async def test_report_permissions_and_validation(client: AsyncClient, headers_for: Any) -> None:
    stock_only = await headers_for("stock_report:view")
    assert (await client.get(f"{REPORTS}/stock-in", headers=stock_only)).status_code == 403
    assert (await client.get(f"{REPORTS}/issues", headers=stock_only)).status_code == 403
    assert (
        await client.get(f"{REPORTS}/stock", headers=await headers_for("item:view"))
    ).status_code == 403
    bad = await client.get(
        f"{REPORTS}/stock",
        headers=stock_only,
        params={"date_from": "2026-05-02", "date_to": "2026-05-01"},
    )
    assert bad.status_code == 422
