"""Inventory test helpers."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.dashboard.service import school_today
from app.modules.inventory.models import (
    InventoryCategory,
    InventoryItem,
    InventoryMovementType,
    InventoryStore,
    InventorySupplier,
)
from app.modules.inventory.stock import post_movement
from tests.factories import Factory, next_id

API = "/api/v1"
INV = f"{API}/inventory"


class InvFactory:
    def __init__(self, db: AsyncSession, factory: Factory) -> None:
        self.db = db
        self.factory = factory

    async def today(self) -> date:
        return await school_today(self.db)

    async def category(self, name: str | None = None, **fields: Any) -> InventoryCategory:
        obj = InventoryCategory(name=name or f"Category {next_id()}", **fields)
        self.db.add(obj)
        await self.db.flush()
        return obj

    async def store(self, name: str | None = None, **fields: Any) -> InventoryStore:
        n = next_id()
        obj = InventoryStore(name=name or f"Store {n}", code=fields.pop("code", f"S{n}"), **fields)
        self.db.add(obj)
        await self.db.flush()
        return obj

    async def supplier(self, name: str | None = None, **fields: Any) -> InventorySupplier:
        obj = InventorySupplier(name=name or f"Supplier {next_id()}", **fields)
        self.db.add(obj)
        await self.db.flush()
        return obj

    async def item(
        self, name: str | None = None, *, category: InventoryCategory | None = None, **fields: Any
    ) -> InventoryItem:
        category = category or await self.category()
        obj = InventoryItem(
            name=name or f"Item {next_id()}",
            category_id=category.id,
            unit=fields.pop("unit", "pcs"),
            **fields,
        )
        self.db.add(obj)
        await self.db.flush()
        return obj

    async def stock_in(
        self, item: InventoryItem, store: InventoryStore, quantity: int, on: date | None = None
    ) -> None:
        await post_movement(
            self.db,
            None,
            item_id=item.id,
            store_id=store.id,
            movement_type=InventoryMovementType.IN,
            quantity=quantity,
            on=on or await self.today(),
        )


@pytest.fixture
def inv(db: AsyncSession, factory: Factory) -> InvFactory:
    return InvFactory(db, factory)
