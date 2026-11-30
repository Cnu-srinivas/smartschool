from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from app.core.schemas import InputModel, ORMModel
from app.modules.core_staff.models import Gender
from app.modules.core_students.models import BloodGroup, EnrollmentStatus, GuardianRelation

MAX_CUSTOM_FIELDS = 50
ADMISSION_NO_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9/_.-]{0,49}$"
PHONE = Field(default=None, max_length=30, pattern=r"^[0-9+()\-. ]{3,30}$")


def check_custom_fields(value: dict[str, Any] | None) -> dict[str, Any] | None:
    if value is None:
        return None
    if len(value) > MAX_CUSTOM_FIELDS:
        raise ValueError(f"at most {MAX_CUSTOM_FIELDS} custom fields")
    for key, item in value.items():
        if not key or len(key) > 64:
            raise ValueError("custom field names must be 1-64 characters")
        scalar = item is None or isinstance(item, str | int | float | bool)
        list_of_str = isinstance(item, list) and all(isinstance(v, str) for v in item)
        if not (scalar or list_of_str):
            raise ValueError(f"custom field '{key}' must be a scalar or a list of strings")
        if isinstance(item, str) and len(item) > 2000:
            raise ValueError(f"custom field '{key}' is too long")
    return value


# --- Lookups (categories, houses, disable reasons) -----------------------------------------


class LookupCreate(InputModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    is_active: bool = True


class LookupUpdate(InputModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    is_active: bool | None = None


class LookupRead(ORMModel):
    id: int
    name: str
    description: str | None = None
    is_active: bool
    student_count: int = 0


class DisableReasonCreate(InputModel):
    name: str = Field(min_length=1, max_length=150)
    is_active: bool = True


class DisableReasonUpdate(InputModel):
    name: str | None = Field(default=None, min_length=1, max_length=150)
    is_active: bool | None = None


class NamedRef(BaseModel):
    id: int
    name: str


# --- Guardians -----------------------------------------------------------------------------


class GuardianFields(InputModel):
    father_name: str | None = Field(default=None, max_length=150)
    father_phone: str | None = PHONE
    father_occupation: str | None = Field(default=None, max_length=150)
    mother_name: str | None = Field(default=None, max_length=150)
    mother_phone: str | None = PHONE
    mother_occupation: str | None = Field(default=None, max_length=150)
    guardian_is: GuardianRelation = GuardianRelation.FATHER
    guardian_name: str | None = Field(default=None, max_length=150)
    guardian_relation: str | None = Field(default=None, max_length=50)
    guardian_phone: str | None = PHONE
    guardian_email: EmailStr | None = None
    guardian_occupation: str | None = Field(default=None, max_length=150)
    guardian_address: str | None = Field(default=None, max_length=2000)

    @field_validator("*", mode="before")
    @classmethod
    def _blank_to_none(cls, value: Any) -> Any:
        return None if value == "" else value


class GuardianInput(GuardianFields):
    @model_validator(mode="after")
    def _someone(self) -> GuardianInput:
        if not (self.guardian_name or self.father_name or self.mother_name):
            raise ValueError("Enter at least the guardian, father or mother name")
        return self


class GuardianUpdate(GuardianFields):
    guardian_is: GuardianRelation | None = None  # type: ignore[assignment]


class LoginInfo(BaseModel):
    id: int
    username: str
    is_active: bool
    last_login_at: datetime | None


class ChildBrief(BaseModel):
    id: int
    admission_no: str
    full_name: str
    is_active: bool
    class_section_label: str | None = None


class GuardianRead(ORMModel):
    id: int
    display_name: str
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
    children: list[ChildBrief] = []
    login: LoginInfo | None = None


class GuardianLink(InputModel):
    guardian_id: int = Field(ge=1)


# --- Students ------------------------------------------------------------------------------


class StudentFields(InputModel):
    """Profile fields shared by create and update (all optional here)."""

    admission_date: date | None = None
    middle_name: str | None = Field(default=None, max_length=100)
    last_name: str | None = Field(default=None, max_length=100)
    blood_group: BloodGroup | None = None
    religion: str | None = Field(default=None, max_length=50)
    caste: str | None = Field(default=None, max_length=50)
    category_id: int | None = Field(default=None, ge=1)
    house_id: int | None = Field(default=None, ge=1)
    mobile_no: str | None = PHONE
    email: EmailStr | None = None
    current_address: str | None = Field(default=None, max_length=2000)
    permanent_address: str | None = Field(default=None, max_length=2000)
    city: str | None = Field(default=None, max_length=100)
    state: str | None = Field(default=None, max_length=100)
    postal_code: str | None = Field(default=None, max_length=20)
    national_id_no: str | None = Field(default=None, max_length=50)
    local_id_no: str | None = Field(default=None, max_length=50)
    is_rte: bool | None = None
    previous_school: str | None = Field(default=None, max_length=2000)
    height_cm: Decimal | None = Field(default=None, ge=0, le=300, decimal_places=1)
    weight_kg: Decimal | None = Field(default=None, ge=0, le=500, decimal_places=1)
    measurement_date: date | None = None
    bank_account_no: str | None = Field(default=None, max_length=50)
    bank_name: str | None = Field(default=None, max_length=150)
    bank_ifsc: str | None = Field(default=None, max_length=20)
    note: str | None = Field(default=None, max_length=5000)
    custom_fields: dict[str, Any] | None = None

    @field_validator("*", mode="before")
    @classmethod
    def _blank_to_none(cls, value: Any) -> Any:
        return None if value == "" else value

    @field_validator("custom_fields")
    @classmethod
    def _custom(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        return check_custom_fields(value)

    @field_validator("date_of_birth", check_fields=False)
    @classmethod
    def _dob_past(cls, value: date | None) -> date | None:
        if value is not None and value >= date.today():
            raise ValueError("date_of_birth must be in the past")
        return value


class StudentCreate(StudentFields):
    admission_no: str | None = Field(
        default=None,
        pattern=ADMISSION_NO_PATTERN,
        description="Required unless automatic admission numbers are enabled",
    )
    first_name: str = Field(min_length=1, max_length=100)
    gender: Gender
    date_of_birth: date
    class_section_id: int = Field(ge=1, description="Enrolled in the selected academic year")
    roll_no: str | None = Field(default=None, max_length=20)
    guardian_id: int | None = Field(
        default=None, ge=1, description="Existing family (sibling) instead of `guardian`"
    )
    guardian: GuardianInput | None = None
    create_student_login: bool = False
    create_parent_login: bool = False
    send_credentials: bool = False

    @model_validator(mode="after")
    def _guardian(self) -> StudentCreate:
        if (self.guardian_id is None) == (self.guardian is None):
            raise ValueError("Provide either guardian_id (sibling) or guardian details")
        return self


class StudentUpdate(StudentFields):
    admission_no: str | None = Field(default=None, pattern=ADMISSION_NO_PATTERN)
    first_name: str | None = Field(default=None, min_length=1, max_length=100)
    gender: Gender | None = None
    date_of_birth: date | None = None


class EnrollmentInfo(BaseModel):
    id: int
    academic_year_id: int
    academic_year_name: str | None = None
    class_section_id: int
    class_id: int
    section_id: int
    class_section_label: str
    roll_no: str | None
    status: EnrollmentStatus
    enrolled_on: date | None
    left_on: date | None


class StudentRead(BaseModel):
    id: int
    admission_no: str
    admission_date: date | None
    first_name: str
    middle_name: str | None
    last_name: str | None
    full_name: str
    gender: Gender | None
    date_of_birth: date | None
    blood_group: BloodGroup | None
    religion: str | None
    caste: str | None
    category: NamedRef | None
    house: NamedRef | None
    mobile_no: str | None
    email: str | None
    current_address: str | None
    permanent_address: str | None
    city: str | None
    state: str | None
    postal_code: str | None
    photo_file_id: int | None
    photo_url: str | None
    national_id_no: str | None
    local_id_no: str | None
    is_rte: bool
    previous_school: str | None
    height_cm: Decimal | None
    weight_kg: Decimal | None
    measurement_date: date | None
    bank_account_no: str | None
    bank_name: str | None
    bank_ifsc: str | None
    note: str | None
    is_active: bool
    disabled_at: datetime | None
    disable_reason: NamedRef | None
    disabled_note: str | None
    custom_fields: dict[str, Any]
    enrollment: EnrollmentInfo | None
    guardian: GuardianRead | None
    login: LoginInfo | None
    created_at: datetime
    updated_at: datetime


class StudentListItem(BaseModel):
    id: int
    admission_no: str
    full_name: str
    first_name: str
    last_name: str | None
    gender: Gender | None
    date_of_birth: date | None
    mobile_no: str | None
    email: str | None
    photo_url: str | None
    is_active: bool
    disabled_at: datetime | None
    disable_reason: str | None
    category: str | None
    house: str | None
    guardian_name: str | None
    guardian_phone: str | None
    enrollment_id: int | None
    class_section_id: int | None
    class_section_label: str | None
    roll_no: str | None


class StudentStatusFilter(StrEnum):
    ACTIVE = "active"
    DISABLED = "disabled"
    ALL = "all"


class Credential(BaseModel):
    kind: Literal["student", "parent"]
    user_id: int
    username: str
    password: str | None = Field(description="Shown once; null when the login already existed")
    created: bool
    emailed_to: str | None = None


class StudentCreated(BaseModel):
    student: StudentRead
    credentials: list[Credential]


class LoginsCreate(InputModel):
    student: bool = True
    parent: bool = True
    send_email: bool = False


class PasswordResetRequest(InputModel):
    target: Literal["student", "parent"]
    send_email: bool = False


class CredentialsResult(BaseModel):
    credentials: list[Credential]


# --- Disable / bulk ------------------------------------------------------------------------


class DisableRequest(InputModel):
    disable_reason_id: int | None = Field(default=None, ge=1)
    note: str | None = Field(default=None, max_length=2000)


class BulkIds(InputModel):
    student_ids: list[int] = Field(min_length=1, max_length=500)

    @field_validator("student_ids")
    @classmethod
    def _unique(cls, value: list[int]) -> list[int]:
        return list(dict.fromkeys(value))


class BulkDisable(BulkIds):
    disable_reason_id: int | None = Field(default=None, ge=1)
    note: str | None = Field(default=None, max_length=2000)


class BulkResult(BaseModel):
    affected: int
    skipped: list[int] = []


# --- Documents / timeline ------------------------------------------------------------------


class DocumentRead(BaseModel):
    id: int
    student_id: int
    title: str
    file_id: int
    original_name: str
    content_type: str
    size_bytes: int
    url: str
    created_at: datetime


class TimelineUpdate(InputModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    entry_date: date | None = None
    description: str | None = Field(default=None, max_length=5000)
    is_visible_to_student: bool | None = None


class TimelineRead(BaseModel):
    id: int
    student_id: int
    title: str
    entry_date: date
    description: str | None
    is_visible_to_student: bool
    file_id: int | None
    file_name: str | None
    file_url: str | None
    created_at: datetime


class SignedUrl(BaseModel):
    url: str
    expires_at: datetime


# --- Enrollments / promotion ---------------------------------------------------------------


class EnrollmentCreate(InputModel):
    student_id: int = Field(ge=1)
    class_section_id: int = Field(ge=1)
    roll_no: str | None = Field(default=None, max_length=20)
    enrolled_on: date | None = None


class EnrollmentUpdate(InputModel):
    class_section_id: int | None = Field(default=None, ge=1)
    roll_no: str | None = Field(default=None, max_length=20)
    status: EnrollmentStatus | None = None
    left_on: date | None = None


class PromotionAction(StrEnum):
    PROMOTE = "promote"
    REPEAT = "repeat"
    LEAVE = "leave"


class PromotionScope(InputModel):
    from_academic_year_id: int = Field(ge=1)
    from_class_section_id: int = Field(ge=1)
    to_academic_year_id: int = Field(ge=1)
    to_class_section_id: int = Field(ge=1)

    @model_validator(mode="after")
    def _different_years(self) -> PromotionScope:
        if self.from_academic_year_id == self.to_academic_year_id:
            raise ValueError("The target academic year must differ from the source year")
        return self


class PromotionItem(InputModel):
    student_id: int = Field(ge=1)
    action: PromotionAction
    roll_no: str | None = Field(default=None, max_length=20)


class PromotionRequest(PromotionScope):
    students: list[PromotionItem] = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def _unique_students(self) -> PromotionRequest:
        ids = [s.student_id for s in self.students]
        if len(ids) != len(set(ids)):
            raise ValueError("Each student may appear only once")
        return self


class PromotionCandidate(BaseModel):
    student_id: int
    admission_no: str
    full_name: str
    roll_no: str | None
    enrollment_id: int
    enrollment_status: EnrollmentStatus
    target_enrollment: EnrollmentInfo | None
    already_processed: bool
    suggested_action: PromotionAction


class PromotionPreview(BaseModel):
    from_academic_year_id: int
    to_academic_year_id: int
    from_class_section: str
    to_class_section: str
    candidates: list[PromotionCandidate]


class PromotionOutcome(BaseModel):
    student_id: int
    action: PromotionAction
    result: Literal["applied", "unchanged"]
    new_enrollment_id: int | None


class PromotionResult(BaseModel):
    applied: int
    unchanged: int
    outcomes: list[PromotionOutcome]


# --- Settings ------------------------------------------------------------------------------


class StudentSettingsRead(ORMModel):
    auto_admission_no: bool
    admission_no_prefix: str
    admission_no_digits: int
    admission_no_next: int
    next_admission_no_preview: str | None = None


class StudentSettingsUpdate(InputModel):
    auto_admission_no: bool | None = None
    admission_no_prefix: str | None = Field(
        default=None, max_length=20, pattern=r"^[A-Za-z0-9/_.-]*$"
    )
    admission_no_digits: int | None = Field(default=None, ge=1, le=12)
    admission_no_next: int | None = Field(default=None, ge=1, le=10**12)


# --- CSV import ----------------------------------------------------------------------------


class ImportRowError(BaseModel):
    row: int = Field(description="1-based line number in the file (header = 1)")
    column: str | None
    message: str


class ImportReport(BaseModel):
    total_rows: int
    valid_rows: int
    errors: list[ImportRowError]
    created: int = 0
    created_students: list[NamedRef] = []
    credentials: list[Credential] = []
    committed: bool = False
