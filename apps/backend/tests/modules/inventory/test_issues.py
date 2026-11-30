"""Issuing items, returns and cancellation."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from httpx import AsyncClient
from sqlalchemy import func, select

from app.modules.core_staff.models import Department
from app.modules.inventory.models import InventoryIssue
from tests.factories import Factory
from tests.modules.inventory.conftest import INV, InvFactory

ISSUE = ("issue_item:view", "issue_item:add", "issue_item:edit", "issue_item:delete")


async def _stocked(inv: InvFactory, quantity: int = 10) -> tuple[Any, Any]:
    item, store = await inv.item(), await inv.store()
    await inv.stock_in(item, store, quantity)
    return item, store


async def test_issue_to_each_recipient_type(
    client: AsyncClient, headers_for: Any, inv: InvFactory, factory: Factory, db: Any
) -> None:
    item, store = await _stocked(inv)
    headers = await headers_for(*ISSUE, "item:view")
    today = (await inv.today()).isoformat()
    staff = await factory.staff(first_name="Ola", last_name="N", employee_id="E-OLA")
    kid = await factory.student(first_name="Tim", admission_no="ADM-TIM")
    department = Department(name="Science Dept")
    db.add(department)
    await db.flush()
    for kind, target, quantity, label in (
        ("staff", staff.id, 2, "Ola N (E-OLA)"),
        ("student", kid.id, 1, "Tim (ADM-TIM)"),
        ("department", department.id, 3, "Science Dept"),
    ):
        r = await client.post(
            f"{INV}/issues",
            headers=headers,
            json={
                "item_id": item.id, "store_id": store.id, "quantity": quantity,
                "recipient_type": kind, "recipient_id": target, "issued_on": today,
            },
        )  # fmt: skip
        assert r.status_code == 201, r.text
        assert r.json()["recipient_name"] == label
        assert r.json()["outstanding"] == quantity
    stock = await client.get(f"{INV}/items/{item.id}/stock", headers=headers)
    assert stock.json()["quantity"] == 4
    listed = await client.get(
        f"{INV}/issues", headers=headers, params={"recipient_type": "student"}
    )
    assert listed.json()["total"] == 1


async def test_cannot_issue_more_than_available(
    client: AsyncClient, headers_for: Any, inv: InvFactory, factory: Factory, db: Any
) -> None:
    item, store = await _stocked(inv, 3)
    other_store = await inv.store()
    await inv.stock_in(item, other_store, 50)  # stock elsewhere does not count
    headers = await headers_for(*ISSUE)
    staff = await factory.staff()
    body = {
        "item_id": item.id, "store_id": store.id, "quantity": 4, "recipient_type": "staff",
        "recipient_id": staff.id, "issued_on": (await inv.today()).isoformat(),
    }  # fmt: skip
    r = await client.post(f"{INV}/issues", headers=headers, json=body)
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "insufficient_stock"
    assert r.json()["error"]["details"] == {"available": 3, "requested": 4}
    # The refused issue left no document behind.
    count = await db.scalar(select(func.count()).where(InventoryIssue.item_id == item.id))
    assert count == 0
    assert (
        await client.post(f"{INV}/issues", headers=headers, json={**body, "quantity": 3})
    ).status_code == 201
    zero = await client.post(f"{INV}/issues", headers=headers, json={**body, "quantity": 0})
    assert zero.status_code == 422
    negative = await client.post(f"{INV}/issues", headers=headers, json={**body, "quantity": -2})
    assert negative.status_code == 422


async def test_partial_and_full_return(
    client: AsyncClient,
    headers_for: Any,
    inv: InvFactory,
    factory: Factory,
    superadmin_headers: Any,
) -> None:
    item, store = await _stocked(inv, 10)
    headers = await headers_for(*ISSUE, "item:view")
    today = await inv.today()
    issued = (
        await client.post(
            f"{INV}/issues",
            headers=headers,
            json={
                "item_id": item.id,
                "store_id": store.id,
                "quantity": 6,
                "recipient_type": "staff",
                "recipient_id": (await factory.staff()).id,
                "issued_on": (today - timedelta(days=5)).isoformat(),
                "expected_return_on": (today - timedelta(days=1)).isoformat(),
            },
        )
    ).json()
    assert issued["overdue"] is True
    overdue = await client.get(f"{INV}/issues", headers=headers, params={"overdue": "true"})
    assert issued["id"] in [i["id"] for i in overdue.json()["items"]]

    url = f"{INV}/issues/{issued['id']}/return"
    part = await client.post(url, headers=headers, json={"quantity": 2})
    assert part.status_code == 200
    assert part.json()["status"] == "issued"
    assert part.json()["returned_quantity"] == 2
    assert part.json()["outstanding"] == 4
    too_many = await client.post(url, headers=headers, json={"quantity": 5})
    assert too_many.status_code == 422
    early = await client.post(
        url, headers=headers, json={"returned_on": (today - timedelta(days=9)).isoformat()}
    )
    assert early.status_code == 422
    rest = await client.post(url, headers=headers, json={})
    assert rest.json()["status"] == "returned"
    assert rest.json()["returned_on"] == today.isoformat()
    assert rest.json()["overdue"] is False
    again = await client.post(url, headers=headers, json={})
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "issue_closed"
    stock = await client.get(f"{INV}/items/{item.id}/stock", headers=headers)
    assert stock.json()["quantity"] == 10
    logs = await client.get(
        "/api/v1/audit-logs",
        headers=superadmin_headers,
        params={"entity_type": "inventory_issue", "entity_id": str(issued["id"])},
    )
    assert [e["action"] for e in logs.json()["items"]].count("return") == 2


async def test_cancel_issue(
    client: AsyncClient, headers_for: Any, inv: InvFactory, factory: Factory
) -> None:
    item, store = await _stocked(inv, 5)
    headers = await headers_for(*ISSUE, "item:view")
    body = {
        "item_id": item.id, "store_id": store.id, "quantity": 2, "recipient_type": "staff",
        "recipient_id": (await factory.staff()).id, "issued_on": (await inv.today()).isoformat(),
    }  # fmt: skip
    first = (await client.post(f"{INV}/issues", headers=headers, json=body)).json()
    assert (await client.delete(f"{INV}/issues/{first['id']}", headers=headers)).status_code == 204
    detail = await client.get(f"{INV}/issues/{first['id']}", headers=headers)
    assert detail.json()["status"] == "cancelled"
    assert detail.json()["outstanding"] == 0
    second = (await client.post(f"{INV}/issues", headers=headers, json=body)).json()
    await client.post(f"{INV}/issues/{second['id']}/return", headers=headers, json={"quantity": 1})
    blocked = await client.delete(f"{INV}/issues/{second['id']}", headers=headers)
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "issue_partly_returned"
    stock = await client.get(f"{INV}/items/{item.id}/stock", headers=headers)
    assert stock.json()["quantity"] == 4
    viewer = await headers_for("issue_item:view")
    assert (await client.delete(f"{INV}/issues/{second['id']}", headers=viewer)).status_code == 403


async def test_issue_validation(
    client: AsyncClient, headers_for: Any, inv: InvFactory, factory: Factory
) -> None:
    item, store = await _stocked(inv)
    headers = await headers_for(*ISSUE)
    today = await inv.today()
    base = {
        "item_id": item.id, "store_id": store.id, "quantity": 1, "recipient_type": "staff",
        "recipient_id": (await factory.staff()).id, "issued_on": today.isoformat(),
    }  # fmt: skip
    inactive = await factory.staff(is_active=False)
    r = await client.post(
        f"{INV}/issues", headers=headers, json={**base, "recipient_id": inactive.id}
    )
    assert r.status_code == 422
    missing = await client.post(
        f"{INV}/issues", headers=headers, json={**base, "recipient_type": "student"}
    )
    assert missing.status_code == 422
    backwards = await client.post(
        f"{INV}/issues",
        headers=headers,
        json={**base, "expected_return_on": (today - timedelta(days=1)).isoformat()},
    )
    assert backwards.status_code == 422
    future = await client.post(
        f"{INV}/issues",
        headers=headers,
        json={**base, "issued_on": (today + timedelta(days=1)).isoformat()},
    )
    assert future.status_code == 422
    denied = await client.post(
        f"{INV}/issues", headers=await headers_for("issue_item:view"), json=base
    )
    assert denied.status_code == 403
