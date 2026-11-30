"""Public inventory API for other modules. Implementation lives in ``masters``, ``stock``,
``issues`` and ``reports``; other modules should only import from here."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.inventory.models import InventoryStockMovement


async def item_stock_total(db: AsyncSession, item_id: int, store_id: int | None = None) -> int:
    """Current stock of an item (all stores, or one), from the ledger."""
    stmt = select(func.coalesce(func.sum(InventoryStockMovement.quantity), 0)).where(
        InventoryStockMovement.item_id == item_id
    )
    if store_id is not None:
        stmt = stmt.where(InventoryStockMovement.store_id == store_id)
    return int((await db.execute(stmt)).scalar_one())
