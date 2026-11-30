"""PDF helpers shared by certificates, ID cards, alumni and student CV.

- images are inlined as ``data:`` URIs (WeasyPrint runs with ``base_url=None`` and never
  fetches anything);
- dates use the school's date format;
- a missing WeasyPrint/Pango raises ``ServiceUnavailable`` (503, ``pdf_unavailable``).
"""

from __future__ import annotations

import base64
from datetime import date
from typing import Any

import structlog
from fastapi import UploadFile
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import pdf
from app.core.audit import AuditActor
from app.core.deps import get_school_settings_row
from app.core.errors import ServiceUnavailable
from app.core.storage import FileKind, Storage
from app.modules.files import service as files_service
from app.modules.files.models import StoredFile

logger = structlog.get_logger(__name__)

_FORMATS = {
    "YYYY-MM-DD": "%Y-%m-%d",
    "DD-MM-YYYY": "%d-%m-%Y",
    "MM-DD-YYYY": "%m-%d-%Y",
    "DD/MM/YYYY": "%d/%m/%Y",
    "MM/DD/YYYY": "%m/%d/%Y",
    "YYYY/MM/DD": "%Y/%m/%d",
    "DD.MM.YYYY": "%d.%m.%Y",
    "DD MMM YYYY": "%d %b %Y",
}


def format_date(value: date | None, fmt: str | None) -> str:
    if value is None:
        return ""
    return value.strftime(_FORMATS.get(fmt or "", "%Y-%m-%d"))


async def school_date_format(db: AsyncSession) -> str:
    row = await get_school_settings_row(db)
    return row.date_format if row else "YYYY-MM-DD"


async def image_data_uri(
    db: AsyncSession, storage: Storage | None, file_id: int | None
) -> str | None:
    """The stored image as a ``data:`` URI, or ``None`` (missing, not an image, unreadable)."""
    if file_id is None or storage is None:
        return None
    file = await db.get(StoredFile, file_id)
    if file is None or file.deleted_at is not None or not file.content_type.startswith("image/"):
        return None
    try:
        data = await storage.read(file.storage_key)
    except (OSError, KeyError, ValueError):
        logger.warning("print_image_unreadable", file_id=file_id)
        return None
    return f"data:{file.content_type};base64,{base64.b64encode(data).decode()}"


async def school_branding(db: AsyncSession, storage: Storage | None) -> dict[str, Any]:
    row = await get_school_settings_row(db)
    return {
        "name": row.name if row else "School",
        "address": row.address if row else None,
        "phone": row.phone if row else None,
        "email": row.email if row else None,
        "website": row.website if row else None,
        "logo": await image_data_uri(db, storage, row.logo_file_id if row else None),
        "logo_file_id": row.logo_file_id if row else None,
    }


async def render_pdf_or_503(template: str, context: dict[str, Any]) -> bytes:
    try:
        return await pdf.render_pdf(template, context)
    except OSError as exc:  # WeasyPrint's system libraries (Pango) are missing
        logger.error("pdf_render_failed", template=template, error=str(exc))
        raise ServiceUnavailable(
            "PDF rendering is not available on this server", code="pdf_unavailable"
        ) from exc


def render_html(template: str, context: dict[str, Any]) -> str:
    return pdf.render_html(template, context)


def pdf_response(content: bytes, filename: str) -> Response:
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def csv_response(content: str, filename: str) -> Response:
    return Response(
        content=content.encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


async def save_image(
    db: AsyncSession,
    storage: Storage,
    actor: AuditActor,
    upload: UploadFile,
    category: str,
) -> StoredFile:
    """Validated image upload (extension + sniffed type + size) through the files module."""
    return await files_service.save_upload(
        db, storage, actor, upload, kind=FileKind.IMAGE, category=category
    )


def signed_url(file_id: int | None) -> str | None:
    if file_id is None:
        return None
    url, _ = files_service.signed_url(file_id)
    return url
