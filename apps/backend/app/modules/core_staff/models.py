"""Shared staff master data: staff, departments, designations.

Owned by the foundation; CRUD lives in the ``hr`` module.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, IdMixin, SoftDeleteMixin, TimestampMixin, str_enum


class Gender(StrEnum):
    MALE = "male"
    FEMALE = "female"
    OTHER = "other"


class MaritalStatus(StrEnum):
    SINGLE = "single"
    MARRIED = "married"
    WIDOWED = "widowed"
    SEPARATED = "separated"
    NOT_SPECIFIED = "not_specified"


class ContractType(StrEnum):
    PERMANENT = "permanent"
    PROBATION = "probation"
    CONTRACT = "contract"
    TEMPORARY = "temporary"
    OTHER = "other"


class Department(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "departments"
    __table_args__ = (
        Index(
            "uq_departments_name_lower",
            func.lower(text("name")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    name: Mapped[str] = mapped_column(String(100))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class Designation(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "designations"
    __table_args__ = (
        Index(
            "uq_designations_name_lower",
            func.lower(text("name")),
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    name: Mapped[str] = mapped_column(String(100))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class Staff(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "staff"
    __table_args__ = (
        Index(
            "uq_staff_email_lower",
            func.lower(text("email")),
            unique=True,
            postgresql_where=text("email IS NOT NULL AND deleted_at IS NULL"),
        ),
    )

    employee_id: Mapped[str] = mapped_column(String(50), unique=True)
    first_name: Mapped[str] = mapped_column(String(100))
    last_name: Mapped[str | None] = mapped_column(String(100))
    father_name: Mapped[str | None] = mapped_column(String(150))
    mother_name: Mapped[str | None] = mapped_column(String(150))
    gender: Mapped[Gender | None] = mapped_column(str_enum(Gender, "staff_gender"))
    date_of_birth: Mapped[date | None] = mapped_column(Date)
    marital_status: Mapped[MaritalStatus | None] = mapped_column(
        str_enum(MaritalStatus, "staff_marital_status")
    )
    email: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(30))
    emergency_phone: Mapped[str | None] = mapped_column(String(30))
    current_address: Mapped[str | None] = mapped_column(Text)
    permanent_address: Mapped[str | None] = mapped_column(Text)
    photo_file_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("files.id", ondelete="RESTRICT")
    )

    department_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("departments.id", ondelete="RESTRICT"), index=True
    )
    designation_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("designations.id", ondelete="RESTRICT"), index=True
    )
    qualification: Mapped[str | None] = mapped_column(Text)
    work_experience: Mapped[str | None] = mapped_column(Text)
    date_of_joining: Mapped[date | None] = mapped_column(Date)
    date_of_leaving: Mapped[date | None] = mapped_column(Date)
    contract_type: Mapped[ContractType | None] = mapped_column(
        str_enum(ContractType, "staff_contract_type")
    )
    work_shift: Mapped[str | None] = mapped_column(String(50))
    work_location: Mapped[str | None] = mapped_column(String(100))
    basic_salary: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), default=Decimal("0.00"), server_default=text("0")
    )
    epf_no: Mapped[str | None] = mapped_column(String(50))

    bank_account_name: Mapped[str | None] = mapped_column(String(150))
    bank_account_no: Mapped[str | None] = mapped_column(String(50))
    bank_name: Mapped[str | None] = mapped_column(String(150))
    bank_branch: Mapped[str | None] = mapped_column(String(150))
    bank_ifsc: Mapped[str | None] = mapped_column(String(20))

    # {"facebook": "...", "linkedin": "...", ...}
    social_links: Mapped[dict[str, str]] = mapped_column(JSONB, default=dict)
    note: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    custom_fields: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    department: Mapped[Department | None] = relationship(lazy="selectin")
    designation: Mapped[Designation | None] = relationship(lazy="selectin")

    @property
    def full_name(self) -> str:
        return " ".join(p for p in (self.first_name, self.last_name) if p)
