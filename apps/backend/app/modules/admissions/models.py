"""Online admission (public application form; no payment in this phase).

Legacy ``online_admissions`` was a staging copy of ``students`` with ``form_status`` and
``paid_status`` integers. Here an application is ``submitted`` → ``approved`` (converted
to a student + enrollment + logins in one transaction) or ``rejected`` (with a reason).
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
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, SoftDeleteMixin, TimestampMixin, str_enum
from app.modules.core_staff.models import Gender
from app.modules.core_students.models import BloodGroup, GuardianRelation


class AdmissionStatus(StrEnum):
    SUBMITTED = "submitted"
    APPROVED = "approved"
    REJECTED = "rejected"


class OnlineAdmission(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "online_admissions"

    reference_no: Mapped[str] = mapped_column(String(20), unique=True)
    status: Mapped[AdmissionStatus] = mapped_column(
        str_enum(AdmissionStatus, "online_admission_status"),
        default=AdmissionStatus.SUBMITTED,
        index=True,
    )
    academic_year_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("academic_years.id", ondelete="RESTRICT"), index=True
    )
    class_section_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("class_sections.id", ondelete="RESTRICT"), index=True
    )

    first_name: Mapped[str] = mapped_column(String(100))
    middle_name: Mapped[str | None] = mapped_column(String(100))
    last_name: Mapped[str | None] = mapped_column(String(100))
    gender: Mapped[Gender] = mapped_column(str_enum(Gender, "online_admission_gender"))
    date_of_birth: Mapped[date] = mapped_column(Date)
    blood_group: Mapped[BloodGroup | None] = mapped_column(
        str_enum(BloodGroup, "online_admission_blood_group")
    )
    religion: Mapped[str | None] = mapped_column(String(50))
    caste: Mapped[str | None] = mapped_column(String(50))
    category_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("student_categories.id", ondelete="RESTRICT")
    )
    mobile_no: Mapped[str | None] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(String(255))
    current_address: Mapped[str | None] = mapped_column(Text)
    permanent_address: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(String(100))
    state: Mapped[str | None] = mapped_column(String(100))
    postal_code: Mapped[str | None] = mapped_column(String(20))
    national_id_no: Mapped[str | None] = mapped_column(String(50))
    previous_school: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)

    father_name: Mapped[str | None] = mapped_column(String(150))
    father_phone: Mapped[str | None] = mapped_column(String(30))
    father_occupation: Mapped[str | None] = mapped_column(String(150))
    mother_name: Mapped[str | None] = mapped_column(String(150))
    mother_phone: Mapped[str | None] = mapped_column(String(30))
    mother_occupation: Mapped[str | None] = mapped_column(String(150))
    guardian_is: Mapped[GuardianRelation] = mapped_column(
        str_enum(GuardianRelation, "online_admission_guardian_is"),
        default=GuardianRelation.FATHER,
    )
    guardian_name: Mapped[str | None] = mapped_column(String(150))
    guardian_relation: Mapped[str | None] = mapped_column(String(50))
    guardian_phone: Mapped[str | None] = mapped_column(String(30))
    guardian_email: Mapped[str | None] = mapped_column(String(255))
    guardian_occupation: Mapped[str | None] = mapped_column(String(150))
    guardian_address: Mapped[str | None] = mapped_column(Text)

    photo_file_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("files.id", ondelete="RESTRICT")
    )
    custom_fields: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    submitted_ip: Mapped[str | None] = mapped_column(String(64))
    reviewed_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rejection_reason: Mapped[str | None] = mapped_column(Text)
    student_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("students.id", ondelete="RESTRICT"), unique=True
    )

    @property
    def full_name(self) -> str:
        return " ".join(p for p in (self.first_name, self.middle_name, self.last_name) if p)


class OnlineAdmissionDocument(IdMixin, TimestampMixin, Base):
    __tablename__ = "online_admission_documents"

    admission_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("online_admissions.id", ondelete="RESTRICT"), index=True
    )
    title: Mapped[str] = mapped_column(String(200))
    file_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("files.id", ondelete="RESTRICT"))


class OnlineAdmissionSettings(IdMixin, TimestampMixin, Base):
    """Single row: public form configuration (legacy ``sch_settings.online_admission*`` and
    ``online_admission_fields``)."""

    __tablename__ = "online_admission_settings"
    __table_args__ = (
        CheckConstraint("singleton", name="singleton_true"),
        CheckConstraint("max_documents BETWEEN 0 AND 10", name="max_documents_range"),
    )

    singleton: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true"), unique=True
    )
    is_open: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    academic_year_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("academic_years.id", ondelete="RESTRICT")
    )
    instructions: Mapped[str | None] = mapped_column(Text)
    terms: Mapped[str | None] = mapped_column(Text)
    # {field_key: "hidden" | "optional" | "required"}
    fields: Mapped[dict[str, str]] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    # [] = every active class-section
    class_section_ids: Mapped[list[int]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    max_documents: Mapped[int] = mapped_column(Integer, default=3, server_default=text("3"))
