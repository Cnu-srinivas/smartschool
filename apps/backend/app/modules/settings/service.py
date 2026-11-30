"""School settings (single row). Module toggles are validated against the catalog."""

from __future__ import annotations

from typing import Any

from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser
from app.core.errors import ValidationFailed
from app.core.permissions import core_module_keys, module_keys, portal_feature_keys
from app.core.storage import FileKind, Storage
from app.modules.academic_years.models import AcademicYear
from app.modules.academic_years.schemas import AcademicYearBrief
from app.modules.files import service as file_service
from app.modules.files.models import StoredFile
from app.modules.settings import repository as repo
from app.modules.settings.models import SchoolSettings
from app.modules.settings.schemas import (
    ModuleSettingsRead,
    ModuleSettingsUpdate,
    PublicSettingsRead,
    SchoolSettingsRead,
    SchoolSettingsUpdate,
)

PROFILE_FIELDS = (
    "name", "code", "address", "phone", "email", "website", "logo_file_id", "currency_code",
    "currency_symbol", "currency_position", "timezone", "date_format", "locale", "is_rtl",
    "start_month", "week_start_day", "current_academic_year_id", "attendance_mode",
    "student_panel_login", "parent_panel_login", "maintenance_mode",
)  # fmt: skip


def effective_modules(row: SchoolSettings) -> dict[str, bool]:
    merged = {**repo.default_modules(), **(row.modules or {})}
    merged.update(dict.fromkeys(core_module_keys(), True))
    return {k: merged[k] for k in module_keys()}


def effective_portal(row: SchoolSettings, panel: str) -> dict[str, bool]:
    stored: dict[str, bool] = getattr(row, f"{panel}_portal") or {}
    merged = {**repo.default_portal(panel), **stored}
    return {k: merged[k] for k in portal_feature_keys()}


async def is_module_enabled(db: AsyncSession, module_key: str) -> bool:
    """For module agents: ``if not await is_module_enabled(db, "library"): raise ...``."""
    row = await repo.get(db)
    return True if row is None else effective_modules(row).get(module_key, False)


async def to_read(db: AsyncSession, row: SchoolSettings) -> SchoolSettingsRead:
    year = (
        await db.get(AcademicYear, row.current_academic_year_id)
        if row.current_academic_year_id
        else None
    )
    return SchoolSettingsRead(
        **{f: getattr(row, f) for f in PROFILE_FIELDS if f != "current_academic_year_id"},
        logo_url=file_service.public_url(row.logo_file_id) if row.logo_file_id else None,
        current_academic_year=AcademicYearBrief.model_validate(year) if year else None,
        modules=effective_modules(row),
        student_portal=effective_portal(row, "student"),
        parent_portal=effective_portal(row, "parent"),
        extra=row.extra or {},
        updated_at=row.updated_at,
    )


async def read_settings(db: AsyncSession) -> SchoolSettingsRead:
    row = await repo.get_or_create(db)
    await db.commit()
    return await to_read(db, row)


async def read_public(db: AsyncSession) -> PublicSettingsRead:
    full = await read_settings(db)
    return PublicSettingsRead.model_validate(full.model_dump())


async def read_modules(db: AsyncSession) -> ModuleSettingsRead:
    row = await repo.get_or_create(db)
    await db.commit()
    return ModuleSettingsRead(
        modules=effective_modules(row),
        student_portal=effective_portal(row, "student"),
        parent_portal=effective_portal(row, "parent"),
        updated_at=row.updated_at,
    )


async def _validate_references(db: AsyncSession, changes: dict[str, Any]) -> None:
    year_id = changes.get("current_academic_year_id")
    if year_id is not None:
        year = await db.get(AcademicYear, year_id)
        if year is None or not year.is_active:
            raise ValidationFailed(
                "Academic year not found or inactive",
                details={"field": "current_academic_year_id"},
            )
    file_id = changes.get("logo_file_id")
    if file_id is not None:
        file = await db.get(StoredFile, file_id)
        if (
            file is None
            or file.deleted_at is not None
            or not file.content_type.startswith("image/")
        ):
            raise ValidationFailed(
                "Logo must be an uploaded image", details={"field": "logo_file_id"}
            )
        file.is_public = True


async def update_settings(
    db: AsyncSession, actor: CurrentUser, data: SchoolSettingsUpdate
) -> SchoolSettingsRead:
    row = await repo.get_or_create(db)
    changes = data.model_dump(exclude_unset=True)
    extra = changes.pop("extra", None)
    for required in (
        "name",
        "currency_code",
        "currency_symbol",
        "timezone",
        "date_format",
        "locale",
    ):
        if required in changes and changes[required] is None:
            raise ValidationFailed(f"{required} cannot be empty", details={"field": required})
    if changes.get("email") is not None:
        changes["email"] = str(changes["email"])
    await _validate_references(db, changes)
    before = audit.snapshot(row, [*changes, "extra"])
    for field, value in changes.items():
        setattr(row, field, value)
    if extra:
        row.extra = {**(row.extra or {}), **extra}
    await audit.record(
        db,
        actor,
        "update",
        "school_settings",
        row.id,
        audit.diff(before, audit.snapshot(row, before)),
    )
    await db.commit()
    return await to_read(db, row)


def _validated_toggles(values: dict[str, bool], allowed: list[str], field: str) -> dict[str, bool]:
    unknown = sorted(set(values) - set(allowed))
    if unknown:
        raise ValidationFailed(
            f"Unknown keys in {field}", details={"field": field, "unknown": unknown}
        )
    return values


async def update_modules(
    db: AsyncSession, actor: CurrentUser, data: ModuleSettingsUpdate
) -> SchoolSettingsRead:
    row = await repo.get_or_create(db)
    before = {
        "modules": effective_modules(row),
        "student_portal": effective_portal(row, "student"),
        "parent_portal": effective_portal(row, "parent"),
    }
    if data.modules is not None:
        toggles = _validated_toggles(data.modules, module_keys(), "modules")
        blocked = sorted(k for k, on in toggles.items() if not on and k in core_module_keys())
        if blocked:
            raise ValidationFailed("Core modules cannot be disabled", details={"modules": blocked})
        row.modules = {**before["modules"], **toggles}
    for panel in ("student_portal", "parent_portal"):
        values = getattr(data, panel)
        if values is not None:
            toggles = _validated_toggles(values, portal_feature_keys(), panel)
            setattr(row, panel, {**before[panel], **toggles})
    after = {
        "modules": effective_modules(row),
        "student_portal": effective_portal(row, "student"),
        "parent_portal": effective_portal(row, "parent"),
    }
    changes = {
        f"{group}.{key}": {"from": before[group][key], "to": value}
        for group, values in after.items()
        for key, value in values.items()
        if before[group][key] != value
    }
    await audit.record(db, actor, "update_modules", "school_settings", row.id, changes)
    await db.commit()
    return await to_read(db, row)


async def upload_logo(
    db: AsyncSession, storage: Storage, actor: CurrentUser, upload: UploadFile
) -> SchoolSettingsRead:
    stored = await file_service.save_upload(
        db, storage, actor, upload, kind=FileKind.IMAGE, category="school_logo", is_public=True
    )
    row = await repo.get_or_create(db)
    previous = row.logo_file_id
    row.logo_file_id = stored.id
    await audit.record(
        db, actor, "update_logo", "school_settings", row.id, {"from": previous, "to": stored.id}
    )
    await db.commit()
    return await to_read(db, row)
