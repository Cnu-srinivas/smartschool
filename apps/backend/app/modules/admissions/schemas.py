from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.core.schemas import InputModel
from app.modules.admissions.models import AdmissionStatus
from app.modules.core_staff.models import Gender
from app.modules.core_students.models import BloodGroup, GuardianRelation
from app.modules.students.schemas import ADMISSION_NO_PATTERN, Credential, NamedRef

PHONE_RE = r"^[0-9+()\-. ]{3,30}$"


class FieldMode(StrEnum):
    HIDDEN = "hidden"
    OPTIONAL = "optional"
    REQUIRED = "required"


# Configurable fields of the public form, with their defaults.
CONFIGURABLE_FIELDS: dict[str, FieldMode] = {
    "middle_name": FieldMode.OPTIONAL,
    "last_name": FieldMode.OPTIONAL,
    "blood_group": FieldMode.OPTIONAL,
    "religion": FieldMode.HIDDEN,
    "caste": FieldMode.HIDDEN,
    "category_id": FieldMode.HIDDEN,
    "mobile_no": FieldMode.OPTIONAL,
    "email": FieldMode.OPTIONAL,
    "current_address": FieldMode.OPTIONAL,
    "permanent_address": FieldMode.HIDDEN,
    "city": FieldMode.OPTIONAL,
    "state": FieldMode.HIDDEN,
    "postal_code": FieldMode.HIDDEN,
    "national_id_no": FieldMode.HIDDEN,
    "previous_school": FieldMode.OPTIONAL,
    "note": FieldMode.OPTIONAL,
    "father_name": FieldMode.OPTIONAL,
    "father_phone": FieldMode.OPTIONAL,
    "father_occupation": FieldMode.HIDDEN,
    "mother_name": FieldMode.OPTIONAL,
    "mother_phone": FieldMode.OPTIONAL,
    "mother_occupation": FieldMode.HIDDEN,
    "guardian_name": FieldMode.REQUIRED,
    "guardian_relation": FieldMode.OPTIONAL,
    "guardian_phone": FieldMode.REQUIRED,
    "guardian_email": FieldMode.OPTIONAL,
    "guardian_occupation": FieldMode.HIDDEN,
    "guardian_address": FieldMode.HIDDEN,
    "photo": FieldMode.OPTIONAL,
    "documents": FieldMode.OPTIONAL,
}


class ApplicationFields(InputModel):
    """Applicant data. Always required: first_name, gender, date_of_birth, class_section_id."""

    class_section_id: int = Field(ge=1)
    first_name: str = Field(min_length=1, max_length=100)
    middle_name: str | None = Field(default=None, max_length=100)
    last_name: str | None = Field(default=None, max_length=100)
    gender: Gender
    date_of_birth: date
    blood_group: BloodGroup | None = None
    religion: str | None = Field(default=None, max_length=50)
    caste: str | None = Field(default=None, max_length=50)
    category_id: int | None = Field(default=None, ge=1)
    mobile_no: str | None = Field(default=None, pattern=PHONE_RE)
    email: EmailStr | None = None
    current_address: str | None = Field(default=None, max_length=2000)
    permanent_address: str | None = Field(default=None, max_length=2000)
    city: str | None = Field(default=None, max_length=100)
    state: str | None = Field(default=None, max_length=100)
    postal_code: str | None = Field(default=None, max_length=20)
    national_id_no: str | None = Field(default=None, max_length=50)
    previous_school: str | None = Field(default=None, max_length=2000)
    note: str | None = Field(default=None, max_length=2000)
    father_name: str | None = Field(default=None, max_length=150)
    father_phone: str | None = Field(default=None, pattern=PHONE_RE)
    father_occupation: str | None = Field(default=None, max_length=150)
    mother_name: str | None = Field(default=None, max_length=150)
    mother_phone: str | None = Field(default=None, pattern=PHONE_RE)
    mother_occupation: str | None = Field(default=None, max_length=150)
    guardian_is: GuardianRelation = GuardianRelation.FATHER
    guardian_name: str | None = Field(default=None, max_length=150)
    guardian_relation: str | None = Field(default=None, max_length=50)
    guardian_phone: str | None = Field(default=None, pattern=PHONE_RE)
    guardian_email: EmailStr | None = None
    guardian_occupation: str | None = Field(default=None, max_length=150)
    guardian_address: str | None = Field(default=None, max_length=2000)

    @field_validator("*", mode="before")
    @classmethod
    def _blank(cls, value: Any) -> Any:
        return None if value == "" else value

    @field_validator("date_of_birth")
    @classmethod
    def _past(cls, value: date) -> date:
        if value >= date.today():
            raise ValueError("date_of_birth must be in the past")
        return value


class ApplicationSubmit(ApplicationFields):
    accept_terms: bool = Field(description="Must be true")
    # Honeypot: real users never fill it (hidden in the form); bots usually do.
    website: str | None = Field(default=None, max_length=200)


class ApplicationUpdate(InputModel):
    """Admin corrections before approval (every field optional)."""

    class_section_id: int | None = Field(default=None, ge=1)
    first_name: str | None = Field(default=None, min_length=1, max_length=100)
    middle_name: str | None = Field(default=None, max_length=100)
    last_name: str | None = Field(default=None, max_length=100)
    gender: Gender | None = None
    date_of_birth: date | None = None
    blood_group: BloodGroup | None = None
    religion: str | None = Field(default=None, max_length=50)
    caste: str | None = Field(default=None, max_length=50)
    category_id: int | None = Field(default=None, ge=1)
    mobile_no: str | None = Field(default=None, pattern=PHONE_RE)
    email: EmailStr | None = None
    current_address: str | None = Field(default=None, max_length=2000)
    permanent_address: str | None = Field(default=None, max_length=2000)
    city: str | None = Field(default=None, max_length=100)
    state: str | None = Field(default=None, max_length=100)
    postal_code: str | None = Field(default=None, max_length=20)
    national_id_no: str | None = Field(default=None, max_length=50)
    previous_school: str | None = Field(default=None, max_length=2000)
    note: str | None = Field(default=None, max_length=2000)
    father_name: str | None = Field(default=None, max_length=150)
    father_phone: str | None = Field(default=None, pattern=PHONE_RE)
    father_occupation: str | None = Field(default=None, max_length=150)
    mother_name: str | None = Field(default=None, max_length=150)
    mother_phone: str | None = Field(default=None, pattern=PHONE_RE)
    mother_occupation: str | None = Field(default=None, max_length=150)
    guardian_is: GuardianRelation | None = None
    guardian_name: str | None = Field(default=None, max_length=150)
    guardian_relation: str | None = Field(default=None, max_length=50)
    guardian_phone: str | None = Field(default=None, pattern=PHONE_RE)
    guardian_email: EmailStr | None = None
    guardian_occupation: str | None = Field(default=None, max_length=150)
    guardian_address: str | None = Field(default=None, max_length=2000)

    @field_validator("*", mode="before")
    @classmethod
    def _blank(cls, value: Any) -> Any:
        return None if value == "" else value


class SubmitResult(BaseModel):
    reference_no: str
    status: AdmissionStatus
    submitted_at: datetime


class StatusCheck(InputModel):
    reference_no: str = Field(min_length=4, max_length=20)
    date_of_birth: date


class PublicStatus(BaseModel):
    reference_no: str
    status: AdmissionStatus
    applicant_name: str
    class_section: str
    submitted_at: datetime
    reviewed_at: datetime | None
    rejection_reason: str | None
    admission_no: str | None


class PublicForm(BaseModel):
    is_open: bool
    academic_year: NamedRef | None
    instructions: str | None
    terms: str | None
    fields: dict[str, FieldMode]
    class_sections: list[NamedRef]
    categories: list[NamedRef]
    max_documents: int


class AdmissionDocumentRead(BaseModel):
    id: int
    title: str
    file_id: int
    original_name: str
    content_type: str
    size_bytes: int
    url: str


class AdmissionListItem(BaseModel):
    id: int
    reference_no: str
    status: AdmissionStatus
    full_name: str
    gender: Gender
    date_of_birth: date
    class_section_id: int
    class_section_label: str
    guardian_name: str | None
    guardian_phone: str | None
    email: str | None
    submitted_at: datetime
    student_id: int | None


class AdmissionRead(BaseModel):
    id: int
    reference_no: str
    status: AdmissionStatus
    academic_year: NamedRef
    class_section: NamedRef
    first_name: str
    middle_name: str | None
    last_name: str | None
    full_name: str
    gender: Gender
    date_of_birth: date
    blood_group: BloodGroup | None
    religion: str | None
    caste: str | None
    category: NamedRef | None
    mobile_no: str | None
    email: str | None
    current_address: str | None
    permanent_address: str | None
    city: str | None
    state: str | None
    postal_code: str | None
    national_id_no: str | None
    previous_school: str | None
    note: str | None
    father_name: str | None
    father_phone: str | None
    father_occupation: str | None
    mother_name: str | None
    mother_phone: str | None
    mother_occupation: str | None
    guardian_is: GuardianRelation
    guardian_name: str | None
    guardian_relation: str | None
    guardian_phone: str | None
    guardian_email: str | None
    guardian_occupation: str | None
    guardian_address: str | None
    photo_url: str | None
    documents: list[AdmissionDocumentRead]
    submitted_at: datetime
    submitted_ip: str | None
    reviewed_at: datetime | None
    reviewed_by: str | None
    rejection_reason: str | None
    student_id: int | None


class ApproveRequest(InputModel):
    admission_no: str | None = Field(default=None, pattern=ADMISSION_NO_PATTERN)
    class_section_id: int | None = Field(default=None, ge=1)
    roll_no: str | None = Field(default=None, max_length=20)
    admission_date: date | None = None
    guardian_id: int | None = Field(
        default=None, ge=1, description="Link to an existing family (sibling) instead"
    )
    create_student_login: bool = True
    create_parent_login: bool = True
    send_credentials: bool = False


class ApproveResult(BaseModel):
    admission: AdmissionRead
    student_id: int
    credentials: list[Credential]


class RejectRequest(InputModel):
    reason: str = Field(min_length=3, max_length=2000)


class AdmissionSettingsRead(BaseModel):
    is_open: bool
    academic_year_id: int | None
    instructions: str | None
    terms: str | None
    fields: dict[str, FieldMode]
    class_section_ids: list[int]
    max_documents: int


class AdmissionSettingsUpdate(InputModel):
    is_open: bool | None = None
    academic_year_id: int | None = Field(default=None, ge=1)
    instructions: str | None = Field(default=None, max_length=10000)
    terms: str | None = Field(default=None, max_length=10000)
    fields: dict[str, FieldMode] | None = None
    class_section_ids: list[int] | None = Field(default=None, max_length=500)
    max_documents: int | None = Field(default=None, ge=0, le=10)

    @field_validator("fields")
    @classmethod
    def _known(cls, value: dict[str, FieldMode] | None) -> dict[str, FieldMode] | None:
        if value is not None:
            unknown = sorted(set(value) - set(CONFIGURABLE_FIELDS))
            if unknown:
                raise ValueError(f"Unknown fields: {', '.join(unknown)}")
        return value
