"""First superadmin account (from FIRST_SUPERADMIN_* settings). Never resets a password."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import utcnow
from app.core.security import hash_password, password_policy_errors
from app.modules.core_staff.models import Staff
from app.modules.roles.models import Role
from app.modules.users.models import User, UserType
from app.seeds.roles import SUPER_ADMIN

SUPERADMIN_EMPLOYEE_ID = "SA0001"


async def seed_superadmin(db: AsyncSession) -> dict[str, str]:
    settings = get_settings()
    username = settings.first_superadmin_username
    existing = (
        await db.execute(select(User).where(func.lower(User.username) == username.lower()))
    ).scalar_one_or_none()
    if existing is not None:
        return {"superadmin": f"exists ({username})"}
    password = settings.first_superadmin_password.get_secret_value()
    problems = password_policy_errors(password, username=username)
    if problems:
        raise RuntimeError(f"FIRST_SUPERADMIN_PASSWORD is not acceptable: {'; '.join(problems)}")
    role = (await db.execute(select(Role).where(Role.name == SUPER_ADMIN))).scalar_one()
    staff = (
        await db.execute(select(Staff).where(Staff.employee_id == SUPERADMIN_EMPLOYEE_ID))
    ).scalar_one_or_none()
    if staff is None:
        first, _, last = settings.first_superadmin_full_name.partition(" ")
        staff = Staff(
            employee_id=SUPERADMIN_EMPLOYEE_ID,
            first_name=first or "Super",
            last_name=last or None,
            email=settings.first_superadmin_email,
        )
        db.add(staff)
        await db.flush()
    db.add(
        User(
            username=username,
            email=settings.first_superadmin_email,
            password_hash=hash_password(password),
            user_type=UserType.STAFF,
            role_id=role.id,
            staff_id=staff.id,
            password_changed_at=utcnow(),
        )
    )
    await db.flush()
    return {"superadmin": f"created ({username})"}
