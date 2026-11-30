"""Pydantic request/response models for the HR module."""

from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from typing import Annotated, Any

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from app.core.schemas import InputModel, ORMModel
from app.modules.core_staff.models import ContractType, Gender, MaritalStatus
from app.modules.core_staff.schemas import DepartmentRead, DesignationRead
from app.modules.hr.models import (
    AttendanceCategory,
    CalcType,
    ComponentKind,
    LeaveStatus,
    PaymentMethod,
    PayslipStatus,
    StaffStatusAction,
)
from app.modules.users.schemas import USERNAME_PATTERN

Money = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
Name = Annotated[str, Field(min_length=1, max_length=100)]
# list[str]: multiselect custom fields (validated by app.modules.custom_fields.hooks).
CustomValue = str | int | float | bool | list[str] | None

# --- Departments / designations ---------------------------------------------------------------


class MasterCreate(InputModel):
    name: Name
    is_active: bool = True


class MasterUpdate(InputModel):
    name: Name | None = None
    is_active: bool | None = None


class MasterRead(ORMModel):
    id: int
    name: str
    is_active: bool
    staff_count: int = 0


# --- Staff ------------------------------------------------------------------------------------


class _StaffFields(InputModel):
    last_name: str | None = Field(None, max_length=100)
    father_name: str | None = Field(None, max_length=150)
    mother_name: str | None = Field(None, max_length=150)
    gender: Gender | None = None
    date_of_birth: date | None = None
    marital_status: MaritalStatus | None = None
    email: EmailStr | None = None
    phone: str | None = Field(None, max_length=30)
    emergency_phone: str | None = Field(None, max_length=30)
    current_address: str | None = Field(None, max_length=2000)
    permanent_address: str | None = Field(None, max_length=2000)
    department_id: int | None = None
    designation_id: int | None = None
    qualification: str | None = Field(None, max_length=2000)
    work_experience: str | None = Field(None, max_length=2000)
    date_of_joining: date | None = None
    date_of_leaving: date | None = None
    contract_type: ContractType | None = None
    work_shift: str | None = Field(None, max_length=50)
    work_location: str | None = Field(None, max_length=100)
    basic_salary: Money | None = None
    epf_no: str | None = Field(None, max_length=50)
    bank_account_name: str | None = Field(None, max_length=150)
    bank_account_no: str | None = Field(None, max_length=50)
    bank_name: str | None = Field(None, max_length=150)
    bank_branch: str | None = Field(None, max_length=150)
    bank_ifsc: str | None = Field(None, max_length=20)
    social_links: dict[str, str] | None = None
    note: str | None = Field(None, max_length=5000)
    custom_fields: dict[str, CustomValue] | None = None

    @field_validator("social_links")
    @classmethod
    def _check_links(cls, value: dict[str, str] | None) -> dict[str, str] | None:
        if value is None:
            return value
        if len(value) > 20:
            raise ValueError("Too many social links")
        for key, url in value.items():
            if len(key) > 30 or len(url) > 500:
                raise ValueError("Social link key or URL too long")
        return value

    @field_validator("custom_fields")
    @classmethod
    def _check_custom(cls, value: dict[str, CustomValue] | None) -> dict[str, CustomValue] | None:
        if value is None:
            return value
        if len(value) > 50:
            raise ValueError("Too many custom fields")
        for key, item in value.items():
            if not key or len(key) > 50:
                raise ValueError("Custom field names must be 1-50 characters")
            if isinstance(item, str) and len(item) > 1000:
                raise ValueError("Custom field values must be at most 1000 characters")
        return value

    @model_validator(mode="after")
    def _check_dates(self) -> _StaffFields:
        joining, leaving = self.date_of_joining, self.date_of_leaving
        if joining and leaving and leaving < joining:
            raise ValueError("date_of_leaving must be on or after date_of_joining")
        if self.date_of_birth and self.date_of_birth > date.today():
            raise ValueError("date_of_birth cannot be in the future")
        return self


class StaffCreate(_StaffFields):
    # Omit to auto-generate from the HR settings prefix.
    employee_id: str | None = Field(
        None, min_length=1, max_length=50, pattern=r"^[A-Za-z0-9_./-]+$"
    )
    first_name: Name


class StaffUpdate(_StaffFields):
    employee_id: str | None = Field(
        None, min_length=1, max_length=50, pattern=r"^[A-Za-z0-9_./-]+$"
    )
    first_name: Name | None = None


class RoleRef(BaseModel):
    id: int
    name: str
    is_superadmin: bool


class StaffListItem(ORMModel):
    id: int
    employee_id: str
    first_name: str
    last_name: str | None
    full_name: str
    email: str | None
    phone: str | None
    gender: Gender | None
    department: DepartmentRead | None
    designation: DesignationRead | None
    date_of_joining: date | None
    contract_type: ContractType | None
    photo_file_id: int | None
    is_active: bool
    role: RoleRef | None = None
    user_id: int | None = None


class StaffAccountInfo(BaseModel):
    user_id: int
    username: str
    email: str | None
    is_active: bool
    role: RoleRef | None
    last_login_at: datetime | None


class StaffStatusChangeRead(ORMModel):
    id: int
    action: StaffStatusAction
    effective_date: date
    reason: str | None
    created_at: datetime


class StaffRead(StaffListItem):
    father_name: str | None
    mother_name: str | None
    date_of_birth: date | None
    marital_status: MaritalStatus | None
    emergency_phone: str | None
    current_address: str | None
    permanent_address: str | None
    department_id: int | None
    designation_id: int | None
    qualification: str | None
    work_experience: str | None
    date_of_leaving: date | None
    work_shift: str | None
    work_location: str | None
    basic_salary: Decimal
    epf_no: str | None
    bank_account_name: str | None
    bank_account_no: str | None
    bank_name: str | None
    bank_branch: str | None
    bank_ifsc: str | None
    social_links: dict[str, str]
    note: str | None
    custom_fields: dict[str, Any]
    created_at: datetime
    updated_at: datetime
    account: StaffAccountInfo | None = None
    last_status_change: StaffStatusChangeRead | None = None


class DisabledStaffItem(StaffListItem):
    disabled_on: date | None = None
    disable_reason: str | None = None


class StaffDisable(InputModel):
    reason: str = Field(min_length=1, max_length=1000)
    effective_date: date


class StaffEnable(InputModel):
    reason: str | None = Field(None, max_length=1000)
    effective_date: date | None = None


class StaffAccountCreate(InputModel):
    username: str = Field(pattern=USERNAME_PATTERN)
    password: str = Field(min_length=1, max_length=128)
    role_id: int
    # Defaults to the staff member's email.
    email: EmailStr | None = None
    must_change_password: bool = True


class StaffAccountUpdate(InputModel):
    role_id: int | None = None
    is_active: bool | None = None


class SignedUrl(BaseModel):
    url: str
    expires_at: datetime


# --- Documents / timeline ---------------------------------------------------------------------


class StaffDocumentRead(ORMModel):
    id: int
    staff_id: int
    title: str
    file_id: int
    original_name: str = ""
    content_type: str = ""
    size_bytes: int = 0
    created_at: datetime


class TimelineCreate(InputModel):
    title: str = Field(min_length=1, max_length=200)
    entry_date: date
    description: str | None = Field(None, max_length=5000)
    visible_to_staff: bool = False


class TimelineUpdate(InputModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    entry_date: date | None = None
    description: str | None = Field(None, max_length=5000)
    visible_to_staff: bool | None = None


class TimelineRead(ORMModel):
    id: int
    staff_id: int
    title: str
    entry_date: date
    description: str | None
    file_id: int | None
    visible_to_staff: bool
    created_at: datetime


# --- Import -----------------------------------------------------------------------------------


class ImportRowError(BaseModel):
    row: int
    field: str | None
    message: str


class StaffImportReport(BaseModel):
    dry_run: bool
    total_rows: int
    valid_rows: int
    created: int
    errors: list[ImportRowError]
    created_ids: list[int] = []


# --- ID card ----------------------------------------------------------------------------------


class StaffIdCard(BaseModel):
    staff_id: int
    employee_id: str
    full_name: str
    designation: str | None
    department: str | None
    phone: str | None
    email: str | None
    date_of_joining: date | None
    photo_url: str | None
    school_name: str
    school_address: str | None
    school_phone: str | None
    school_logo_url: str | None


# --- Settings ---------------------------------------------------------------------------------


class HrSettings(BaseModel):
    # date.weekday() numbering: 0 = Monday ... 6 = Sunday.
    weekend_days: list[int] = [5, 6]
    payroll_tax_percent: Decimal = Decimal("0.00")
    employee_id_prefix: str = "EMP"
    leave_notification_email: str | None = None
    # Expense head for the salary expense posted when a payslip is paid (None = the
    # "Salaries" head, created on first use).
    salary_expense_head_id: int | None = None


class HrSettingsUpdate(InputModel):
    weekend_days: list[Annotated[int, Field(ge=0, le=6)]] | None = Field(None, max_length=6)
    payroll_tax_percent: Annotated[Decimal, Field(ge=0, le=100, decimal_places=2)] | None = None
    employee_id_prefix: str | None = Field(None, max_length=20, pattern=r"^[A-Za-z0-9_./-]*$")
    leave_notification_email: EmailStr | None = None
    salary_expense_head_id: int | None = Field(None, ge=1)


# --- Staff attendance -------------------------------------------------------------------------


class AttendanceTypeCreate(InputModel):
    name: str = Field(min_length=1, max_length=50)
    code: str = Field(min_length=1, max_length=10, pattern=r"^[A-Za-z0-9_]+$")
    category: AttendanceCategory
    is_active: bool = True
    sort_order: int = Field(0, ge=0, le=1000)


class AttendanceTypeUpdate(InputModel):
    name: str | None = Field(None, min_length=1, max_length=50)
    category: AttendanceCategory | None = None
    is_active: bool | None = None
    sort_order: int | None = Field(None, ge=0, le=1000)


class AttendanceTypeRead(ORMModel):
    id: int
    name: str
    code: str
    category: AttendanceCategory
    is_active: bool
    sort_order: int


class AttendanceEntry(InputModel):
    staff_id: int
    attendance_type_id: int
    in_time: time | None = None
    out_time: time | None = None
    remark: str | None = Field(None, max_length=255)

    @model_validator(mode="after")
    def _times(self) -> AttendanceEntry:
        if self.in_time and self.out_time and self.out_time < self.in_time:
            raise ValueError("out_time must be after in_time")
        return self


class AttendanceSave(InputModel):
    date: date
    entries: list[AttendanceEntry] = Field(min_length=1, max_length=1000)


class AttendanceGridRow(BaseModel):
    staff_id: int
    employee_id: str
    full_name: str
    department: str | None
    designation: str | None
    role: str | None
    attendance_id: int | None
    attendance_type_id: int | None
    in_time: time | None
    out_time: time | None
    remark: str | None
    on_leave: bool


class AttendanceGrid(BaseModel):
    date: date
    is_weekend: bool
    already_marked: bool
    types: list[AttendanceTypeRead]
    rows: list[AttendanceGridRow]


class AttendanceSaveResult(BaseModel):
    created: int
    updated: int


class AttendanceReportRow(BaseModel):
    staff_id: int
    employee_id: str
    full_name: str
    department: str | None
    # day of month (as string) -> attendance type code
    days: dict[str, str]
    counts: dict[str, int]


class AttendanceReport(BaseModel):
    year: int
    month: int
    days_in_month: int
    types: list[AttendanceTypeRead]
    rows: list[AttendanceReportRow]


# --- Leave ------------------------------------------------------------------------------------


class LeaveTypeCreate(InputModel):
    name: Name
    is_paid: bool = True
    is_active: bool = True


class LeaveTypeUpdate(InputModel):
    name: Name | None = None
    is_paid: bool | None = None
    is_active: bool | None = None


class LeaveTypeRead(ORMModel):
    id: int
    name: str
    is_paid: bool
    is_active: bool


LeaveDays = Annotated[Decimal, Field(ge=0, le=366, max_digits=5, decimal_places=1)]


class AllocationItem(InputModel):
    leave_type_id: int
    days: LeaveDays


class AllocationsSet(InputModel):
    """Replace the allocations of one staff member OR one role for the academic year."""

    staff_id: int | None = None
    role_id: int | None = None
    items: list[AllocationItem] = Field(max_length=100)

    @model_validator(mode="after")
    def _one_target(self) -> AllocationsSet:
        if (self.staff_id is None) == (self.role_id is None):
            raise ValueError("Give exactly one of staff_id or role_id")
        return self


class AllocationRead(ORMModel):
    id: int
    academic_year_id: int
    leave_type_id: int
    leave_type_name: str
    staff_id: int | None
    role_id: int | None
    days: Decimal


class LeaveBalance(BaseModel):
    leave_type_id: int
    leave_type_name: str
    is_paid: bool
    allocated: Decimal
    used: Decimal
    pending: Decimal
    available: Decimal
    source: str  # "staff" | "role" | "none"


class LeaveBalances(BaseModel):
    staff_id: int
    academic_year_id: int
    balances: list[LeaveBalance]


class LeaveRequestBase(InputModel):
    leave_type_id: int
    start_date: date
    end_date: date
    reason: str | None = Field(None, max_length=2000)
    attachment_file_id: int | None = None

    @model_validator(mode="after")
    def _dates(self) -> LeaveRequestBase:
        if self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date")
        if (self.end_date - self.start_date).days > 366:
            raise ValueError("A leave request cannot exceed one year")
        return self


class MyLeaveRequestCreate(LeaveRequestBase):
    pass


class LeaveRequestCreate(LeaveRequestBase):
    """Admin creates a request on behalf of a staff member (starts pending)."""

    staff_id: int


class LeaveDecision(InputModel):
    note: str | None = Field(None, max_length=2000)


class LeaveRequestRead(ORMModel):
    id: int
    staff_id: int
    staff_name: str = ""
    employee_id: str = ""
    leave_type_id: int
    leave_type_name: str = ""
    is_paid: bool = True
    academic_year_id: int
    start_date: date
    end_date: date
    days: Decimal
    reason: str | None
    status: LeaveStatus
    decision_note: str | None
    decided_by_id: int | None
    decided_at: datetime | None
    applied_by_id: int | None
    attachment_file_id: int | None
    created_at: datetime


class WorkingDays(BaseModel):
    start_date: date
    end_date: date
    days: int
    weekend_days: list[int]
    holidays_applied: bool
    holidays: list[date] = Field(
        default_factory=list, description="School-wide holidays excluded from the range"
    )


# --- Payroll ----------------------------------------------------------------------------------


class SalaryComponentInput(InputModel):
    name: Name
    kind: ComponentKind
    calc_type: CalcType
    value: Money

    @model_validator(mode="after")
    def _percent(self) -> SalaryComponentInput:
        if self.calc_type is CalcType.PERCENT_OF_BASIC and self.value > 100:
            raise ValueError("A percentage cannot exceed 100")
        return self


class SalaryComponentRead(ORMModel):
    id: int
    name: str
    kind: ComponentKind
    calc_type: CalcType
    value: Decimal
    sort_order: int


class SalaryStructureRead(BaseModel):
    staff_id: int
    basic_salary: Decimal
    components: list[SalaryComponentRead]


class SalaryStructureUpdate(InputModel):
    basic_salary: Money | None = None
    components: list[SalaryComponentInput] = Field(max_length=50)


class PayrollPeriod(InputModel):
    year: int = Field(ge=2000, le=2100)
    month: int = Field(ge=1, le=12)


class PayrollPreviewRequest(PayrollPeriod):
    staff_ids: list[int] | None = Field(None, max_length=1000)
    department_id: int | None = None


class PayrollGenerateRequest(PayrollPeriod):
    staff_ids: list[int] = Field(min_length=1, max_length=1000)
    # Recompute existing DRAFT payslips (finalized/paid ones are never touched).
    regenerate_drafts: bool = False


class PayslipLineRead(ORMModel):
    name: str
    kind: ComponentKind
    calc_type: CalcType
    rate: Decimal
    amount: Decimal


class PayslipAmounts(BaseModel):
    basic: Decimal
    total_earnings: Decimal
    gross: Decimal
    working_days: int
    lwp_days: Decimal
    lwp_deduction: Decimal
    total_other_deductions: Decimal
    tax_percent: Decimal
    tax: Decimal
    total_deductions: Decimal
    net: Decimal
    lines: list[PayslipLineRead]


class PayrollPreviewItem(PayslipAmounts):
    staff_id: int
    employee_id: str
    staff_name: str
    department: str | None
    designation: str | None
    existing_payslip_id: int | None
    existing_status: PayslipStatus | None
    warnings: list[str]


class PayrollPreview(BaseModel):
    year: int
    month: int
    items: list[PayrollPreviewItem]
    total_gross: Decimal
    total_deductions: Decimal
    total_net: Decimal


class GenerateSkip(BaseModel):
    staff_id: int
    reason: str


class PayrollGenerateResult(BaseModel):
    created: list[int]
    regenerated: list[int]
    skipped: list[GenerateSkip]


class PayslipRead(ORMModel):
    id: int
    staff_id: int
    year: int
    month: int
    status: PayslipStatus
    staff_name: str
    employee_id: str
    department_id: int | None
    department_name: str | None
    designation_name: str | None
    basic: Decimal
    total_earnings: Decimal
    gross: Decimal
    working_days: int
    lwp_days: Decimal
    lwp_deduction: Decimal
    total_other_deductions: Decimal
    tax_percent: Decimal
    tax: Decimal
    total_deductions: Decimal
    net: Decimal
    finalized_at: datetime | None
    paid_on: date | None
    payment_method: PaymentMethod | None
    payment_reference: str | None
    payment_note: str | None
    expense_id: int | None = None
    created_at: datetime


class PayslipDetail(PayslipRead):
    lines: list[PayslipLineRead]


class PayslipIds(InputModel):
    ids: list[int] = Field(min_length=1, max_length=1000)


class BulkResult(BaseModel):
    done: list[int]
    skipped: list[GenerateSkip]


class PayslipPayment(InputModel):
    payment_method: PaymentMethod
    paid_on: date
    reference: str | None = Field(None, max_length=100)
    note: str | None = Field(None, max_length=2000)


# --- Reports ----------------------------------------------------------------------------------


class StaffReportRow(BaseModel):
    staff_id: int
    employee_id: str
    full_name: str
    email: str | None
    phone: str | None
    gender: Gender | None
    department: str | None
    designation: str | None
    role: str | None
    date_of_joining: date | None
    contract_type: ContractType | None
    basic_salary: Decimal
    is_active: bool
    leave_allocations: dict[str, Decimal]


class StaffReport(BaseModel):
    total: int
    rows: list[StaffReportRow]


class PayrollReportRow(BaseModel):
    payslip_id: int
    staff_id: int
    employee_id: str
    staff_name: str
    department: str | None
    year: int
    month: int
    status: PayslipStatus
    gross: Decimal
    total_deductions: Decimal
    tax: Decimal
    net: Decimal
    paid_on: date | None
    payment_method: PaymentMethod | None


class DepartmentTotal(BaseModel):
    department: str | None
    count: int
    gross: Decimal
    total_deductions: Decimal
    net: Decimal


class PayrollReport(BaseModel):
    rows: list[PayrollReportRow]
    by_department: list[DepartmentTotal]
    total_gross: Decimal
    total_deductions: Decimal
    total_net: Decimal
