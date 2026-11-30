"""Helpers shared by the HR services: HR settings, staff lookups, login-role lookups."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser, get_school_settings_row
from app.core.errors import NotFound, PermissionDenied, ValidationFailed
from app.modules.core_staff.models import Staff
from app.modules.hr.schemas import HrSettings, HrSettingsUpdate, RoleRef
from app.modules.roles.models import Role
from app.modules.users.models import User, UserType
from app.workers.queue import JobQueue

logger = structlog.get_logger(__name__)
SETTINGS_KEY = "hr"


# --- HR settings (school_settings.extra["hr"]) --------------------------------------------------


async def get_hr_settings(db: AsyncSession) -> HrSettings:
    row = await get_school_settings_row(db)
    raw: dict[str, Any] = dict((row.extra or {}).get(SETTINGS_KEY) or {}) if row else {}
    try:
        return HrSettings.model_validate(raw)
    except ValueError:  # pragma: no cover - corrupted settings fall back to defaults
        logger.warning("hr_settings_invalid", raw=raw)
        return HrSettings()


async def update_hr_settings(
    db: AsyncSession, actor: CurrentUser, data: HrSettingsUpdate
) -> HrSettings:
    row = await get_school_settings_row(db)
    if row is None:
        raise ValidationFailed("School settings are not initialised")
    current = await get_hr_settings(db)
    changes = data.model_dump(exclude_unset=True)
    if "weekend_days" in changes and changes["weekend_days"] is not None:
        changes["weekend_days"] = sorted(set(changes["weekend_days"]))
        if len(changes["weekend_days"]) >= 7:
            raise ValidationFailed("At least one working day is required")
    if changes.get("salary_expense_head_id") is not None:
        from app.modules.finance.service import expense_head_usable

        if not await expense_head_usable(db, changes["salary_expense_head_id"]):
            raise ValidationFailed(
                "Unknown or inactive expense head",
                details={"salary_expense_head_id": changes["salary_expense_head_id"]},
            )
    # None clears the notification email and the salary expense head; for the other keys
    # None means "unchanged".
    clearable = {"leave_notification_email", "salary_expense_head_id"}
    update = {
        k: (str(v) if k == "leave_notification_email" and v is not None else v)
        for k, v in changes.items()
        if v is not None or k in clearable
    }
    updated = current.model_copy(update=update)
    before = current.model_dump(mode="json")
    after = updated.model_dump(mode="json")
    extra = dict(row.extra or {})
    extra[SETTINGS_KEY] = after
    row.extra = extra  # reassign so the JSONB change is detected
    await audit.record(db, actor, "update", "hr_settings", row.id, audit.diff(before, after))
    await db.commit()
    return updated


# --- Holidays ---------------------------------------------------------------------------------


async def school_holidays(db: AsyncSession, start: date, end: date) -> set[date]:
    """School-wide holidays in ``[start, end]``, from the attendance module's service (HR
    does not query that module's tables directly)."""
    from app.modules.attendance.service import school_holiday_dates

    return await school_holiday_dates(db, start, end)


# --- Staff ------------------------------------------------------------------------------------


async def get_staff_or_404(db: AsyncSession, staff_id: int) -> Staff:
    staff = await db.get(Staff, staff_id)
    if staff is None or staff.deleted_at is not None:
        raise NotFound("Staff member not found")
    return staff


def own_staff_id(actor: CurrentUser) -> int | None:
    return actor.user.staff_id if actor.is_staff else None


def require_own_staff_id(actor: CurrentUser) -> int:
    staff_id = own_staff_id(actor)
    if staff_id is None:
        raise ValidationFailed(
            "Your account is not linked to a staff record", code="no_staff_record"
        )
    return staff_id


def ensure_profile_access(actor: CurrentUser, staff_id: int) -> None:
    """Own record always; someone else's needs ``staff_profile_other:view`` (legacy B10)."""
    if own_staff_id(actor) == staff_id:
        return
    if not actor.has("staff_profile_other", "view"):
        raise PermissionDenied(
            "You cannot view other staff members' profiles",
            details={"required": "staff_profile_other:view"},
        )


async def accounts_for(db: AsyncSession, staff_ids: Iterable[int]) -> dict[int, User]:
    ids = list(set(staff_ids))
    if not ids:
        return {}
    stmt = select(User).where(
        User.staff_id.in_(ids), User.deleted_at.is_(None), User.user_type == UserType.STAFF
    )
    return {u.staff_id: u for u in (await db.execute(stmt)).scalars() if u.staff_id is not None}


def role_ref(user: User | None) -> RoleRef | None:
    if user is None or user.role is None:
        return None
    return RoleRef(id=user.role.id, name=user.role.name, is_superadmin=user.role.is_superadmin)


async def role_ids_for(db: AsyncSession, staff_ids: Iterable[int]) -> dict[int, int]:
    accounts = await accounts_for(db, staff_ids)
    return {sid: u.role_id for sid, u in accounts.items() if u.role_id is not None}


async def staff_ids_for_role(db: AsyncSession, role_id: int) -> list[int]:
    stmt = select(User.staff_id).where(
        User.role_id == role_id, User.deleted_at.is_(None), User.staff_id.is_not(None)
    )
    return [sid for sid in (await db.execute(stmt)).scalars() if sid is not None]


async def get_role_or_404(db: AsyncSession, role_id: int) -> Role:
    role = await db.get(Role, role_id)
    if role is None:
        raise NotFound("Role not found")
    return role


def decimal_str(value: Decimal) -> str:
    return format(value, "f")


def csv_safe(value: object) -> object:
    """Neutralise spreadsheet formula injection in exported CSV cells."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


# --- Notifications ----------------------------------------------------------------------------


async def notify(
    queue: JobQueue | None, *, to: list[str], template: str, context: dict[str, Any]
) -> None:
    """Best effort: enqueue the generic ``send_email`` job; never fail the request."""
    recipients = [r for r in to if r]
    if queue is None or not recipients:
        return
    try:
        await queue.enqueue("send_email", to=recipients, template=template, context=context)
    except Exception:  # notifications must not break the business action
        logger.warning("hr_notification_failed", template=template, exc_info=True)
