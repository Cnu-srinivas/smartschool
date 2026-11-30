"""Front office request/response schemas (names are prefixed: the OpenAPI registry is global)."""

from __future__ import annotations

from datetime import date, datetime, time
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from app.core.schemas import InputModel, ORMModel
from app.modules.admissions.models import AdmissionStatus
from app.modules.admissions.schemas import ApplicationFields
from app.modules.front_office.models import (
    CallType,
    ComplaintStatus,
    EnquiryStatus,
    MeetingWith,
    PostalKind,
)

PHONE_RE = r"^[0-9+()\-. ]{3,30}$"
LONG_TEXT = 5000


class _Blankable(InputModel):
    """Empty strings from HTML forms mean "no value"."""

    @field_validator("*", mode="before")
    @classmethod
    def _blank(cls, value: Any) -> Any:
        return None if value == "" else value


# --- Shared refs ------------------------------------------------------------------------------


class FrontOfficeNamedRef(BaseModel):
    id: int
    name: str


class FrontOfficeStudentRef(BaseModel):
    id: int
    full_name: str
    admission_no: str
    class_section_label: str | None = None


class FrontOfficeFileMeta(BaseModel):
    id: int
    original_name: str
    content_type: str
    size_bytes: int


# --- Setup lookups ----------------------------------------------------------------------------


class FrontOfficeLookupKind(StrEnum):
    """Path segment of the four setup lists (``/front-office/setup/{kind}``)."""

    VISITOR_PURPOSES = "visitor-purposes"
    COMPLAINT_TYPES = "complaint-types"
    SOURCES = "sources"
    REFERENCES = "references"


class FrontOfficeLookupRead(ORMModel):
    id: int
    name: str
    description: str | None
    is_active: bool
    usage_count: int = 0


class FrontOfficeLookupCreate(_Blankable):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=2000)
    is_active: bool = True


class FrontOfficeLookupUpdate(_Blankable):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=2000)
    is_active: bool | None = None


# --- Options for pickers ----------------------------------------------------------------------


class FrontOfficeStaffOption(BaseModel):
    id: int
    employee_id: str
    full_name: str


class FrontOfficeClassOption(BaseModel):
    id: int
    name: str


class FrontOfficeClassSectionOption(BaseModel):
    id: int
    class_id: int
    label: str


class FrontOfficeStudentOption(BaseModel):
    id: int
    full_name: str
    admission_no: str
    class_section_label: str | None = None


# --- Admission enquiries ----------------------------------------------------------------------


class FrontOfficeEnquiryCreate(_Blankable):
    name: str = Field(min_length=1, max_length=150)
    phone: str = Field(pattern=PHONE_RE)
    email: EmailStr | None = None
    address: str | None = Field(default=None, max_length=2000)
    description: str | None = Field(default=None, max_length=LONG_TEXT)
    note: str | None = Field(default=None, max_length=LONG_TEXT)
    enquiry_date: date
    next_follow_up_date: date | None = None
    class_id: int | None = Field(default=None, ge=1)
    source_id: int | None = Field(default=None, ge=1)
    reference_id: int | None = Field(default=None, ge=1)
    assigned_staff_id: int | None = Field(default=None, ge=1)
    no_of_children: int = Field(default=1, ge=1, le=20)

    @model_validator(mode="after")
    def _follow_up_after_enquiry(self) -> FrontOfficeEnquiryCreate:
        if self.next_follow_up_date and self.next_follow_up_date < self.enquiry_date:
            raise ValueError("next_follow_up_date cannot be before enquiry_date")
        return self


class FrontOfficeEnquiryUpdate(_Blankable):
    name: str | None = Field(default=None, min_length=1, max_length=150)
    phone: str | None = Field(default=None, pattern=PHONE_RE)
    email: EmailStr | None = None
    address: str | None = Field(default=None, max_length=2000)
    description: str | None = Field(default=None, max_length=LONG_TEXT)
    note: str | None = Field(default=None, max_length=LONG_TEXT)
    enquiry_date: date | None = None
    next_follow_up_date: date | None = None
    class_id: int | None = Field(default=None, ge=1)
    source_id: int | None = Field(default=None, ge=1)
    reference_id: int | None = Field(default=None, ge=1)
    assigned_staff_id: int | None = Field(default=None, ge=1)
    no_of_children: int | None = Field(default=None, ge=1, le=20)
    status: EnquiryStatus | None = None


class FrontOfficeAdmissionLink(BaseModel):
    id: int
    reference_no: str
    status: AdmissionStatus
    student_id: int | None


class FrontOfficeEnquiryRead(BaseModel):
    id: int
    name: str
    phone: str
    email: str | None
    address: str | None
    description: str | None
    note: str | None
    enquiry_date: date
    next_follow_up_date: date | None
    school_class: FrontOfficeNamedRef | None
    source: FrontOfficeNamedRef | None
    reference: FrontOfficeNamedRef | None
    assigned_staff: FrontOfficeNamedRef | None
    no_of_children: int
    status: EnquiryStatus
    # Active/passive lead whose next follow-up date is in the past (legacy red rows).
    is_overdue: bool
    follow_up_count: int
    last_follow_up_date: date | None
    created_by: str | None
    created_at: datetime
    updated_at: datetime
    admission: FrontOfficeAdmissionLink | None = None
    converted_at: datetime | None


class FrontOfficeFollowUpCreate(_Blankable):
    follow_up_date: date
    next_follow_up_date: date | None = None
    response: str = Field(min_length=1, max_length=LONG_TEXT)
    note: str | None = Field(default=None, max_length=LONG_TEXT)
    # Optional status change recorded with the follow-up (needs admission_enquiry:edit).
    status: EnquiryStatus | None = None

    @model_validator(mode="after")
    def _next_after(self) -> FrontOfficeFollowUpCreate:
        if self.next_follow_up_date and self.next_follow_up_date < self.follow_up_date:
            raise ValueError("next_follow_up_date cannot be before follow_up_date")
        return self


class FrontOfficeFollowUpRead(ORMModel):
    id: int
    enquiry_id: int
    follow_up_date: date
    next_follow_up_date: date | None
    response: str
    note: str | None
    created_by: str | None = None
    created_at: datetime


class FrontOfficeEnquiryConvert(ApplicationFields):
    """The online admission application to create (pre-filled from the enquiry in the UI)."""


class FrontOfficeEnquiryStats(BaseModel):
    """Counts per status for enquiries dated in ``[date_from, date_to]``."""

    date_from: date
    date_to: date
    total: int
    by_status: dict[str, int]
    follow_ups_due: int


# --- Visitor book -----------------------------------------------------------------------------


def check_meeting(
    meeting_with: MeetingWith | None, staff_id: int | None, student_id: int | None
) -> None:
    """Raise ``ValueError`` unless the meeting target matches ``meeting_with``."""
    if meeting_with is MeetingWith.STAFF and (staff_id is None or student_id is not None):
        raise ValueError("meeting with staff requires staff_id (and no student_id)")
    if meeting_with is MeetingWith.STUDENT and (student_id is None or staff_id is not None):
        raise ValueError("meeting with a student requires student_id (and no staff_id)")
    if meeting_with is MeetingWith.OTHER and (staff_id is not None or student_id is not None):
        raise ValueError("staff_id/student_id must be empty when meeting with 'other'")


class FrontOfficeVisitorCreate(_Blankable):
    purpose_id: int | None = Field(default=None, ge=1)
    name: str = Field(min_length=1, max_length=150)
    phone: str | None = Field(default=None, pattern=PHONE_RE)
    email: EmailStr | None = None
    id_proof: str | None = Field(default=None, max_length=100)
    number_of_persons: int = Field(default=1, ge=1, le=500)
    visit_date: date
    check_in_time: time | None = None
    check_out_time: time | None = None
    meeting_with: MeetingWith = MeetingWith.OTHER
    staff_id: int | None = Field(default=None, ge=1)
    student_id: int | None = Field(default=None, ge=1)
    note: str | None = Field(default=None, max_length=LONG_TEXT)

    @model_validator(mode="after")
    def _consistent(self) -> FrontOfficeVisitorCreate:
        check_meeting(self.meeting_with, self.staff_id, self.student_id)
        if self.check_in_time and self.check_out_time and self.check_out_time < self.check_in_time:
            raise ValueError("check_out_time cannot be before check_in_time")
        return self


class FrontOfficeVisitorUpdate(_Blankable):
    purpose_id: int | None = Field(default=None, ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=150)
    phone: str | None = Field(default=None, pattern=PHONE_RE)
    email: EmailStr | None = None
    id_proof: str | None = Field(default=None, max_length=100)
    number_of_persons: int | None = Field(default=None, ge=1, le=500)
    visit_date: date | None = None
    check_in_time: time | None = None
    check_out_time: time | None = None
    meeting_with: MeetingWith | None = None
    staff_id: int | None = Field(default=None, ge=1)
    student_id: int | None = Field(default=None, ge=1)
    note: str | None = Field(default=None, max_length=LONG_TEXT)


class FrontOfficeVisitorRead(BaseModel):
    id: int
    purpose: FrontOfficeNamedRef | None
    name: str
    phone: str | None
    email: str | None
    id_proof: str | None
    id_proof_file: FrontOfficeFileMeta | None
    number_of_persons: int
    visit_date: date
    check_in_time: time | None
    check_out_time: time | None
    meeting_with: MeetingWith
    staff: FrontOfficeNamedRef | None
    student: FrontOfficeStudentRef | None
    note: str | None
    created_by: str | None
    created_at: datetime
    updated_at: datetime


class FrontOfficeCheckOut(_Blankable):
    """Check a visitor out; ``check_out_time`` defaults to now in the school timezone."""

    check_out_time: time | None = None


# --- Phone call log ---------------------------------------------------------------------------


class FrontOfficePhoneCallCreate(_Blankable):
    call_type: CallType
    name: str | None = Field(default=None, max_length=150)
    phone: str = Field(pattern=PHONE_RE)
    call_date: date
    follow_up_date: date | None = None
    duration_minutes: int | None = Field(default=None, ge=0, le=1440)
    description: str | None = Field(default=None, max_length=LONG_TEXT)
    note: str | None = Field(default=None, max_length=LONG_TEXT)

    @model_validator(mode="after")
    def _follow_up_after_call(self) -> FrontOfficePhoneCallCreate:
        if self.follow_up_date and self.follow_up_date < self.call_date:
            raise ValueError("follow_up_date cannot be before call_date")
        return self


class FrontOfficePhoneCallUpdate(_Blankable):
    call_type: CallType | None = None
    name: str | None = Field(default=None, max_length=150)
    phone: str | None = Field(default=None, pattern=PHONE_RE)
    call_date: date | None = None
    follow_up_date: date | None = None
    duration_minutes: int | None = Field(default=None, ge=0, le=1440)
    description: str | None = Field(default=None, max_length=LONG_TEXT)
    note: str | None = Field(default=None, max_length=LONG_TEXT)


class FrontOfficePhoneCallRead(ORMModel):
    id: int
    call_type: CallType
    name: str | None
    phone: str
    call_date: date
    follow_up_date: date | None
    duration_minutes: int | None
    description: str | None
    note: str | None
    created_by: str | None = None
    created_at: datetime
    updated_at: datetime


# --- Postal dispatch / receive ----------------------------------------------------------------


class FrontOfficePostalCreate(_Blankable):
    reference_no: str | None = Field(default=None, max_length=50)
    to_title: str | None = Field(default=None, max_length=150)
    from_title: str | None = Field(default=None, max_length=150)
    address: str | None = Field(default=None, max_length=2000)
    note: str | None = Field(default=None, max_length=LONG_TEXT)
    postal_date: date


class FrontOfficePostalUpdate(_Blankable):
    reference_no: str | None = Field(default=None, max_length=50)
    to_title: str | None = Field(default=None, max_length=150)
    from_title: str | None = Field(default=None, max_length=150)
    address: str | None = Field(default=None, max_length=2000)
    note: str | None = Field(default=None, max_length=LONG_TEXT)
    postal_date: date | None = None


class FrontOfficePostalRead(BaseModel):
    id: int
    kind: PostalKind
    reference_no: str | None
    to_title: str | None
    from_title: str | None
    address: str | None
    note: str | None
    postal_date: date
    attachment: FrontOfficeFileMeta | None
    created_by: str | None
    created_at: datetime
    updated_at: datetime


# --- Complaints -------------------------------------------------------------------------------


class FrontOfficeComplaintCreate(_Blankable):
    complaint_type_id: int | None = Field(default=None, ge=1)
    source_id: int | None = Field(default=None, ge=1)
    complainant_name: str = Field(min_length=1, max_length=150)
    phone: str | None = Field(default=None, pattern=PHONE_RE)
    email: EmailStr | None = None
    complaint_date: date
    description: str | None = Field(default=None, max_length=LONG_TEXT)
    assigned_staff_id: int | None = Field(default=None, ge=1)
    action_taken: str | None = Field(default=None, max_length=LONG_TEXT)
    note: str | None = Field(default=None, max_length=LONG_TEXT)
    status: ComplaintStatus = ComplaintStatus.OPEN
    resolved_on: date | None = None


class FrontOfficeComplaintUpdate(_Blankable):
    complaint_type_id: int | None = Field(default=None, ge=1)
    source_id: int | None = Field(default=None, ge=1)
    complainant_name: str | None = Field(default=None, min_length=1, max_length=150)
    phone: str | None = Field(default=None, pattern=PHONE_RE)
    email: EmailStr | None = None
    complaint_date: date | None = None
    description: str | None = Field(default=None, max_length=LONG_TEXT)
    assigned_staff_id: int | None = Field(default=None, ge=1)
    action_taken: str | None = Field(default=None, max_length=LONG_TEXT)
    note: str | None = Field(default=None, max_length=LONG_TEXT)
    status: ComplaintStatus | None = None
    resolved_on: date | None = None


class FrontOfficeComplaintRead(BaseModel):
    id: int
    complaint_type: FrontOfficeNamedRef | None
    source: FrontOfficeNamedRef | None
    complainant_name: str
    phone: str | None
    email: str | None
    complaint_date: date
    description: str | None
    assigned_staff: FrontOfficeNamedRef | None
    action_taken: str | None
    note: str | None
    status: ComplaintStatus
    resolved_on: date | None
    attachment: FrontOfficeFileMeta | None
    created_by: str | None
    created_at: datetime
    updated_at: datetime
