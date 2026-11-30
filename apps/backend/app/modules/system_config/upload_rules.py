"""File types (legacy ``filetypes``): allowed extensions and size per upload category.

Categories map to the storage kinds: ``images`` -> ``FileKind.IMAGE``, ``documents`` ->
``FileKind.DOCUMENT``, ``attachments`` -> ``FileKind.ANY`` (generic uploads). A rule can only
narrow the built-in safe whitelist and lower the size below the environment ceiling
(``UPLOAD_IMAGE_MAX_BYTES`` / ``UPLOAD_MAX_BYTES``); SVG, HTML, scripts and executables are
never accepted. MIME types are not configurable: each extension has one canonical type and
uploads are content-sniffed against it (``app.core.storage``).

:func:`upload_rule_provider` is registered with ``app.core.storage`` (see ``__init__.py``) and
is used by every upload through ``files.service.save_upload``.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.config import get_settings
from app.core.deps import CurrentUser
from app.core.errors import NotFound, ValidationFailed
from app.core.storage import (
    FORBIDDEN_EXTENSIONS,
    FileKind,
    UploadRule,
    allowed_types,
    clamp_upload_rule,
    default_max_bytes,
    safe_extensions,
)
from app.modules.system_config import repository as repo
from app.modules.system_config.models import SystemConfigUploadRule, UploadCategory
from app.modules.system_config.schemas import (
    EffectiveUploadRule,
    EffectiveUploadRules,
    UploadExtensionInfo,
    UploadRuleRead,
    UploadRuleUpdate,
)

KIND_BY_CATEGORY = {
    UploadCategory.IMAGES: FileKind.IMAGE,
    UploadCategory.DOCUMENTS: FileKind.DOCUMENT,
    UploadCategory.ATTACHMENTS: FileKind.ANY,
}
CATEGORY_BY_KIND = {kind: category for category, kind in KIND_BY_CATEGORY.items()}
TABLE = SystemConfigUploadRule.__tablename__


def parse_category(category: str) -> UploadCategory:
    try:
        return UploadCategory(category)
    except ValueError as exc:
        raise NotFound("Unknown upload category") from exc


def _to_rule(row: SystemConfigUploadRule | None) -> UploadRule | None:
    if row is None:
        return None
    return UploadRule(extensions=frozenset(str(e) for e in row.extensions), max_bytes=row.max_bytes)


async def upload_rule_provider(db: AsyncSession, kind: FileKind) -> UploadRule | None:
    """Registered with ``app.core.storage``: the saved rule for ``kind`` (no autoflush, and
    nothing at all when the table is not migrated yet)."""
    if not await repo.table_present(db, TABLE):
        return None
    with db.no_autoflush:
        row = await repo.get_upload_rule(db, CATEGORY_BY_KIND[kind])
    return _to_rule(row)


def _read(category: UploadCategory, row: SystemConfigUploadRule | None) -> UploadRuleRead:
    kind = KIND_BY_CATEGORY[category]
    settings = get_settings()
    limits = clamp_upload_rule(kind, _to_rule(row), settings)
    types = allowed_types(kind)
    available = sorted(safe_extensions(kind))
    return UploadRuleRead(
        category=category,
        extensions=sorted(limits.extensions),
        max_bytes=limits.max_bytes,
        available=[UploadExtensionInfo(extension=e, content_type=types[e][0]) for e in available],
        ceiling_bytes=default_max_bytes(kind, settings),
        forbidden_extensions=sorted(FORBIDDEN_EXTENSIONS),
        is_default=row is None,
        updated_at=row.updated_at if row else None,
    )


async def list_rules(db: AsyncSession) -> list[UploadRuleRead]:
    rows = {row.category: row for row in await repo.list_upload_rules(db)}
    return [_read(category, rows.get(category)) for category in UploadCategory]


async def effective_rules(db: AsyncSession) -> EffectiveUploadRules:
    rules = {
        r.category: EffectiveUploadRule(extensions=r.extensions, max_bytes=r.max_bytes)
        for r in await list_rules(db)
    }
    return EffectiveUploadRules(
        images=rules[UploadCategory.IMAGES],
        documents=rules[UploadCategory.DOCUMENTS],
        attachments=rules[UploadCategory.ATTACHMENTS],
    )


async def update_rule(
    db: AsyncSession, actor: CurrentUser, category: str, data: UploadRuleUpdate
) -> UploadRuleRead:
    parsed = parse_category(category)
    kind = KIND_BY_CATEGORY[parsed]
    forbidden = sorted(set(data.extensions) & FORBIDDEN_EXTENSIONS)
    if forbidden:
        raise ValidationFailed(
            "These file types are never allowed",
            code="forbidden_extension",
            details={"field": "extensions", "extensions": forbidden},
        )
    unsupported = sorted(set(data.extensions) - safe_extensions(kind))
    if unsupported:
        raise ValidationFailed(
            "These file types are not supported for this category",
            code="unsupported_extension",
            details={"field": "extensions", "extensions": unsupported},
        )
    ceiling = default_max_bytes(kind, get_settings())
    if data.max_bytes > ceiling:
        raise ValidationFailed(
            f"The maximum size cannot exceed the server limit of {ceiling // 1024} KB",
            code="max_size_too_large",
            details={"field": "max_bytes", "ceiling_bytes": ceiling},
        )
    row = await repo.get_upload_rule(db, parsed)
    before = {"extensions": sorted(row.extensions), "max_bytes": row.max_bytes} if row else {}
    if row is None:
        row = SystemConfigUploadRule(category=parsed, extensions=[], max_bytes=data.max_bytes)
        db.add(row)
    row.extensions = sorted(data.extensions)
    row.max_bytes = data.max_bytes
    row.updated_by_id = actor.id
    await db.flush()
    after = {"extensions": row.extensions, "max_bytes": row.max_bytes}
    await audit.record(
        db,
        actor,
        "update",
        "upload_rule",
        row.id,
        {"category": parsed.value, **audit.diff(before, after)},
    )
    await db.commit()
    return _read(parsed, row)


async def reset_rule(db: AsyncSession, actor: CurrentUser, category: str) -> UploadRuleRead:
    parsed = parse_category(category)
    row = await repo.get_upload_rule(db, parsed)
    if row is not None:
        rule_id = row.id
        await db.delete(row)
        await audit.record(db, actor, "reset", "upload_rule", rule_id, {"category": parsed.value})
        await db.commit()
    return _read(parsed, None)
