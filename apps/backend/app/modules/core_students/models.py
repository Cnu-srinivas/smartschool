"""Shared student data: students, guardians, student_guardians and enrollments.

Owned by the foundation; CRUD lives in the ``students`` module.

Design notes (vs legacy ``students`` / ``student_session``):
- ``students`` is the session-independent profile; per-year placement is ``enrollments``
  (one per student per academic year, with the class-section and roll number).
- Parent/guardian details moved out of ``students`` into ``guardians`` (a family record
  holding father, mother and guardian details). ``student_guardians`` links siblings to the
  same family record, and a parent login (``users.guardian_id``) sees all linked children.
- ``category_id``, ``house_id`` and ``disable_reason_id`` reference lookup tables owned by the
  students module (``ON DELETE RESTRICT``).
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, IdMixin, SoftDeleteMixin, TimestampMixin, str_enum
from app.modules.core_academics.models import ClassSection
from app.modules.core_staff.models import Gender


class BloodGroup(StrEnum):
    A_POS = "A+"
    A_NEG = "A-"
    B_POS = "B+"
    B_NEG = "B-"
    AB_POS = "AB+"
    AB_NEG = "AB-"
    O_POS = "O+"
    O_NEG = "O-"


class GuardianRelation(StrEnum):
    FATHER = "father"
    MOTHER = "mother"
    OTHER = "other"


class EnrollmentStatus(StrEnum):
    ACTIVE = "active"
    PROMOTED = "promoted"
    LEFT = "left"
    ALUMNI = "alumni"


class Student(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "students"

    admission_no: Mapped[str] = mapped_column(String(50), unique=True)
    admission_date: Mapped[date | None] = mapped_column(Date)
    first_name: Mapped[str] = mapped_column(String(100))
    middle_name: Mapped[str | None] = mapped_column(String(100))
    last_name: Mapped[str | None] = mapped_column(String(100))
    gender: Mapped[Gender | None] = mapped_column(str_enum(Gender, "student_gender"))
    date_of_birth: Mapped[date | None] = mapped_column(Date)
    blood_group: Mapped[BloodGroup | None] = mapped_column(
        str_enum(BloodGroup, "student_blood_group")
    )
    religion: Mapped[str | None] = mapped_column(String(50))
    caste: Mapped[str | None] = mapped_column(String(50))
    category_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("student_categories.id", ondelete="RESTRICT"), index=True
    )
    house_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("student_houses.id", ondelete="RESTRICT"), index=True
    )

    mobile_no: Mapped[str | None] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(String(255), index=True)
    current_address: Mapped[str | None] = mapped_column(Text)
    permanent_address: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(String(100))
    state: Mapped[str | None] = mapped_column(String(100))
    postal_code: Mapped[str | None] = mapped_column(String(20))
    photo_file_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("files.id", ondelete="RESTRICT")
    )

    national_id_no: Mapped[str | None] = mapped_column(String(50))
    local_id_no: Mapped[str | None] = mapped_column(String(50))
    is_rte: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    previous_school: Mapped[str | None] = mapped_column(Text)
    height_cm: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))
    weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))
    measurement_date: Mapped[date | None] = mapped_column(Date)
    bank_account_no: Mapped[str | None] = mapped_column(String(50))
    bank_name: Mapped[str | None] = mapped_column(String(150))
    bank_ifsc: Mapped[str | None] = mapped_column(String(20))
    note: Mapped[str | None] = mapped_column(Text)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    disable_reason_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("disable_reasons.id", ondelete="RESTRICT")
    )
    disabled_reason: Mapped[str | None] = mapped_column(Text)
    custom_fields: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    @property
    def full_name(self) -> str:
        return " ".join(p for p in (self.first_name, self.middle_name, self.last_name) if p)


class Guardian(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Family / guardian record shared by siblings."""

    __tablename__ = "guardians"

    father_name: Mapped[str | None] = mapped_column(String(150))
    father_phone: Mapped[str | None] = mapped_column(String(30))
    father_occupation: Mapped[str | None] = mapped_column(String(150))
    father_photo_file_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("files.id", ondelete="RESTRICT")
    )
    mother_name: Mapped[str | None] = mapped_column(String(150))
    mother_phone: Mapped[str | None] = mapped_column(String(30))
    mother_occupation: Mapped[str | None] = mapped_column(String(150))
    mother_photo_file_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("files.id", ondelete="RESTRICT")
    )
    guardian_is: Mapped[GuardianRelation] = mapped_column(
        str_enum(GuardianRelation, "guardian_relation_kind"), default=GuardianRelation.FATHER
    )
    guardian_name: Mapped[str | None] = mapped_column(String(150))
    guardian_relation: Mapped[str | None] = mapped_column(String(50))
    guardian_phone: Mapped[str | None] = mapped_column(String(30), index=True)
    guardian_email: Mapped[str | None] = mapped_column(String(255), index=True)
    guardian_occupation: Mapped[str | None] = mapped_column(String(150))
    guardian_address: Mapped[str | None] = mapped_column(Text)
    guardian_photo_file_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("files.id", ondelete="RESTRICT")
    )

    @property
    def display_name(self) -> str:
        return self.guardian_name or self.father_name or self.mother_name or "Guardian"


class StudentGuardian(IdMixin, TimestampMixin, Base):
    __tablename__ = "student_guardians"
    __table_args__ = (
        UniqueConstraint("student_id", "guardian_id"),
        Index(
            "uq_student_guardians_primary",
            "student_id",
            unique=True,
            postgresql_where=text("is_primary"),
        ),
    )

    student_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("students.id", ondelete="RESTRICT"), index=True
    )
    guardian_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("guardians.id", ondelete="RESTRICT"), index=True
    )
    is_primary: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class Enrollment(IdMixin, TimestampMixin, Base):
    """A student's placement for one academic year (legacy ``student_session``)."""

    __tablename__ = "enrollments"
    __table_args__ = (
        UniqueConstraint("student_id", "academic_year_id"),
        Index(
            "uq_enrollments_roll_no",
            "academic_year_id",
            "class_section_id",
            "roll_no",
            unique=True,
            postgresql_where=text("roll_no IS NOT NULL"),
        ),
    )

    student_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("students.id", ondelete="RESTRICT"), index=True
    )
    academic_year_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("academic_years.id", ondelete="RESTRICT"), index=True
    )
    class_section_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("class_sections.id", ondelete="RESTRICT"), index=True
    )
    roll_no: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[EnrollmentStatus] = mapped_column(
        str_enum(EnrollmentStatus, "enrollment_status"),
        default=EnrollmentStatus.ACTIVE,
        index=True,
    )
    enrolled_on: Mapped[date | None] = mapped_column(Date)
    left_on: Mapped[date | None] = mapped_column(Date)

    class_section: Mapped[ClassSection] = relationship(lazy="selectin")
