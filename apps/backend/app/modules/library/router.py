"""Library router (auto-discovered by ``app.main``).

Admin routes refuse with ``403 module_disabled`` while the library module is switched off
(legacy controllers never checked the toggle). Portal routes check the module and the
portal feature themselves.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.core.deps import CurrentUserDep, DbSession
from app.modules.library.common import ensure_enabled
from app.modules.library.routes_catalog import router as catalog_router
from app.modules.library.routes_circulation import router as circulation_router
from app.modules.library.routes_portal import router as portal_router
from app.modules.library.routes_reports import router as reports_router


async def require_library_module(db: DbSession, _: CurrentUserDep) -> None:
    await ensure_enabled(db)


router = APIRouter()
admin = APIRouter(dependencies=[Depends(require_library_module)])
# Static paths are declared before their /{id} siblings inside each module.
admin.include_router(reports_router)
admin.include_router(catalog_router)
admin.include_router(circulation_router)
router.include_router(admin)
router.include_router(portal_router)
