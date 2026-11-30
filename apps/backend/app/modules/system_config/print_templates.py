"""Print header/footer per document kind (legacy ``print_headerfooter``).

Each kind (fee receipt, payslip, marksheet, admit card, certificate, general) has an optional
header image and sanitised header/footer HTML. Other modules' PDF templates use them through
:func:`get_print_template`; a kind with nothing configured falls back to the ``general`` one.

HTML is cleaned with the allowlist sanitiser and every ``<img>`` is removed: WeasyPrint would
otherwise fetch remote URLs while rendering (SSRF). The header image is a separate upload,
inlined as a ``data:`` URI.

Usage in another module (see docs/rewrite/modules/system-settings.md)::

    from app.modules.system_config.print_templates import get_print_template
    context["print_template"] = await get_print_template(db, "fee_receipt", storage)

    {# in the Jinja PDF template #}
    {% include "system_config/print_header.html" %}
    ...
    {% include "system_config/print_footer.html" %}
"""

from __future__ import annotations

import base64
import re
from dataclasses import dataclass

import structlog
from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.config import get_settings
from app.core.deps import CurrentUser
from app.core.errors import NotFound, ValidationFailed
from app.core.storage import FileKind, Storage, create_storage
from app.modules.communications.sanitizer import sanitize_html
from app.modules.files import repository as files_repo
from app.modules.files import service as file_service
from app.modules.system_config import repository as repo
from app.modules.system_config.models import PrintKind, SystemConfigPrintTemplate
from app.modules.system_config.schemas import PrintHeaderFooterRead, PrintHeaderFooterUpdate

logger = structlog.get_logger(__name__)

_IMG_RE = re.compile(r"<img\b[^>]*>", re.IGNORECASE)


def clean_print_html(value: str) -> str:
    """Allowlist-sanitised HTML without images (safe to render with WeasyPrint)."""
    return _IMG_RE.sub("", sanitize_html(value or "")).strip()


def parse_kind(kind: str | PrintKind) -> PrintKind:
    try:
        return PrintKind(kind)
    except ValueError as exc:
        raise NotFound("Unknown print template kind") from exc


def _is_configured(row: SystemConfigPrintTemplate | None) -> bool:
    return row is not None and bool(row.header_html or row.footer_html or row.header_image_file_id)


def _read(kind: PrintKind, row: SystemConfigPrintTemplate | None) -> PrintHeaderFooterRead:
    file_id = row.header_image_file_id if row else None
    return PrintHeaderFooterRead(
        kind=kind,
        header_html=row.header_html if row else "",
        footer_html=row.footer_html if row else "",
        header_image_file_id=file_id,
        header_image_url=file_service.signed_url(file_id)[0] if file_id else None,
        is_configured=_is_configured(row),
        updated_at=row.updated_at if row else None,
    )


async def list_templates(db: AsyncSession) -> list[PrintHeaderFooterRead]:
    rows = {row.kind: row for row in await repo.list_print_templates(db)}
    return [_read(kind, rows.get(kind)) for kind in PrintKind]


async def read_template(db: AsyncSession, kind: str) -> PrintHeaderFooterRead:
    parsed = parse_kind(kind)
    return _read(parsed, await repo.get_print_template(db, parsed))


async def _row(db: AsyncSession, kind: PrintKind) -> SystemConfigPrintTemplate:
    row = await repo.get_print_template(db, kind)
    if row is None:
        row = SystemConfigPrintTemplate(kind=kind, header_html="", footer_html="")
        db.add(row)
        await db.flush()
    return row


async def _check_image(db: AsyncSession, actor: CurrentUser, file_id: int) -> None:
    try:
        file = await file_service.get_accessible(db, actor, file_id)
    except NotFound as exc:
        raise ValidationFailed(
            "Header image not found", details={"field": "header_image_file_id"}
        ) from exc
    if file.deleted_at is not None or not file.content_type.startswith("image/"):
        raise ValidationFailed(
            "The header image must be an uploaded image",
            details={"field": "header_image_file_id"},
        )


async def update_template(
    db: AsyncSession, actor: CurrentUser, kind: str, data: PrintHeaderFooterUpdate
) -> PrintHeaderFooterRead:
    parsed = parse_kind(kind)
    if data.header_image_file_id is not None:
        await _check_image(db, actor, data.header_image_file_id)
    row = await _row(db, parsed)
    fields = ("header_html", "footer_html", "header_image_file_id")
    before = audit.snapshot(row, fields)
    row.header_html = clean_print_html(data.header_html)
    row.footer_html = clean_print_html(data.footer_html)
    row.header_image_file_id = data.header_image_file_id
    row.updated_by_id = actor.id
    await audit.record(
        db,
        actor,
        "update",
        "print_template",
        row.id,
        {"kind": parsed.value, **audit.diff(before, audit.snapshot(row, fields))},
    )
    await db.commit()
    return _read(parsed, row)


async def upload_header_image(
    db: AsyncSession, storage: Storage, actor: CurrentUser, kind: str, upload: UploadFile
) -> PrintHeaderFooterRead:
    parsed = parse_kind(kind)
    stored = await file_service.save_upload(
        db, storage, actor, upload, kind=FileKind.IMAGE, category="print_header"
    )
    row = await _row(db, parsed)
    previous = row.header_image_file_id
    row.header_image_file_id = stored.id
    row.updated_by_id = actor.id
    await audit.record(
        db,
        actor,
        "update",
        "print_template",
        row.id,
        {"kind": parsed.value, "header_image_file_id": {"from": previous, "to": stored.id}},
    )
    await db.commit()
    return _read(parsed, row)


# --- Public API for other modules' PDFs ---------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PrintTemplateContext:
    """What a PDF template needs. ``header_html``/``footer_html`` are already sanitised
    (render with ``|safe``); ``header_image`` is a ``data:`` URI or ``None``."""

    kind: PrintKind
    header_html: str
    footer_html: str
    header_image: str | None

    @property
    def has_header(self) -> bool:
        return bool(self.header_html or self.header_image)

    @property
    def has_footer(self) -> bool:
        return bool(self.footer_html)


async def _image_data_uri(db: AsyncSession, storage: Storage, file_id: int) -> str | None:
    file = await files_repo.get(db, file_id)
    if file is None or file.deleted_at is not None or not file.content_type.startswith("image/"):
        return None
    try:
        data = await storage.read(file.storage_key)
    except (FileNotFoundError, OSError) as exc:
        logger.warning("print_header_image_missing", file_id=file_id, error=str(exc)[:200])
        return None
    return f"data:{file.content_type};base64,{base64.b64encode(data).decode('ascii')}"


async def get_print_template(
    db: AsyncSession, kind: str | PrintKind, storage: Storage | None = None
) -> PrintTemplateContext:
    """The header/footer for ``kind`` (falling back to ``general``). Never raises for missing
    configuration: an empty context renders nothing."""
    parsed = parse_kind(kind)
    row = await repo.get_print_template(db, parsed)
    if not _is_configured(row) and parsed is not PrintKind.GENERAL:
        row = await repo.get_print_template(db, PrintKind.GENERAL)
    if row is None or not _is_configured(row):
        return PrintTemplateContext(kind=parsed, header_html="", footer_html="", header_image=None)
    image = None
    if row.header_image_file_id:
        image = await _image_data_uri(
            db, storage or create_storage(get_settings()), row.header_image_file_id
        )
    return PrintTemplateContext(
        kind=parsed,
        header_html=clean_print_html(row.header_html),
        footer_html=clean_print_html(row.footer_html),
        header_image=image,
    )
