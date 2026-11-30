"""Front CMS router (auto-discovered by ``app.main``): admin ``/cms/...`` and the public
website API ``/public/cms/...``."""

from __future__ import annotations

from fastapi import APIRouter

from app.modules.cms.routes_admin import router as admin_router
from app.modules.cms.routes_public import router as public_router

router = APIRouter()
router.include_router(public_router)
router.include_router(admin_router)
