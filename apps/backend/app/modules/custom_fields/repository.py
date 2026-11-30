"""Queries for custom fields, system fields and profile requests (no business rules).

Usage counts read the shared ``students`` / ``staff`` JSONB columns (foundation models);
soft-deleted records count too, because their data is still stored.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import Select, and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import like_pattern
from app.modules.core_staff.models import Staff
from app.modules.core_students.models import Student
from app.modules.custom_fields.models import (
    CustomFieldDefinition,
    CustomFieldEntity,
    CustomFieldProfileRequest,
    CustomFieldProfileSettings,
    CustomFieldSystemField,
    ProfileRequestStatus,
)

_COLUMNS = {
    CustomFieldEntity.STUDENT: (Student, Student.custom_fields),
    CustomFieldEntity.STAFF: (Staff, Staff.custom_fields),
}


def definitions_stmt(
    entity: CustomFieldEntity | None, search: str | None, is_active: bool | None
) -> Select[Any]:
    stmt = select(CustomFieldDefinition)
    if entity is not None:
        stmt = stmt.where(CustomFieldDefinition.entity == entity)
    if is_active is not None:
        stmt = stmt.where(CustomFieldDefinition.is_active.is_(is_active))
    if search:
        pattern = like_pattern(search)
        stmt = stmt.where(
            CustomFieldDefinition.label.ilike(pattern, escape="\\")
            | CustomFieldDefinition.key.ilike(pattern, escape="\\")
        )
    return stmt


async def key_taken(db: AsyncSession, entity: CustomFieldEntity, key: str) -> bool:
    stmt = select(CustomFieldDefinition.id).where(
        CustomFieldDefinition.entity == entity, CustomFieldDefinition.key == key
    )
    return (await db.execute(stmt.limit(1))).first() is not None


def _has_value(column: Any, key: str) -> Any:
    return and_(column.has_key(key), column[key].astext.notin_(["", "[]"]))


async def usage_count(db: AsyncSession, entity: CustomFieldEntity, key: str) -> int:
    model, column = _COLUMNS[entity]
    stmt = select(func.count()).select_from(model).where(_has_value(column, key))
    return int((await db.execute(stmt)).scalar_one())


async def usage_counts(
    db: AsyncSession, definitions: list[CustomFieldDefinition]
) -> dict[int, int]:
    return {d.id: await usage_count(db, d.entity, d.key) for d in definitions}


async def option_in_use(db: AsyncSession, entity: CustomFieldEntity, key: str, option: str) -> bool:
    """A select stores the option as a string, a multiselect inside a list."""
    model, column = _COLUMNS[entity]
    as_text = column[key].astext == option
    in_list = and_(func.jsonb_typeof(column[key]) == "array", column[key].contains([option]))
    stmt = select(model.id).where(column.has_key(key), as_text | in_list).limit(1)
    return (await db.execute(stmt)).first() is not None


async def system_overrides(
    db: AsyncSession, entity: CustomFieldEntity
) -> dict[str, CustomFieldSystemField]:
    stmt = select(CustomFieldSystemField).where(CustomFieldSystemField.entity == entity)
    return {row.field_key: row for row in (await db.execute(stmt)).scalars()}


async def profile_settings(db: AsyncSession) -> CustomFieldProfileSettings | None:
    stmt = select(CustomFieldProfileSettings).limit(1)
    return (await db.execute(stmt)).scalar_one_or_none()


def requests_stmt(status: ProfileRequestStatus | None, student_id: int | None) -> Select[Any]:
    stmt = select(CustomFieldProfileRequest)
    if status is not None:
        stmt = stmt.where(CustomFieldProfileRequest.status == status)
    if student_id is not None:
        stmt = stmt.where(CustomFieldProfileRequest.student_id == student_id)
    return stmt


async def pending_request(db: AsyncSession, student_id: int) -> CustomFieldProfileRequest | None:
    stmt = select(CustomFieldProfileRequest).where(
        CustomFieldProfileRequest.student_id == student_id,
        CustomFieldProfileRequest.status == ProfileRequestStatus.PENDING,
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def last_request(db: AsyncSession, student_id: int) -> CustomFieldProfileRequest | None:
    stmt = (
        select(CustomFieldProfileRequest)
        .where(CustomFieldProfileRequest.student_id == student_id)
        .order_by(CustomFieldProfileRequest.created_at.desc(), CustomFieldProfileRequest.id.desc())
        .limit(1)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def request_for_update(db: AsyncSession, request_id: int) -> CustomFieldProfileRequest | None:
    stmt = (
        select(CustomFieldProfileRequest)
        .where(CustomFieldProfileRequest.id == request_id)
        .with_for_update()
    )
    return (await db.execute(stmt)).scalar_one_or_none()
