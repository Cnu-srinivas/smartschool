"""Custom-field definitions, System Fields toggles and the profile-update settings.

Rules (legacy quirks fixed, see docs/20 §8 and docs/62 §3.4-3.5):
- every action is permission-checked (legacy edit/delete/reorder had no RBAC check);
- ``key`` is a slug, unique per entity and immutable, as are ``entity`` and ``field_type``;
- a definition whose key still has stored values cannot be deleted (409 ``in_use``);
  deactivate it instead, which keeps the data;
- select options that stored values use cannot be removed (409 ``option_in_use``);
- validation rules are checked when they are saved (bounded regex, no nested quantifiers).
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.modules.custom_fields import hooks
from app.modules.custom_fields import repository as repo
from app.modules.custom_fields.models import (
    CustomFieldDefinition,
    CustomFieldEntity,
    CustomFieldProfileSettings,
    CustomFieldSystemField,
)
from app.modules.custom_fields.profile_fields import CUSTOM_PREFIX, EDITABLE_FIELDS, custom_key
from app.modules.custom_fields.schemas import (
    CustomFieldCreate,
    CustomFieldListItem,
    CustomFieldRead,
    CustomFieldReorder,
    CustomFieldSystemFieldRead,
    CustomFieldSystemFieldsRead,
    CustomFieldSystemFieldsUpdate,
    CustomFieldUpdate,
    ProfileUpdateEditableField,
    ProfileUpdateSettingsRead,
    ProfileUpdateSettingsUpdate,
)
from app.modules.custom_fields.system_fields import SYSTEM_FIELDS, get_def, toggle_for_body_field
from app.modules.custom_fields.validation import (
    KEY_PATTERN,
    DefinitionError,
    normalise_options,
    normalise_rules,
)

AUDITED = (
    "entity", "key", "label", "field_type", "options", "is_required", "validation", "help_text",
    "visible_on_table", "visible_on_portal", "sort_order", "is_active",
)  # fmt: skip
SORTABLE = {
    "sort_order": CustomFieldDefinition.sort_order,
    "label": CustomFieldDefinition.label,
    "key": CustomFieldDefinition.key,
    "entity": CustomFieldDefinition.entity,
    "created_at": CustomFieldDefinition.created_at,
}


def slugify(label: str) -> str:
    ascii_label = unicodedata.normalize("NFKD", label).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "_", ascii_label.lower()).strip("_")[:60]
    if not slug or not slug[0].isalpha():
        slug = f"field_{slug}".rstrip("_")
    return slug


def _definition_error(exc: DefinitionError) -> ValidationFailed:
    return ValidationFailed(
        exc.message,
        details=[
            {"loc": ["body", *exc.field.split(".")], "msg": exc.message, "type": "value_error"}
        ],
    )


# --- Definitions ------------------------------------------------------------------------------


async def _definition_or_404(db: AsyncSession, definition_id: int) -> CustomFieldDefinition:
    row = await db.get(CustomFieldDefinition, definition_id)
    if row is None:
        raise NotFound("Custom field not found")
    return row


async def list_definitions(
    db: AsyncSession,
    params: PageParams,
    entity: CustomFieldEntity | None,
    is_active: bool | None,
) -> Page[CustomFieldListItem]:
    stmt = repo.definitions_stmt(entity, params.search, is_active)
    stmt = apply_sort(
        stmt,
        params.sort,
        SORTABLE,
        [CustomFieldDefinition.entity, CustomFieldDefinition.sort_order, CustomFieldDefinition.id],
    )
    rows, total = await paginate(db, stmt, params)
    counts = await repo.usage_counts(db, rows)
    items = [
        CustomFieldListItem.model_validate(r).model_copy(update={"usage_count": counts[r.id]})
        for r in rows
    ]
    return Page[CustomFieldListItem](items=items, total=total, page=params.page, size=params.size)


async def active_definitions(db: AsyncSession, entity: CustomFieldEntity) -> list[CustomFieldRead]:
    return [
        CustomFieldRead.model_validate(d)
        for d in await hooks.definitions(db, entity)
        if d.is_active
    ]


async def read_definition(db: AsyncSession, definition_id: int) -> CustomFieldListItem:
    row = await _definition_or_404(db, definition_id)
    return CustomFieldListItem.model_validate(row).model_copy(
        update={"usage_count": await repo.usage_count(db, row.entity, row.key)}
    )


async def create_definition(
    db: AsyncSession, actor: CurrentUser, data: CustomFieldCreate
) -> CustomFieldListItem:
    key = data.key or slugify(data.label)
    if not KEY_PATTERN.match(key):
        raise ValidationFailed(
            "Enter a key using lowercase letters, digits and _",
            details=[{"loc": ["body", "key"], "msg": "Invalid key", "type": "value_error"}],
        )
    if await repo.key_taken(db, data.entity, key):
        raise Conflict(
            f"A {data.entity.value} field with key '{key}' already exists",
            code="key_taken",
            details={"field": "key"},
        )
    try:
        options = normalise_options(data.field_type, data.options)
        rules = normalise_rules(data.field_type, data.validation.model_dump(exclude_none=True))
    except DefinitionError as exc:
        raise _definition_error(exc) from exc
    row = CustomFieldDefinition(
        entity=data.entity,
        key=key,
        label=data.label,
        field_type=data.field_type,
        options=options,
        is_required=data.is_required,
        validation=rules,
        help_text=data.help_text,
        visible_on_table=data.visible_on_table,
        visible_on_portal=data.visible_on_portal,
        sort_order=data.sort_order,
        is_active=data.is_active,
    )
    db.add(row)
    await db.flush()
    await audit.record(db, actor, "create", "custom_field", row.id, audit.snapshot(row, AUDITED))
    await db.commit()
    return CustomFieldListItem.model_validate(row)


async def update_definition(
    db: AsyncSession, actor: CurrentUser, definition_id: int, data: CustomFieldUpdate
) -> CustomFieldListItem:
    row = await _definition_or_404(db, definition_id)
    changes = data.model_dump(exclude_unset=True)
    for required in ("label", "is_required", "visible_on_table", "visible_on_portal", "is_active"):
        if required in changes and changes[required] is None:
            raise ValidationFailed(f"{required} cannot be empty", details={"field": required})
    try:
        if "options" in changes:
            changes["options"] = normalise_options(row.field_type, changes["options"])
            removed = set(row.options or []) - set(changes["options"])
            for option in sorted(removed):
                if await repo.option_in_use(db, row.entity, row.key, option):
                    raise Conflict(
                        f"Option '{option}' is used by stored values",
                        code="option_in_use",
                        details={"field": "options", "option": option},
                    )
        if "validation" in changes:
            changes["validation"] = normalise_rules(
                row.field_type,
                {k: v for k, v in (changes["validation"] or {}).items() if v is not None},
            )
    except DefinitionError as exc:
        raise _definition_error(exc) from exc
    if "sort_order" in changes and changes["sort_order"] is None:
        changes["sort_order"] = 0
    before = audit.snapshot(row, AUDITED)
    for key, value in changes.items():
        setattr(row, key, value)
    await db.flush()
    await audit.record(
        db,
        actor,
        "update",
        "custom_field",
        row.id,
        audit.diff(before, audit.snapshot(row, AUDITED)),
    )
    await db.commit()
    return await read_definition(db, row.id)


async def delete_definition(db: AsyncSession, actor: CurrentUser, definition_id: int) -> None:
    row = await _definition_or_404(db, definition_id)
    used = await repo.usage_count(db, row.entity, row.key)
    if used:
        raise Conflict(
            f"{used} record(s) store a value for this field; deactivate it instead",
            code="in_use",
            details={"usage_count": used},
        )
    await audit.record(db, actor, "delete", "custom_field", row.id, audit.snapshot(row, AUDITED))
    await db.delete(row)
    await db.commit()


async def reorder_definitions(
    db: AsyncSession, actor: CurrentUser, data: CustomFieldReorder
) -> list[CustomFieldRead]:
    rows = {}
    for item in data.items:
        rows[item.id] = await _definition_or_404(db, item.id)
        rows[item.id].sort_order = item.sort_order
    await audit.record(
        db,
        actor,
        "reorder",
        "custom_field",
        None,
        {"order": {str(i.id): i.sort_order for i in data.items}},
    )
    await db.commit()
    return [CustomFieldRead.model_validate(r) for r in rows.values()]


# --- System fields ----------------------------------------------------------------------------


async def read_system_fields(
    db: AsyncSession, entity: CustomFieldEntity
) -> CustomFieldSystemFieldsRead:
    overrides = await repo.system_overrides(db, entity)
    fields = []
    for definition in SYSTEM_FIELDS[entity]:
        row = overrides.get(definition.key)
        enabled = row.is_enabled if row else True
        fields.append(
            CustomFieldSystemFieldRead(
                entity=entity,
                key=definition.key,
                group=definition.group,
                is_enabled=enabled,
                is_required=bool(row and row.is_required and enabled and definition.can_require),
                can_require=definition.can_require,
            )
        )
    return CustomFieldSystemFieldsRead(entity=entity, fields=fields)


async def update_system_fields(
    db: AsyncSession,
    actor: CurrentUser,
    entity: CustomFieldEntity,
    data: CustomFieldSystemFieldsUpdate,
) -> CustomFieldSystemFieldsRead:
    errors: list[dict[str, Any]] = []
    for index, change in enumerate(data.fields):
        definition = get_def(entity, change.key)
        if definition is None:
            errors.append(
                {
                    "loc": ["body", "fields", index, "key"],
                    "msg": "Unknown field",
                    "type": "value_error",
                }
            )
        elif change.is_required and not definition.can_require:
            errors.append(
                {
                    "loc": ["body", "fields", index, "is_required"],
                    "msg": "This field cannot be made required",
                    "type": "value_error",
                }
            )
        elif change.is_required and not change.is_enabled:
            errors.append(
                {
                    "loc": ["body", "fields", index, "is_required"],
                    "msg": "A hidden field cannot be required",
                    "type": "value_error",
                }
            )
    if errors:
        raise ValidationFailed("Some system fields are invalid", details=errors)
    overrides = await repo.system_overrides(db, entity)
    changed: dict[str, Any] = {}
    for change in data.fields:
        row = overrides.get(change.key)
        if row is None:
            row = CustomFieldSystemField(entity=entity, field_key=change.key)
            db.add(row)
            overrides[change.key] = row
        before = (row.is_enabled, row.is_required)
        row.is_enabled = change.is_enabled
        row.is_required = change.is_required
        if before != (change.is_enabled, change.is_required):
            changed[change.key] = {"enabled": change.is_enabled, "required": change.is_required}
    await db.flush()
    await audit.record(db, actor, "update", "system_fields", entity.value, changed)
    await db.commit()
    return await read_system_fields(db, entity)


async def disabled_system_fields(db: AsyncSession, entity: CustomFieldEntity) -> set[str]:
    overrides = await repo.system_overrides(db, entity)
    return {key for key, row in overrides.items() if not row.is_enabled}


# --- Profile update settings ------------------------------------------------------------------


async def available_profile_fields(db: AsyncSession) -> list[ProfileUpdateEditableField]:
    """Built-in editable fields (``available`` False when hidden by System Fields) and the
    active student custom fields as ``custom:<key>``."""
    hidden = await disabled_system_fields(db, CustomFieldEntity.STUDENT)
    fields: list[ProfileUpdateEditableField] = []
    for f in EDITABLE_FIELDS:
        toggle = toggle_for_body_field(CustomFieldEntity.STUDENT, f.key)
        fields.append(
            ProfileUpdateEditableField(
                key=f.key,
                target=f.target,
                group=f.group,
                available=not (toggle and toggle.key in hidden),
            )
        )
    for d in await hooks.definitions(db, CustomFieldEntity.STUDENT):
        if d.is_active:
            fields.append(
                ProfileUpdateEditableField(
                    key=f"{CUSTOM_PREFIX}{d.key}", target="custom", group="custom", label=d.label
                )
            )
    return fields


async def profile_settings_row(db: AsyncSession) -> CustomFieldProfileSettings:
    row = await repo.profile_settings(db)
    if row is None:
        row = CustomFieldProfileSettings(student_fields=[], parent_fields=[])
        db.add(row)
        await db.flush()
    return row


async def read_profile_settings(db: AsyncSession) -> ProfileUpdateSettingsRead:
    row = await profile_settings_row(db)
    await db.commit()
    return ProfileUpdateSettingsRead(
        student_enabled=row.student_enabled,
        parent_enabled=row.parent_enabled,
        requires_approval=row.requires_approval,
        student_fields=list(row.student_fields or []),
        parent_fields=list(row.parent_fields or []),
        available_fields=await available_profile_fields(db),
        updated_at=row.updated_at,
    )


async def update_profile_settings(
    db: AsyncSession, actor: CurrentUser, data: ProfileUpdateSettingsUpdate
) -> ProfileUpdateSettingsRead:
    row = await profile_settings_row(db)
    changes = data.model_dump(exclude_unset=True)
    known = {f.key for f in await available_profile_fields(db)}
    errors = []
    for panel in ("student_fields", "parent_fields"):
        if panel not in changes:
            continue
        if changes[panel] is None:
            changes[panel] = []
        unknown = [k for k in changes[panel] if k not in known]
        if unknown:
            errors.append(
                {
                    "loc": ["body", panel],
                    "msg": f"Unknown field(s): {', '.join(sorted(unknown))}",
                    "type": "value_error",
                }
            )
        changes[panel] = list(dict.fromkeys(changes[panel]))
    for flag in ("student_enabled", "parent_enabled", "requires_approval"):
        if flag in changes and changes[flag] is None:
            changes.pop(flag)
    if errors:
        raise ValidationFailed("Some profile fields are unknown", details=errors)
    fields = (
        "student_enabled",
        "parent_enabled",
        "requires_approval",
        "student_fields",
        "parent_fields",
    )
    before = audit.snapshot(row, fields)
    for key, value in changes.items():
        setattr(row, key, value)
    await db.flush()
    await audit.record(
        db,
        actor,
        "update",
        "student_profile_update_settings",
        row.id,
        audit.diff(before, audit.snapshot(row, fields)),
    )
    await db.commit()
    return await read_profile_settings(db)


def is_custom(key: str) -> bool:
    return custom_key(key) is not None
