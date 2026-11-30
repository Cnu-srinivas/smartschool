"""Request/response models for the fees module. Money is ``Decimal`` (serialised as strings)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.core.schemas import InputModel, ORMModel
from app.modules.fees.models import (
    DiscountKind,
    InvoiceKind,
    InvoiceStatus,
    LineKind,
    OfflineStatus,
    PaymentMethod,
    PaymentSource,
    PaymentStatus,
    ReminderKind,
)

Money = Annotated[Decimal, Field(max_digits=12, decimal_places=2)]
PositiveMoney = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]
NonNegativeMoney = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
Percent = Annotated[Decimal, Field(gt=0, le=100, max_digits=5, decimal_places=2)]

# --- Fine rules --------------------------------------------------------------------------------


class _RuleBase(InputModel):
    grace_days: int = Field(default=0, ge=0, le=365)


class NoFine(InputModel):
    kind: Literal["none"] = "none"


class FixedFine(_RuleBase):
    """A one-off amount once the line is overdue (after the grace days)."""

    kind: Literal["fixed"]
    amount: PositiveMoney


class PercentageFine(_RuleBase):
    """A one-off percentage of the line amount once overdue."""

    kind: Literal["percentage"]
    percent: Percent


class PerDayFine(_RuleBase):
    """``amount`` per overdue day (after the grace days), optionally capped."""

    kind: Literal["per_day"]
    amount: PositiveMoney
    cap: PositiveMoney | None = None


FineRule = Annotated[NoFine | FixedFine | PercentageFine | PerDayFine, Field(discriminator="kind")]

# --- Fee types / groups ------------------------------------------------------------------------


class FeeTypeCreate(InputModel):
    name: str = Field(min_length=1, max_length=100)
    code: str = Field(min_length=1, max_length=30, pattern=r"^[A-Za-z0-9_\-]+$")
    description: str | None = Field(default=None, max_length=1000)
    is_active: bool = True


class FeeTypeUpdate(InputModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    code: str | None = Field(
        default=None, min_length=1, max_length=30, pattern=r"^[A-Za-z0-9_\-]+$"
    )
    description: str | None = Field(default=None, max_length=1000)
    is_active: bool | None = None


class FeeTypeRead(ORMModel):
    id: int
    name: str
    code: str
    description: str | None
    is_active: bool
    created_at: datetime


class FeeGroupCreate(InputModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    is_active: bool = True


class FeeGroupUpdate(InputModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    is_active: bool | None = None


class FeeGroupRead(ORMModel):
    id: int
    name: str
    description: str | None
    is_active: bool
    created_at: datetime


# --- Structures --------------------------------------------------------------------------------


class StructureLineInput(InputModel):
    fee_type_id: int = Field(ge=1)
    amount: PositiveMoney
    due_date: date
    fine_rule: FineRule = Field(default_factory=NoFine)


def _unique_types(lines: list[StructureLineInput]) -> list[StructureLineInput]:
    seen: set[int] = set()
    for line in lines:
        if line.fee_type_id in seen:
            raise ValueError("Each fee type may appear only once in a structure")
        seen.add(line.fee_type_id)
    return lines


class FeeStructureCreate(InputModel):
    fee_group_id: int = Field(ge=1)
    academic_year_id: int | None = Field(default=None, ge=1)
    class_id: int | None = Field(default=None, ge=1)
    class_section_id: int | None = Field(default=None, ge=1)
    is_active: bool = True
    lines: list[StructureLineInput] = Field(min_length=1, max_length=100)

    _check_lines = field_validator("lines")(_unique_types)

    @model_validator(mode="after")
    def _one_target(self) -> FeeStructureCreate:
        if (self.class_id is None) == (self.class_section_id is None):
            raise ValueError("Give exactly one of class_id or class_section_id")
        return self


class FeeStructureUpdate(InputModel):
    is_active: bool | None = None
    lines: list[StructureLineInput] | None = Field(default=None, min_length=1, max_length=100)

    @field_validator("lines")
    @classmethod
    def _check(cls, lines: list[StructureLineInput] | None) -> list[StructureLineInput] | None:
        return _unique_types(lines) if lines is not None else None


class StructureLineRead(ORMModel):
    id: int
    fee_type_id: int
    fee_type_name: str = ""
    amount: Decimal
    due_date: date
    fine_rule: FineRule


class FeeStructureRead(ORMModel):
    id: int
    fee_group_id: int
    fee_group_name: str = ""
    academic_year_id: int
    class_id: int | None
    class_section_id: int | None
    target_label: str = ""
    is_active: bool
    total_amount: Decimal = Decimal("0.00")
    assigned_count: int = 0
    lines: list[StructureLineRead]
    created_at: datetime


# --- Discounts ---------------------------------------------------------------------------------


class FeeDiscountCreate(InputModel):
    name: str = Field(min_length=1, max_length=100)
    code: str = Field(min_length=1, max_length=30, pattern=r"^[A-Za-z0-9_\-]+$")
    description: str | None = Field(default=None, max_length=1000)
    kind: DiscountKind
    value: PositiveMoney
    fee_type_ids: list[int] = Field(default_factory=list, max_length=100)
    valid_from: date | None = None
    valid_until: date | None = None
    max_uses: int | None = Field(default=None, ge=1)
    is_active: bool = True

    @model_validator(mode="after")
    def _check(self) -> FeeDiscountCreate:
        if self.kind is DiscountKind.PERCENTAGE and self.value > 100:
            raise ValueError("A percentage discount cannot exceed 100")
        if self.valid_from and self.valid_until and self.valid_from > self.valid_until:
            raise ValueError("valid_from must be on or before valid_until")
        return self


class FeeDiscountUpdate(InputModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    code: str | None = Field(
        default=None, min_length=1, max_length=30, pattern=r"^[A-Za-z0-9_\-]+$"
    )
    description: str | None = Field(default=None, max_length=1000)
    kind: DiscountKind | None = None
    value: PositiveMoney | None = None
    fee_type_ids: list[int] | None = Field(default=None, max_length=100)
    valid_from: date | None = None
    valid_until: date | None = None
    max_uses: int | None = Field(default=None, ge=1)
    is_active: bool | None = None


class FeeDiscountRead(ORMModel):
    id: int
    name: str
    code: str
    description: str | None
    kind: DiscountKind
    value: Decimal
    fee_type_ids: list[int]
    valid_from: date | None
    valid_until: date | None
    max_uses: int | None
    used_count: int = 0
    is_active: bool
    created_at: datetime


class ApplyDiscount(InputModel):
    fee_discount_id: int = Field(ge=1)
    # Limit to these lines of the invoice (default: every applicable unpaid line).
    line_ids: list[int] | None = Field(default=None, max_length=200)


# --- Assignment / invoices ---------------------------------------------------------------------


class AssignmentRequest(InputModel):
    fee_structure_id: int = Field(ge=1)
    # Optional narrowing: one class-section (for class-level structures) and/or students.
    class_section_id: int | None = Field(default=None, ge=1)
    student_ids: list[int] | None = Field(default=None, max_length=2000)
    fee_discount_ids: list[int] = Field(default_factory=list, max_length=20)


class AssignmentCandidate(BaseModel):
    student_id: int
    enrollment_id: int
    admission_no: str
    full_name: str
    class_section_label: str
    roll_no: str | None
    already_assigned: bool
    invoice_id: int | None


class AssignmentPreview(BaseModel):
    fee_structure_id: int
    total_per_student: Decimal
    candidates: list[AssignmentCandidate]
    to_create: int
    already_assigned: int


class AssignmentResult(BaseModel):
    created: int
    skipped: int
    invoice_ids: list[int]


class InvoiceLineRead(ORMModel):
    id: int
    invoice_id: int
    kind: LineKind
    fee_type_id: int | None
    parent_line_id: int | None
    description: str
    amount: Decimal
    discount_amount: Decimal
    paid_amount: Decimal
    carried_forward_amount: Decimal
    balance: Decimal
    due_date: date
    fine_rule: FineRule
    # Computed as of the request's as-of date (not stored).
    accrued_fine: Decimal = Decimal("0.00")
    is_overdue: bool = False


class DiscountApplicationRead(ORMModel):
    id: int
    invoice_line_id: int
    fee_discount_id: int
    discount_name: str = ""
    amount: Decimal
    created_at: datetime


class InvoiceRead(ORMModel):
    id: int
    invoice_no: str
    student_id: int
    enrollment_id: int
    academic_year_id: int
    kind: InvoiceKind
    status: InvoiceStatus
    fee_structure_id: int | None
    fee_group_id: int | None
    carried_from_year_id: int | None
    title: str
    total_amount: Decimal = Decimal("0.00")
    total_discount: Decimal = Decimal("0.00")
    total_paid: Decimal = Decimal("0.00")
    total_balance: Decimal = Decimal("0.00")
    total_accrued_fine: Decimal = Decimal("0.00")
    as_of: date | None = None
    lines: list[InvoiceLineRead] = []
    discounts: list[DiscountApplicationRead] = []
    created_at: datetime


class InvoiceSummary(ORMModel):
    id: int
    invoice_no: str
    student_id: int
    student_name: str = ""
    admission_no: str = ""
    class_section_label: str = ""
    academic_year_id: int
    kind: InvoiceKind
    status: InvoiceStatus
    title: str
    total_amount: Decimal
    total_balance: Decimal
    next_due_date: date | None = None
    created_at: datetime


class ResyncResult(BaseModel):
    updated_lines: int
    added_lines: int
    removed_lines: int
    skipped_lines: int
    invoices: int


class PostFines(InputModel):
    as_of: date | None = None
    line_ids: list[int] | None = Field(default=None, max_length=200)


# --- Collection --------------------------------------------------------------------------------


class StudentFeeSearchRow(BaseModel):
    student_id: int
    enrollment_id: int | None
    admission_no: str
    full_name: str
    class_section_label: str | None
    total_balance: Decimal
    guardian_phone: str | None


class StudentFeeAccount(BaseModel):
    student_id: int
    admission_no: str
    full_name: str
    class_section_label: str | None
    enrollment_id: int | None
    as_of: date
    total_balance: Decimal
    total_accrued_fine: Decimal
    invoices: list[InvoiceRead]


class AllocationInput(InputModel):
    line_id: int = Field(ge=1)
    amount: NonNegativeMoney = Decimal("0.00")
    # Only for fee/opening-balance lines: pay (and post) this much of the line's fine.
    fine_amount: NonNegativeMoney = Decimal("0.00")

    @model_validator(mode="after")
    def _something(self) -> AllocationInput:
        if self.amount == 0 and self.fine_amount == 0:
            raise ValueError("Allocate a positive amount or fine_amount")
        return self


class CollectPayment(InputModel):
    student_id: int = Field(ge=1)
    method: PaymentMethod
    paid_on: date | None = None  # defaults to today; cannot be in the future
    reference: str | None = Field(default=None, max_length=100)
    note: str | None = Field(default=None, max_length=1000)
    allocations: list[AllocationInput] = Field(min_length=1, max_length=200)
    # Optional guard against a stale screen: if given it must equal the server total.
    expected_total: Money | None = None

    @field_validator("allocations")
    @classmethod
    def _unique(cls, value: list[AllocationInput]) -> list[AllocationInput]:
        ids = [a.line_id for a in value]
        if len(ids) != len(set(ids)):
            raise ValueError("Each line may appear only once")
        return value

    @model_validator(mode="after")
    def _reference(self) -> CollectPayment:
        if (
            self.method in (PaymentMethod.CHEQUE, PaymentMethod.BANK_TRANSFER)
            and not (self.reference or "").strip()
        ):
            raise ValueError("A reference is required for cheque and bank transfer payments")
        return self


class AllocationRead(ORMModel):
    id: int
    invoice_line_id: int
    amount: Decimal
    description: str = ""
    invoice_id: int | None = None
    kind: LineKind | None = None


class PaymentRead(ORMModel):
    id: int
    receipt_no: str
    academic_year_id: int
    student_id: int
    student_name: str = ""
    admission_no: str = ""
    class_section_label: str | None = None
    amount: Decimal
    allocated_amount: Decimal
    unallocated_amount: Decimal
    currency: str
    method: PaymentMethod
    source: PaymentSource
    status: PaymentStatus
    reference: str | None
    note: str | None
    paid_at: datetime
    collected_by_id: int | None
    collected_by_name: str | None = None
    provider: str | None
    provider_payment_id: str | None
    reversed_at: datetime | None
    reversal_reason: str | None
    allocations: list[AllocationRead] = []
    created_at: datetime


class ReversePayment(InputModel):
    reason: str = Field(min_length=3, max_length=1000)


# --- Carry forward -----------------------------------------------------------------------------


class CarryForwardRequest(InputModel):
    from_academic_year_id: int = Field(ge=1)
    to_academic_year_id: int = Field(ge=1)
    class_section_id: int | None = Field(default=None, ge=1)
    student_ids: list[int] | None = Field(default=None, max_length=5000)
    due_date: date | None = None

    @model_validator(mode="after")
    def _years(self) -> CarryForwardRequest:
        if self.from_academic_year_id == self.to_academic_year_id:
            raise ValueError("Source and target academic years must differ")
        return self


class CarryForwardRow(BaseModel):
    student_id: int
    admission_no: str
    full_name: str
    from_class_section_label: str | None
    to_enrollment_id: int | None
    to_class_section_label: str | None
    balance: Decimal
    already_carried: bool
    can_carry: bool
    reason: str | None


class CarryForwardPreview(BaseModel):
    rows: list[CarryForwardRow]
    total_balance: Decimal
    carriable: int


class CarryForwardResult(BaseModel):
    created: int
    skipped: int
    invoice_ids: list[int]


# --- Offline submissions -----------------------------------------------------------------------


class RequestedLine(BaseModel):
    line_id: int = Field(ge=1)
    amount: PositiveMoney


class OfflineSubmissionRead(ORMModel):
    id: int
    student_id: int
    student_name: str = ""
    admission_no: str = ""
    submitted_by_id: int
    amount: Decimal
    requested_lines: list[RequestedLine]
    paid_on: date
    bank_from: str | None
    bank_account_to: str | None
    reference: str
    note: str | None
    slip_file_id: int
    status: OfflineStatus
    reviewed_by_id: int | None
    reviewed_at: datetime | None
    review_note: str | None
    payment_id: int | None
    receipt_no: str | None = None
    created_at: datetime


class ApproveOffline(InputModel):
    # Staff may re-allocate; default = the payer's requested lines, clipped to nothing.
    allocations: list[AllocationInput] | None = Field(default=None, max_length=200)
    note: str | None = Field(default=None, max_length=1000)


class RejectOffline(InputModel):
    note: str = Field(min_length=3, max_length=1000)


# --- Reminders ---------------------------------------------------------------------------------


class ReminderRuleInput(InputModel):
    kind: ReminderKind
    days: int = Field(ge=0, le=365)
    is_active: bool = True
    send_email: bool = True
    send_sms: bool = False


class ReminderRulesUpdate(InputModel):
    rules: list[ReminderRuleInput] = Field(max_length=20)

    @field_validator("rules")
    @classmethod
    def _unique(cls, rules: list[ReminderRuleInput]) -> list[ReminderRuleInput]:
        keys = [(r.kind, r.days) for r in rules]
        if len(keys) != len(set(keys)):
            raise ValueError("Duplicate reminder rule")
        return rules


class ReminderRuleRead(ORMModel):
    id: int
    kind: ReminderKind
    days: int
    is_active: bool
    send_email: bool
    send_sms: bool


class ReminderRunResult(BaseModel):
    run_on: date
    lines: int
    students: int
    emails: int
    sms: int
