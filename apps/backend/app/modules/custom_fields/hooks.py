"""Hooks called by the students and hr services when they save a profile.

- :func:`clean_values` validates and normalises a ``custom_fields`` dict against the active
  definitions of the entity. Keys without a definition are kept as they are (legacy and
  migrated data; the owning schemas already bound their size). Values of *inactive*
  definitions cannot be changed by the client and are carried over from the stored record
  ("deactivating keeps data").
- :func:`check_create` / :func:`check_update` enforce the "required" switches of System Fields
  and of custom fields for the admin create/edit forms. On update a required value is only
  enforced when the request clears it, so records created before a field became required can
  still be edited.

Validation errors use the request-validation shape (``loc: ["body", "custom_fields", key]``) so
the frontend maps them onto the form fields.

This module only depends on its own package (it is imported by other modules' services).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ValidationFailed
from app.modules.custom_fields.models import (
    CustomFieldDefinition,
    CustomFieldEntity,
    CustomFieldSystemField,
)
from app.modules.custom_fields.system_fields import SYSTEM_FIELDS
from app.modules.custom_fields.validation import (
    MISSING,
    FieldSpec,
    clean_value,
    error_entry,
    is_empty,
)


async def definitions(db: AsyncSession, entity: CustomFieldEntity) -> list[CustomFieldDefinition]:
    stmt = (
        select(CustomFieldDefinition)
        .where(CustomFieldDefinition.entity == entity)
        .order_by(CustomFieldDefinition.sort_order, CustomFieldDefinition.id)
    )
    return list((await db.execute(stmt)).scalars())


def spec_of(defn: CustomFieldDefinition) -> FieldSpec:
    return FieldSpec(
        key=defn.key,
        field_type=defn.field_type,
        options=tuple(defn.options or ()),
        validation=defn.validation or {},
    )


def _raise(errors: list[dict[str, Any]]) -> None:
    if errors:
        raise ValidationFailed("Some fields are invalid", details=errors)


async def clean_values(
    db: AsyncSession,
    entity: CustomFieldEntity | str,
    incoming: Mapping[str, Any] | None,
    *,
    existing: Mapping[str, Any] | None = None,
    enforce_required: bool = False,
) -> dict[str, Any]:
    """Validated ``custom_fields`` to store (see the module docstring for the rules)."""
    entity = CustomFieldEntity(entity)
    stored = dict(existing or {})
    given = dict(incoming or {})
    defs = {d.key: d for d in await definitions(db, entity)}
    result: dict[str, Any] = {}
    errors: list[dict[str, Any]] = []
    for key, raw in given.items():
        defn = defs.get(key)
        if defn is None:
            if not is_empty(raw):
                result[key] = raw
            continue
        if not defn.is_active:
            continue  # carried over below
        try:
            value = clean_value(spec_of(defn), raw)
        except ValueError as exc:
            errors.append(error_entry(["custom_fields", key], str(exc)))
            continue
        if value is not MISSING:
            result[key] = value
    for key, defn in defs.items():
        if not defn.is_active and key in stored and not is_empty(stored[key]):
            result[key] = stored[key]
        if not (defn.is_active and defn.is_required) or key in result:
            continue
        cleared = key in given or not is_empty(stored.get(key))
        if (enforce_required or cleared) and not any(e["loc"][-1] == key for e in errors):
            errors.append(error_entry(["custom_fields", key], "This field is required", "missing"))
    _raise(errors)
    return result


async def required_body_fields(db: AsyncSession, entity: CustomFieldEntity) -> list[str]:
    """Body fields made mandatory through System Fields."""
    stmt = select(CustomFieldSystemField).where(
        CustomFieldSystemField.entity == entity,
        CustomFieldSystemField.is_enabled.is_(True),
        CustomFieldSystemField.is_required.is_(True),
    )
    keys = {row.field_key for row in (await db.execute(stmt)).scalars()}
    fields: list[str] = []
    for definition in SYSTEM_FIELDS[entity]:
        if definition.key in keys and definition.can_require:
            fields.extend(definition.body_fields)
    return fields


async def check_create(
    db: AsyncSession, entity: CustomFieldEntity | str, values: Mapping[str, Any]
) -> None:
    """Admin create forms: required system fields and required custom fields must be set."""
    entity = CustomFieldEntity(entity)
    errors = [
        error_entry([field], "This field is required", "missing")
        for field in await required_body_fields(db, entity)
        if is_empty(values.get(field))
    ]
    try:
        await clean_values(db, entity, values.get("custom_fields"), enforce_required=True)
    except ValidationFailed as exc:
        errors.extend(exc.details or [])
    _raise(errors)


async def check_update(
    db: AsyncSession, entity: CustomFieldEntity | str, changes: Mapping[str, Any]
) -> None:
    """Admin edit forms: a required system field may not be cleared."""
    entity = CustomFieldEntity(entity)
    _raise(
        [
            error_entry([field], "This field is required", "missing")
            for field in await required_body_fields(db, entity)
            if field in changes and is_empty(changes[field])
        ]
    )
