"""Front office: setup lookups, admission enquiries (+ follow-ups), visitor book, phone call
log, postal dispatch/receive and complaints.

Design notes (vs legacy ``enquiry`` / ``follow_up`` / ``visitors_book`` / ``general_calls`` /
``dispatch_receive`` / ``complaint`` and the four text-only masters, docs/41):

- Lookups (visitor purpose, complaint type, source, reference) are referenced by **id**, not
  copied as text, so renaming one updates every record and deleting one that is still used is
  refused (legacy stored the name and silently truncated it).
- FKs are ``ON DELETE RESTRICT`` everywhere (legacy cascaded staff/class deletes into
  enquiries and visitor history, quirk #11).
- Postal dispatch and receive share one table, but every query filters on ``kind`` and each
  kind has its own endpoints and permission (legacy deleted by id without a type filter,
  quirk #4).
- Uploaded files (visitor ID proofs, postal scans, complaint attachments) are ``files`` rows
  served only through permission-checked endpoints (legacy download URLs had no checks and
  the student panel could download any visitor's ID proof, quirks #1/#2).
- An enquiry can be **converted** into an online admission application; the link is kept in
  ``online_admission_id`` (legacy "won" was only a status value).
"""

from __future__ import annotations

from datetime import date, datetime, time
from enum import StrEnum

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
    Time,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, SoftDeleteMixin, TimestampMixin, str_enum


class EnquiryStatus(StrEnum):
    ACTIVE = "active"
    PASSIVE = "passive"
    WON = "won"
    LOST = "lost"
    DEAD = "dead"


class MeetingWith(StrEnum):
    STAFF = "staff"
    STUDENT = "student"
    OTHER = "other"


class CallType(StrEnum):
    INCOMING = "incoming"
    OUTGOING = "outgoing"


class PostalKind(StrEnum):
    DISPATCH = "dispatch"
    RECEIVE = "receive"


class ComplaintStatus(StrEnum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    CLOSED = "closed"


# --- Setup lookups ---------------------------------------------------------------------------


def _unique_name(table: str) -> Index:
    return Index(
        f"uq_{table}_name_lower",
        func.lower(text("name")),
        unique=True,
        postgresql_where=text("deleted_at IS NULL"),
    )


class _LookupColumns:
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))


class FrontOfficeVisitorPurpose(_LookupColumns, IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "front_office_visitor_purposes"
    __table_args__ = (_unique_name("front_office_visitor_purposes"),)


class FrontOfficeComplaintType(_LookupColumns, IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "front_office_complaint_types"
    __table_args__ = (_unique_name("front_office_complaint_types"),)


class FrontOfficeSource(_LookupColumns, IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Where an enquiry or complaint came from (walk-in, website, newspaper, ...)."""

    __tablename__ = "front_office_sources"
    __table_args__ = (_unique_name("front_office_sources"),)


class FrontOfficeReference(_LookupColumns, IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    """Who referred an enquiry (staff, parent, alumni, ...)."""

    __tablename__ = "front_office_references"
    __table_args__ = (_unique_name("front_office_references"),)


# --- Admission enquiries ---------------------------------------------------------------------


class FrontOfficeEnquiry(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "front_office_enquiries"
    __table_args__ = (
        CheckConstraint("no_of_children BETWEEN 1 AND 20", name="children_range"),
        Index("ix_front_office_enquiries_phone", "phone"),
    )

    name: Mapped[str] = mapped_column(String(150))
    phone: Mapped[str] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(String(255))
    address: Mapped[str | None] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    enquiry_date: Mapped[date] = mapped_column(Date, index=True)
    next_follow_up_date: Mapped[date | None] = mapped_column(Date, index=True)
    class_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("classes.id", ondelete="RESTRICT"), index=True
    )
    source_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("front_office_sources.id", ondelete="RESTRICT"), index=True
    )
    reference_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("front_office_references.id", ondelete="RESTRICT"), index=True
    )
    assigned_staff_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("staff.id", ondelete="RESTRICT"), index=True
    )
    no_of_children: Mapped[int] = mapped_column(Integer, default=1, server_default=text("1"))
    status: Mapped[EnquiryStatus] = mapped_column(
        str_enum(EnquiryStatus, "front_office_enquiry_status"),
        default=EnquiryStatus.ACTIVE,
        index=True,
    )
    created_by_user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    # Set by "convert": the online admission application created from this enquiry.
    online_admission_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("online_admissions.id", ondelete="RESTRICT"), unique=True
    )
    converted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    converted_by_user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )


class FrontOfficeEnquiryFollowUp(IdMixin, TimestampMixin, Base):
    __tablename__ = "front_office_enquiry_follow_ups"

    enquiry_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("front_office_enquiries.id", ondelete="RESTRICT"), index=True
    )
    follow_up_date: Mapped[date] = mapped_column(Date)
    next_follow_up_date: Mapped[date | None] = mapped_column(Date)
    response: Mapped[str] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )


# --- Visitor book ----------------------------------------------------------------------------


class FrontOfficeVisitor(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "front_office_visitors"
    __table_args__ = (
        CheckConstraint("number_of_persons BETWEEN 1 AND 500", name="persons_range"),
        CheckConstraint(
            "(meeting_with = 'staff' AND staff_id IS NOT NULL AND student_id IS NULL)"
            " OR (meeting_with = 'student' AND student_id IS NOT NULL AND staff_id IS NULL)"
            " OR (meeting_with = 'other' AND staff_id IS NULL AND student_id IS NULL)",
            name="meeting_target",
        ),
        CheckConstraint(
            "check_out_time IS NULL OR check_in_time IS NULL OR check_out_time >= check_in_time",
            name="times_ordered",
        ),
    )

    purpose_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("front_office_visitor_purposes.id", ondelete="RESTRICT"), index=True
    )
    name: Mapped[str] = mapped_column(String(150))
    phone: Mapped[str | None] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(String(255))
    # Type + number of the ID shown at the desk (e.g. "Passport X1234"); the scan is a file.
    id_proof: Mapped[str | None] = mapped_column(String(100))
    id_proof_file_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("files.id", ondelete="RESTRICT")
    )
    number_of_persons: Mapped[int] = mapped_column(Integer, default=1, server_default=text("1"))
    visit_date: Mapped[date] = mapped_column(Date, index=True)
    check_in_time: Mapped[time | None] = mapped_column(Time)
    check_out_time: Mapped[time | None] = mapped_column(Time)
    meeting_with: Mapped[MeetingWith] = mapped_column(
        str_enum(MeetingWith, "front_office_meeting_with"), default=MeetingWith.OTHER
    )
    staff_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("staff.id", ondelete="RESTRICT"), index=True
    )
    student_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("students.id", ondelete="RESTRICT"), index=True
    )
    note: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )


# --- Phone call log --------------------------------------------------------------------------


class FrontOfficePhoneCall(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "front_office_phone_calls"
    __table_args__ = (
        CheckConstraint(
            "duration_minutes IS NULL OR duration_minutes BETWEEN 0 AND 1440",
            name="duration_range",
        ),
    )

    call_type: Mapped[CallType] = mapped_column(str_enum(CallType, "front_office_call_type"))
    name: Mapped[str | None] = mapped_column(String(150))
    phone: Mapped[str] = mapped_column(String(30))
    call_date: Mapped[date] = mapped_column(Date, index=True)
    follow_up_date: Mapped[date | None] = mapped_column(Date, index=True)
    duration_minutes: Mapped[int | None] = mapped_column(Integer)
    description: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    created_by_user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )


# --- Postal dispatch / receive ---------------------------------------------------------------


class FrontOfficePostalRecord(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "front_office_postal_records"
    __table_args__ = (
        CheckConstraint(
            "(kind = 'dispatch' AND to_title IS NOT NULL)"
            " OR (kind = 'receive' AND from_title IS NOT NULL)",
            name="party_required",
        ),
        Index("ix_front_office_postal_records_kind_date", "kind", "postal_date"),
    )

    kind: Mapped[PostalKind] = mapped_column(str_enum(PostalKind, "front_office_postal_kind"))
    reference_no: Mapped[str | None] = mapped_column(String(50))
    to_title: Mapped[str | None] = mapped_column(String(150))
    from_title: Mapped[str | None] = mapped_column(String(150))
    address: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    postal_date: Mapped[date] = mapped_column(Date)
    attachment_file_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("files.id", ondelete="RESTRICT")
    )
    created_by_user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )


# --- Complaints ------------------------------------------------------------------------------


class FrontOfficeComplaint(IdMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "front_office_complaints"

    complaint_type_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("front_office_complaint_types.id", ondelete="RESTRICT"), index=True
    )
    source_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("front_office_sources.id", ondelete="RESTRICT"), index=True
    )
    complainant_name: Mapped[str] = mapped_column(String(150))
    phone: Mapped[str | None] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(String(255))
    complaint_date: Mapped[date] = mapped_column(Date, index=True)
    description: Mapped[str | None] = mapped_column(Text)
    assigned_staff_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("staff.id", ondelete="RESTRICT"), index=True
    )
    action_taken: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    status: Mapped[ComplaintStatus] = mapped_column(
        str_enum(ComplaintStatus, "front_office_complaint_status"),
        default=ComplaintStatus.OPEN,
        index=True,
    )
    resolved_on: Mapped[date | None] = mapped_column(Date)
    attachment_file_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("files.id", ondelete="RESTRICT")
    )
    created_by_user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
