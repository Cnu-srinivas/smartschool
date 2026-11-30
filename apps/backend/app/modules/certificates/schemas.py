"""Request/response models for certificates and ID cards."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated

from pydantic import BaseModel, Field, field_validator

from app.core.schemas import InputModel, ORMModel
from app.modules.certificates.models import (
    CertificateIssueStatus,
    CertificateOrientation,
    CertificatePageSize,
    IdCardKind,
    IdCardLayout,
)
from app.modules.core_students.models import EnrollmentStatus

HexColor = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]
SerialPrefix = Annotated[str, Field(min_length=1, max_length=20, pattern=r"^[A-Za-z0-9]+$")]
Name = Annotated[str, Field(min_length=1, max_length=150)]
Html = Annotated[str, Field(max_length=50_000)]
Ids = Annotated[list[Annotated[int, Field(ge=1)]], Field(min_length=1, max_length=200)]


class CertificatePlaceholderRead(BaseModel):
    key: str
    label: str
    sample: str


# --- Pickers ---------------------------------------------------------------------------------


class CertificateStudentOption(BaseModel):
    id: int
    admission_no: str
    full_name: str
    roll_no: str | None
    class_section_id: int
    class_section_label: str
    enrollment_status: EnrollmentStatus
    is_active: bool


class IdCardStaffOption(BaseModel):
    id: int
    employee_id: str
    full_name: str
    department: str | None
    designation: str | None
    is_active: bool


# --- Certificate templates -------------------------------------------------------------------


class CertificateTemplateCreate(InputModel):
    name: Name
    page_size: CertificatePageSize = CertificatePageSize.A4
    orientation: CertificateOrientation = CertificateOrientation.LANDSCAPE
    header_html: Html = ""
    body_html: Annotated[str, Field(min_length=1, max_length=50_000)]
    footer_html: Html = ""
    serial_prefix: SerialPrefix
    show_photo: bool = False
    show_logo: bool = True
    signature_label: Annotated[str | None, Field(max_length=100)] = None
    is_active: bool = True

    @field_validator("serial_prefix")
    @classmethod
    def _upper(cls, value: str) -> str:
        return value.upper()


class CertificateTemplateUpdate(InputModel):
    name: Name | None = None
    page_size: CertificatePageSize | None = None
    orientation: CertificateOrientation | None = None
    header_html: Html | None = None
    body_html: Annotated[str | None, Field(min_length=1, max_length=50_000)] = None
    footer_html: Html | None = None
    serial_prefix: SerialPrefix | None = None
    show_photo: bool | None = None
    show_logo: bool | None = None
    signature_label: Annotated[str | None, Field(max_length=100)] = None
    is_active: bool | None = None

    @field_validator("serial_prefix")
    @classmethod
    def _upper(cls, value: str | None) -> str | None:
        return value.upper() if value else value


class CertificateTemplateRead(ORMModel):
    id: int
    name: str
    page_size: CertificatePageSize
    orientation: CertificateOrientation
    header_html: str
    body_html: str
    footer_html: str
    serial_prefix: str
    show_photo: bool
    show_logo: bool
    signature_label: str | None
    background_file_id: int | None
    signature_file_id: int | None
    background_url: str | None = None
    signature_url: str | None = None
    is_active: bool
    issued_count: int = 0
    created_at: datetime
    updated_at: datetime


class CertificateTemplateListParams(BaseModel):
    is_active: bool | None = None


class CertificatePreviewRequest(InputModel):
    """Live preview of unsaved template text with sample data (nothing is stored)."""

    template_id: Annotated[int | None, Field(ge=1)] = None
    page_size: CertificatePageSize = CertificatePageSize.A4
    orientation: CertificateOrientation = CertificateOrientation.LANDSCAPE
    header_html: Html = ""
    body_html: Html = ""
    footer_html: Html = ""
    show_photo: bool = False
    show_logo: bool = True
    signature_label: Annotated[str | None, Field(max_length=100)] = None


class CertificatePreviewRead(BaseModel):
    header_html: str
    body_html: str
    footer_html: str
    document: str


# --- Issued certificates ---------------------------------------------------------------------


class CertificateGenerate(InputModel):
    template_id: Annotated[int, Field(ge=1)]
    student_ids: Ids
    issued_on: date | None = None


class CertificateIssueRead(BaseModel):
    id: int
    template_id: int
    template_name: str
    student_id: int
    student_name: str
    admission_no: str
    class_section: str | None
    academic_year_id: int | None
    serial_no: str
    verification_code: str
    issued_on: date
    issued_by_id: int | None
    issued_by_name: str | None
    status: CertificateIssueStatus
    revoked_at: datetime | None
    revoke_reason: str | None
    created_at: datetime


class CertificateRevoke(InputModel):
    reason: Annotated[str, Field(min_length=1, max_length=500)]


class CertificatePublicVerifyRequest(InputModel):
    serial_no: Annotated[str, Field(min_length=1, max_length=50)]
    code: Annotated[str, Field(min_length=4, max_length=16)]


class CertificatePublicVerifyRead(BaseModel):
    """Minimal data for anonymous verification (no ids, no contact details)."""

    serial_no: str
    status: CertificateIssueStatus
    certificate_name: str
    student_name: str
    issued_on: date
    revoked_on: date | None
    school_name: str


# --- ID cards --------------------------------------------------------------------------------


class IdCardFieldRead(BaseModel):
    key: str
    label: str
    sample: str


class IdCardFieldsRead(BaseModel):
    student: list[IdCardFieldRead]
    staff: list[IdCardFieldRead]


class IdCardTemplateCreate(InputModel):
    name: Name
    title: Annotated[str, Field(min_length=1, max_length=100)]
    layout: IdCardLayout = IdCardLayout.HORIZONTAL
    school_name: Annotated[str | None, Field(max_length=200)] = None
    school_address: Annotated[str | None, Field(max_length=500)] = None
    header_color: HexColor = "#1E3A8A"
    text_color: HexColor = "#111827"
    background_color: HexColor = "#FFFFFF"
    fields: Annotated[list[str], Field(max_length=20)] = []
    show_photo: bool = True
    show_logo: bool = True
    show_barcode: bool = False
    valid_until: date | None = None
    signature_label: Annotated[str | None, Field(max_length=100)] = None
    is_active: bool = True


class IdCardTemplateUpdate(InputModel):
    name: Name | None = None
    title: Annotated[str | None, Field(min_length=1, max_length=100)] = None
    layout: IdCardLayout | None = None
    school_name: Annotated[str | None, Field(max_length=200)] = None
    school_address: Annotated[str | None, Field(max_length=500)] = None
    header_color: HexColor | None = None
    text_color: HexColor | None = None
    background_color: HexColor | None = None
    fields: Annotated[list[str] | None, Field(max_length=20)] = None
    show_photo: bool | None = None
    show_logo: bool | None = None
    show_barcode: bool | None = None
    valid_until: date | None = None
    signature_label: Annotated[str | None, Field(max_length=100)] = None
    is_active: bool | None = None


class IdCardTemplateRead(ORMModel):
    id: int
    kind: IdCardKind
    name: str
    title: str
    layout: IdCardLayout
    school_name: str | None
    school_address: str | None
    header_color: str
    text_color: str
    background_color: str
    fields: list[str]
    show_photo: bool
    show_logo: bool
    show_barcode: bool
    valid_until: date | None
    signature_label: str | None
    logo_file_id: int | None
    signature_file_id: int | None
    background_file_id: int | None
    logo_url: str | None = None
    signature_url: str | None = None
    background_url: str | None = None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class IdCardGenerateStudents(InputModel):
    template_id: Annotated[int, Field(ge=1)]
    student_ids: Ids


class IdCardGenerateStaff(InputModel):
    template_id: Annotated[int, Field(ge=1)]
    staff_ids: Ids
