"""Certificate and ID card tables.

- ``certificate_templates``: rich-text header/body/footer with whitelisted ``{{ placeholders }}``
  (validated on save, rendered in a sandbox with autoescape), page setup and images.
- ``certificate_serial_counters``: one row per (template, calendar year) holding the last
  serial number; locked ``FOR UPDATE`` while issuing, so numbers are gap-free and unique.
- ``certificate_issues``: the register of issued certificates (never deleted; revoked instead),
  with a snapshot of the printed values and a random verification code.
- ``id_card_templates``: student and staff ID card layouts (fields, colours, images).

Every FK is ``ON DELETE RESTRICT``; templates are soft deleted and refused while referenced.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, SoftDeleteMixin, TimestampMixin, str_enum


class CertificatePageSize(StrEnum):
    A4 = "a4"
    A5 = "a5"
    LETTER = "letter"


class CertificateOrientation(StrEnum):
    PORTRAIT = "portrait"
    LANDSCAPE = "landscape"


class CertificateIssueStatus(StrEnum):
    ISSUED = "issued"
    REVOKED = "revoked"


class IdCardKind(StrEnum):
    STUDENT = "student"
    STAFF = "staff"


class IdCardLayout(StrEnum):
    HORIZONTAL = "horizontal"
    VERTICAL = "vertical"


def _file_fk() -> Mapped[int | None]:
    return mapped_column(BigInteger, ForeignKey("files.id", ondelete="RESTRICT"))


class CertificateTemplate(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "certificate_templates"
    __table_args__ = (
        Index(
            "uq_certificate_templates_name_lower",
            func.lower(text("name")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        # Prefixes are unique across *all* templates (deleted ones included) and frozen once
        # a certificate was issued, so a serial number always identifies one template.
        Index(
            "uq_certificate_templates_serial_prefix_lower",
            func.lower(text("serial_prefix")),
            unique=True,
        ),
    )

    name: Mapped[str] = mapped_column(String(150))
    page_size: Mapped[CertificatePageSize] = mapped_column(
        str_enum(CertificatePageSize, "certificate_page_size"), default=CertificatePageSize.A4
    )
    orientation: Mapped[CertificateOrientation] = mapped_column(
        str_enum(CertificateOrientation, "certificate_orientation"),
        default=CertificateOrientation.LANDSCAPE,
    )
    header_html: Mapped[str] = mapped_column(Text, default="", server_default=text("''"))
    body_html: Mapped[str] = mapped_column(Text)
    footer_html: Mapped[str] = mapped_column(Text, default="", server_default=text("''"))
    serial_prefix: Mapped[str] = mapped_column(String(20))
    show_photo: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    show_logo: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    signature_label: Mapped[str | None] = mapped_column(String(100))
    background_file_id: Mapped[int | None] = _file_fk()
    signature_file_id: Mapped[int | None] = _file_fk()
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class CertificateSerialCounter(IdMixin, TimestampMixin, Base):
    __tablename__ = "certificate_serial_counters"
    __table_args__ = (
        UniqueConstraint("template_id", "year"),
        CheckConstraint("last_number >= 0", name="last_number_non_negative"),
    )

    template_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("certificate_templates.id", ondelete="RESTRICT"), index=True
    )
    year: Mapped[int] = mapped_column(Integer)
    last_number: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))


class CertificateIssue(IdMixin, TimestampMixin, Base):
    __tablename__ = "certificate_issues"
    __table_args__ = (
        UniqueConstraint("template_id", "serial_year", "serial_number"),
        CheckConstraint("serial_number > 0", name="serial_number_positive"),
    )

    template_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("certificate_templates.id", ondelete="RESTRICT"), index=True
    )
    student_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("students.id", ondelete="RESTRICT"), index=True
    )
    academic_year_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("academic_years.id", ondelete="RESTRICT")
    )
    serial_year: Mapped[int] = mapped_column(Integer)
    serial_number: Mapped[int] = mapped_column(Integer)
    serial_no: Mapped[str] = mapped_column(String(50), unique=True)
    verification_code: Mapped[str] = mapped_column(String(16))
    issued_on: Mapped[date] = mapped_column(Date)
    issued_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    status: Mapped[CertificateIssueStatus] = mapped_column(
        str_enum(CertificateIssueStatus, "certificate_issue_status"),
        default=CertificateIssueStatus.ISSUED,
        index=True,
    )
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    revoke_reason: Mapped[str | None] = mapped_column(Text)
    # The whitelisted placeholder values printed on the certificate (re-prints use them).
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)


class IdCardTemplate(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "id_card_templates"
    __table_args__ = (
        Index(
            "uq_id_card_templates_kind_name_lower",
            "kind",
            func.lower(text("name")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    kind: Mapped[IdCardKind] = mapped_column(str_enum(IdCardKind, "id_card_kind"), index=True)
    name: Mapped[str] = mapped_column(String(150))
    title: Mapped[str] = mapped_column(String(100))
    layout: Mapped[IdCardLayout] = mapped_column(
        str_enum(IdCardLayout, "id_card_layout"), default=IdCardLayout.HORIZONTAL
    )
    school_name: Mapped[str | None] = mapped_column(String(200))
    school_address: Mapped[str | None] = mapped_column(Text)
    header_color: Mapped[str] = mapped_column(String(7))
    text_color: Mapped[str] = mapped_column(String(7))
    background_color: Mapped[str] = mapped_column(String(7))
    # Ordered list of field keys (see certificates.id_cards.STUDENT_FIELDS / STAFF_FIELDS).
    fields: Mapped[list[str]] = mapped_column(JSONB, default=list)
    show_photo: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    show_logo: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    show_barcode: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    valid_until: Mapped[date | None] = mapped_column(Date)
    signature_label: Mapped[str | None] = mapped_column(String(100))
    logo_file_id: Mapped[int | None] = _file_fk()
    signature_file_id: Mapped[int | None] = _file_fk()
    background_file_id: Mapped[int | None] = _file_fk()
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
