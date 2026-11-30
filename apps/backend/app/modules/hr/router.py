"""HR router (auto-discovered by ``app.main``). Endpoints live in the ``routes_*`` modules."""

from __future__ import annotations

from fastapi import APIRouter

from app.modules.hr.routes_leave import router as leave_router
from app.modules.hr.routes_payroll import router as payroll_router
from app.modules.hr.routes_staff import router as staff_router

router = APIRouter()
# Static paths (e.g. /payslips/mine, /staff/me) are declared before their /{id} siblings
# inside each module; the modules themselves have no overlapping paths.
router.include_router(payroll_router)
router.include_router(leave_router)
router.include_router(staff_router)
