"""Two clerks issuing the last units at the same moment: the balance lock lets one win."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import date
from typing import Any

import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.db import utcnow
from app.core.errors import Conflict
from app.modules.core_staff.models import Staff
from app.modules.inventory import issues
from app.modules.inventory.models import (
    InventoryCategory,
    InventoryIssue,
    InventoryItem,
    InventoryMovementType,
    InventoryRecipientType,
    InventoryStockBalance,
    InventoryStockMovement,
    InventoryStore,
)
from app.modules.inventory.schemas import InventoryIssueCreate
from app.modules.inventory.stock import post_movement
from tests.conftest import TEST_DATABASE_URL


@pytest.fixture
async def committed() -> AsyncIterator[tuple[AsyncEngine, dict[str, Any]]]:
    """An item with 5 units in one store and a staff member, committed."""
    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    tag = utcnow().strftime("%H%M%S%f")
    async with AsyncSession(engine, expire_on_commit=False) as db:
        category = InventoryCategory(name=f"Conc {tag}")
        store = InventoryStore(name=f"Conc {tag}", code=f"C{tag}")
        staff = Staff(employee_id=f"IC{tag}", first_name="Conc")
        db.add_all([category, store, staff])
        await db.flush()
        item = InventoryItem(category_id=category.id, name=f"Conc {tag}", unit="pcs")
        db.add(item)
        await db.flush()
        await post_movement(
            db, None, item_id=item.id, store_id=store.id, movement_type=InventoryMovementType.IN,
            quantity=5, on=date.today(),
        )  # fmt: skip
        await db.commit()
        ids = {"item": item.id, "store": store.id, "staff": staff.id, "category": category.id}
    yield engine, ids
    async with AsyncSession(engine) as db:
        await db.execute(
            delete(InventoryStockMovement).where(InventoryStockMovement.item_id == ids["item"])
        )
        await db.execute(delete(InventoryIssue).where(InventoryIssue.item_id == ids["item"]))
        await db.execute(
            delete(InventoryStockBalance).where(InventoryStockBalance.item_id == ids["item"])
        )
        await db.execute(delete(InventoryItem).where(InventoryItem.id == ids["item"]))
        await db.execute(delete(InventoryStore).where(InventoryStore.id == ids["store"]))
        await db.execute(delete(InventoryCategory).where(InventoryCategory.id == ids["category"]))
        await db.execute(delete(Staff).where(Staff.id == ids["staff"]))
        await db.execute(
            text(
                "DELETE FROM audit_logs"
                " WHERE entity_type = 'inventory_issue' AND actor_user_id IS NULL"
            )
        )
        await db.commit()
    await engine.dispose()


async def test_concurrent_issues_cannot_oversell(committed: Any) -> None:
    engine, ids = committed
    started = asyncio.Event()
    data = InventoryIssueCreate(
        item_id=ids["item"],
        store_id=ids["store"],
        quantity=4,
        recipient_type=InventoryRecipientType.STAFF,
        recipient_id=ids["staff"],
        issued_on=date.today(),
    )

    async def issue(hold: bool) -> str:
        async with AsyncSession(engine, expire_on_commit=False) as db:
            try:
                await issues.issue_locked(db, None, data, date.today())
                if hold:  # keep the balance row locked while the other clerk tries
                    started.set()
                    await asyncio.sleep(0.5)
                await db.commit()
                return "ok"
            except Conflict as exc:
                await db.rollback()
                return exc.code

    async def later() -> str:
        await started.wait()
        return await issue(False)

    results = await asyncio.gather(issue(True), later())
    assert sorted(results) == ["insufficient_stock", "ok"]
    async with AsyncSession(engine) as db:
        ledger = await db.scalar(
            select(func.sum(InventoryStockMovement.quantity)).where(
                InventoryStockMovement.item_id == ids["item"]
            )
        )
        balance = await db.scalar(
            select(InventoryStockBalance.quantity).where(
                InventoryStockBalance.item_id == ids["item"]
            )
        )
        assert ledger == 1
        assert balance == 1
