"""Languages: offered locales, school default, per-key overrides and user preference.

Rules (vs legacy ``languages`` + ``sch_settings.languages`` / ``lang_id``):
- The bundled locales (:data:`BUILTIN`) always exist and cannot be deleted; custom
  languages start as English and are translated through overrides.
- The school default is ``school_settings.locale`` (written through the settings service);
  it must be an enabled language and cannot be disabled or deleted.
- Overrides are validated (namespace/key shape, balanced ICU braces, no parent/child key
  clashes) because a broken message would break the page rendering it.
- Every endpoint checks its permission (legacy left default/RTL/delete unprotected).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.deps import CurrentUser, get_school_settings_row
from app.core.errors import Conflict, NotFound, PermissionDenied, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.modules.languages import repository as repo
from app.modules.languages.models import LanguageLocale, LanguageOverride, LanguageUserPreference
from app.modules.languages.schemas import (
    LOCALE_RE,
    EnabledLanguage,
    EnabledLanguages,
    LanguageCreate,
    LanguageDefaultUpdate,
    LanguagePreferenceRead,
    LanguagePreferenceUpdate,
    LanguageRead,
    LanguageUpdate,
    LocaleMessages,
    TranslationOverrideRead,
    TranslationOverrideUpsert,
)
from app.modules.settings import service as settings_service
from app.modules.settings.schemas import SchoolSettingsUpdate

# Locales with a messages file in the frontend bundle: code -> (name, native name, RTL).
BUILTIN: dict[str, tuple[str, str, bool]] = {
    "en": ("English", "English", False),
    "ar": ("Arabic", "العربية", True),
}
FALLBACK_LOCALE = "en"

SORTABLE = {
    "code": LanguageLocale.code,
    "name": LanguageLocale.name,
    "is_enabled": LanguageLocale.is_enabled,
    "created_at": LanguageLocale.created_at,
}
OVERRIDE_SORTABLE = {
    "namespace": LanguageOverride.namespace,
    "key": LanguageOverride.key,
    "updated_at": LanguageOverride.updated_at,
}
LANGUAGE_FIELDS = ("name", "native_name", "is_rtl", "is_enabled")


async def default_locale(db: AsyncSession) -> str:
    row = await get_school_settings_row(db)
    return row.locale if row and row.locale else FALLBACK_LOCALE


async def ensure_seeded(db: AsyncSession) -> str:
    """Create the bundled languages and the school default if missing (idempotent, safe under
    concurrent first requests). Returns the default locale."""
    default = await default_locale(db)
    existing = {c.lower() for c in await repo.codes(db)}
    rows: list[dict[str, Any]] = [
        {"code": code, "name": name, "native_name": native, "is_rtl": rtl,
         "is_enabled": True, "is_builtin": True}
        for code, (name, native, rtl) in BUILTIN.items()
        if code not in existing
    ]  # fmt: skip
    if default.lower() not in existing and default not in BUILTIN and LOCALE_RE.match(default):
        row = await get_school_settings_row(db)
        rows.append({"code": default, "name": default, "native_name": None,
                     "is_rtl": bool(row and row.is_rtl), "is_enabled": True,
                     "is_builtin": False})  # fmt: skip
    if rows:
        await db.execute(
            insert(LanguageLocale).values(rows).on_conflict_do_nothing(index_elements=["code"])
        )
    return default


def _read(row: LanguageLocale, default: str, counts: dict[int, int]) -> LanguageRead:
    read = LanguageRead.model_validate(row)
    read.is_default = row.code.lower() == default.lower()
    read.override_count = counts.get(row.id, 0)
    return read


async def _language_or_404(db: AsyncSession, language_id: int) -> LanguageLocale:
    row = await repo.get(db, language_id)
    if row is None:
        raise NotFound("Language not found")
    return row


async def list_languages(
    db: AsyncSession, params: PageParams, *, is_enabled: bool | None
) -> Page[LanguageRead]:
    default = await ensure_seeded(db)
    await db.commit()
    stmt = apply_sort(
        repo.languages_stmt(params.search, is_enabled),
        params.sort,
        SORTABLE,
        [LanguageLocale.is_builtin.desc(), LanguageLocale.name],
    )
    rows, total = await paginate(db, stmt, params)
    counts = await repo.override_counts(db, [r.id for r in rows])
    return Page[LanguageRead](
        items=[_read(r, default, counts) for r in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def get_language(db: AsyncSession, language_id: int) -> LanguageRead:
    row = await _language_or_404(db, language_id)
    counts = await repo.override_counts(db, [row.id])
    return _read(row, await default_locale(db), counts)


async def create_language(
    db: AsyncSession, actor: CurrentUser, data: LanguageCreate
) -> LanguageRead:
    default = await ensure_seeded(db)
    if await repo.get_by_code(db, data.code) is not None:
        raise Conflict("A language with this code already exists", details={"field": "code"})
    row = LanguageLocale(**data.model_dump(), is_builtin=False)
    db.add(row)
    await db.flush()
    await audit.record(db, actor, "create", "language", row.id, data.model_dump())
    await db.commit()
    return _read(row, default, {})


async def _sync_school_rtl(db: AsyncSession, actor: CurrentUser, row: LanguageLocale) -> None:
    settings_row = await get_school_settings_row(db)
    if settings_row is not None and settings_row.is_rtl != row.is_rtl:
        await settings_service.update_settings(db, actor, SchoolSettingsUpdate(is_rtl=row.is_rtl))


async def update_language(
    db: AsyncSession, actor: CurrentUser, language_id: int, data: LanguageUpdate
) -> LanguageRead:
    default = await ensure_seeded(db)
    row = await _language_or_404(db, language_id)
    changes = data.model_dump(exclude_unset=True)
    for field in ("name", "is_rtl", "is_enabled"):
        if field in changes and changes[field] is None:
            raise ValidationFailed(f"{field} cannot be empty", details={"field": field})
    is_default = row.code.lower() == default.lower()
    if is_default and changes.get("is_enabled") is False:
        raise ValidationFailed(
            "The default language cannot be disabled; choose another default first",
            code="default_language",
            details={"field": "is_enabled"},
        )
    before = audit.snapshot(row, LANGUAGE_FIELDS)
    for field, value in changes.items():
        setattr(row, field, value)
    await audit.record(
        db,
        actor,
        "update",
        "language",
        row.id,
        audit.diff(before, audit.snapshot(row, LANGUAGE_FIELDS)),
    )
    await db.commit()
    if is_default and "is_rtl" in changes:
        await _sync_school_rtl(db, actor, row)
    counts = await repo.override_counts(db, [row.id])
    return _read(row, default, counts)


async def delete_language(db: AsyncSession, actor: CurrentUser, language_id: int) -> None:
    default = await ensure_seeded(db)
    row = await _language_or_404(db, language_id)
    if row.is_builtin:
        raise Conflict("Bundled languages cannot be deleted (disable it instead)")
    if row.code.lower() == default.lower():
        raise Conflict("The default language cannot be deleted")
    if (await repo.override_counts(db, [row.id])).get(row.id):
        raise Conflict("This language still has translations; remove them first")
    code = row.code
    await db.delete(row)
    await audit.record(db, actor, "delete", "language", language_id, {"code": code})
    await db.commit()


async def set_default(
    db: AsyncSession, actor: CurrentUser, data: LanguageDefaultUpdate
) -> LanguageRead:
    await ensure_seeded(db)
    row = await repo.get_by_code(db, data.code)
    if row is None or not row.is_enabled:
        raise ValidationFailed(
            "Choose an enabled language", code="language_not_enabled", details={"field": "code"}
        )
    await db.commit()
    await settings_service.update_settings(
        db, actor, SchoolSettingsUpdate(locale=row.code, is_rtl=row.is_rtl)
    )
    counts = await repo.override_counts(db, [row.id])
    return _read(row, row.code, counts)


# --- Public (no auth): switcher list + overrides -------------------------------------------


async def enabled_languages(db: AsyncSession) -> EnabledLanguages:
    default = await ensure_seeded(db)
    await db.commit()
    rows = await repo.enabled(db)
    return EnabledLanguages(
        default=default,
        items=[
            EnabledLanguage(
                code=r.code,
                name=r.name,
                native_name=r.native_name,
                is_rtl=r.is_rtl,
                is_default=r.code.lower() == default.lower(),
            )
            for r in rows
        ],
    )


def nest_overrides(rows: list[LanguageOverride]) -> dict[str, Any]:
    """``[(nav, items.users, "Users")]`` -> ``{"nav": {"items": {"users": "Users"}}}``."""
    messages: dict[str, Any] = {}
    for row in rows:
        node = messages.setdefault(row.namespace, {})
        *parents, leaf = row.key.split(".")
        for part in parents:
            child = node.get(part)
            if not isinstance(child, dict):
                child = {}
                node[part] = child
            node = child
        if not isinstance(node.get(leaf), dict):  # never replace a nested object by a string
            node[leaf] = row.value
    return messages


async def overrides_version(db: AsyncSession, code: str) -> tuple[LanguageLocale, str]:
    row = await repo.get_by_code(db, code)
    if row is None or not row.is_enabled:
        raise NotFound("Language not found")
    count, latest = await repo.overrides_version(db, row.id)
    stamp = int(latest.timestamp() * 1000) if latest else 0
    return row, f"{row.id}-{count}-{stamp}"


async def locale_messages(db: AsyncSession, code: str) -> LocaleMessages:
    row, version = await overrides_version(db, code)
    return LocaleMessages(
        locale=row.code,
        version=version,
        messages=nest_overrides(await repo.all_overrides(db, row.id)),
    )


# --- Overrides (admin) ----------------------------------------------------------------------


async def list_overrides(
    db: AsyncSession, language_id: int, params: PageParams, *, namespace: str | None
) -> Page[TranslationOverrideRead]:
    await _language_or_404(db, language_id)
    stmt = apply_sort(
        repo.overrides_stmt(language_id, namespace, params.search),
        params.sort,
        OVERRIDE_SORTABLE,
        [LanguageOverride.namespace, LanguageOverride.key],
    )
    rows, total = await paginate(db, stmt, params)
    return Page[TranslationOverrideRead](
        items=[TranslationOverrideRead.model_validate(r) for r in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def upsert_override(
    db: AsyncSession, actor: CurrentUser, language_id: int, data: TranslationOverrideUpsert
) -> TranslationOverrideRead:
    language = await _language_or_404(db, language_id)
    row = await repo.get_override(db, language_id, data.namespace, data.key)
    if row is None:
        clashes = await repo.colliding_keys(db, language_id, data.namespace, data.key)
        if clashes:
            raise Conflict(
                "This key clashes with an existing translation (a parent or child key)",
                details={"keys": clashes},
            )
        row = LanguageOverride(
            language_id=language_id, namespace=data.namespace, key=data.key, value=data.value
        )
        db.add(row)
        action, changes = "create", {"value": data.value}
    else:
        action, changes = "update", audit.diff({"value": row.value}, {"value": data.value})
        row.value = data.value
    row.updated_by_id = actor.id
    await db.flush()
    await audit.record(
        db,
        actor,
        action,
        "language_override",
        row.id,
        {"language": language.code, "namespace": data.namespace, "key": data.key, **changes},
    )
    await db.commit()
    await db.refresh(row)
    return TranslationOverrideRead.model_validate(row)


async def delete_override(
    db: AsyncSession, actor: CurrentUser, language_id: int, override_id: int
) -> None:
    language = await _language_or_404(db, language_id)
    row = await db.get(LanguageOverride, override_id)
    if row is None or row.language_id != language_id:
        raise NotFound("Translation not found")
    info = {"language": language.code, "namespace": row.namespace, "key": row.key}
    await db.delete(row)
    await audit.record(db, actor, "delete", "language_override", override_id, info)
    await db.commit()


async def clear_overrides(db: AsyncSession, actor: CurrentUser, language_id: int) -> int:
    language = await _language_or_404(db, language_id)
    count = await repo.delete_overrides(db, language_id)
    await audit.record(
        db, actor, "clear", "language_override", None, {"language": language.code, "count": count}
    )
    await db.commit()
    return count


# --- User preference --------------------------------------------------------------------------


def can_choose_language(actor: CurrentUser) -> bool:
    """Students/parents always; staff with ``language_switcher:view`` (legacy privilege)."""
    return actor.is_portal_user or actor.has("language_switcher", "view")


async def read_preference(db: AsyncSession, actor: CurrentUser) -> LanguagePreferenceRead:
    default = await ensure_seeded(db)
    await db.commit()
    pref = await repo.get_preference(db, actor.id)
    effective = default
    if pref is not None:
        chosen = await repo.get_by_code(db, pref.locale)
        if chosen is not None and chosen.is_enabled:
            effective = chosen.code
    return LanguagePreferenceRead(
        locale=pref.locale if pref else None,
        effective=effective,
        can_change=can_choose_language(actor),
    )


async def update_preference(
    db: AsyncSession, actor: CurrentUser, data: LanguagePreferenceUpdate
) -> LanguagePreferenceRead:
    if not can_choose_language(actor):
        raise PermissionDenied(details={"required": "language_switcher:view"})
    pref = await repo.get_preference(db, actor.id)
    before = pref.locale if pref else None
    if data.locale is None:
        if pref is not None:
            await db.delete(pref)
    else:
        language = await repo.get_by_code(db, data.locale)
        if language is None or not language.is_enabled:
            raise ValidationFailed(
                "Choose an enabled language",
                code="language_not_enabled",
                details={"field": "locale"},
            )
        if pref is None:
            pref = LanguageUserPreference(user_id=actor.id, locale=language.code)
            db.add(pref)
        else:
            pref.locale = language.code
    await db.flush()
    await audit.record(
        db,
        actor,
        "update",
        "language_preference",
        actor.id,
        {"locale": {"from": before, "to": data.locale}},
    )
    await db.commit()
    return await read_preference(db, actor)
