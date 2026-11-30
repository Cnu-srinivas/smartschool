"""Inventory router (auto-discovered by ``app.main``). Every route refuses with
``403 module_disabled`` while the inventory module is switched off."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.core.deps import CurrentUserDep, DbSession
from app.modules.inventory.common import ensure_enabled
from app.modules.inventory.routes_masters import router as masters_router
from app.modules.inventory.routes_reports import router as reports_router
from app.modules.inventory.routes_stock import router as stock_router


async def require_inventory_module(db: DbSession, _: CurrentUserDep) -> None:
    await ensure_enabled(db)


router = APIRouter(dependencies=[Depends(require_inventory_module)])
# Static paths are declared before their /{id} siblings inside each module.
router.include_router(reports_router)
router.include_router(masters_router)
router.include_router(stock_router)
