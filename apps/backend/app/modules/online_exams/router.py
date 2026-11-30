"""Online examinations router (auto-discovered by ``app.main``)."""

from __future__ import annotations

from fastapi import APIRouter

from app.modules.online_exams.routes_admin import router as admin_router
from app.modules.online_exams.routes_portal import router as portal_router

router = APIRouter()
router.include_router(admin_router)
router.include_router(portal_router)
