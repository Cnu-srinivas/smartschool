"""Idempotent seeders: ``uv run python -m app.seeds``."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.seeds.defaults import seed_defaults
from app.seeds.permissions import seed_permissions
from app.seeds.roles import seed_roles
from app.seeds.superadmin import seed_superadmin


async def run_all(db: AsyncSession, *, with_superadmin: bool = True) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "permissions": await seed_permissions(db),
        "roles": await seed_roles(db),
        "defaults": await seed_defaults(db),
    }
    if with_superadmin:
        summary["superadmin"] = await seed_superadmin(db)
    summary.update(await seed_module_defaults(db))
    await db.commit()
    return summary


async def seed_module_defaults(db: AsyncSession) -> dict[str, Any]:
    """Module defaults (idempotent). Imported lazily so the foundation seeds don't depend on
    the modules. Data the school may delete (grading scale, leave types) is only seeded
    while its table is empty; event notification templates need no rows (the defaults live
    in ``communications.events`` and are used until an admin customises them)."""
    from app.modules.attendance.service import ensure_default_types as attendance_types
    from app.modules.exams.service import ensure_default_grading_scale
    from app.modules.hr.attendance_service import ensure_default_types as staff_types
    from app.modules.hr.leave_service import ensure_default_leave_types
    from app.modules.payments.service import ensure_gateway_rows

    summary: dict[str, Any] = {"attendance_types": len(await attendance_types(db))}
    await staff_types(db)
    summary["staff_attendance_types"] = "ok"
    summary["grading_scale_created"] = await ensure_default_grading_scale(db)
    summary["leave_types_created"] = await ensure_default_leave_types(db)
    summary["payment_gateways_created"] = await ensure_gateway_rows(db)
    return summary


__all__ = [
    "run_all",
    "seed_defaults",
    "seed_module_defaults",
    "seed_permissions",
    "seed_roles",
    "seed_superadmin",
]
