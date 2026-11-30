from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, Field

from app.core.pagination import Page
from app.core.schemas import InputModel, ORMModel
from app.modules.fees.schemas import StudentFeeAccount

PositiveMoney = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]


class HeadCreate(InputModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    is_active: bool = True


class HeadUpdate(InputModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    is_active: bool | None = None


class HeadRead(ORMModel):
    id: int
    name: str
    description: str | None
    is_active: bool
    created_at: datetime


class EntryCreate(InputModel):
    head_id: int = Field(ge=1)
    name: str = Field(min_length=1, max_length=150)
    invoice_no: str | None = Field(default=None, max_length=50)
    entry_date: date
    amount: PositiveMoney
    note: str | None = Field(default=None, max_length=2000)
    attachment_file_id: int | None = Field(default=None, ge=1)


class EntryUpdate(InputModel):
    head_id: int | None = Field(default=None, ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=150)
    invoice_no: str | None = Field(default=None, max_length=50)
    entry_date: date | None = None
    amount: PositiveMoney | None = None
    note: str | None = Field(default=None, max_length=2000)
    attachment_file_id: int | None = Field(default=None, ge=1)


class EntryRead(ORMModel):
    id: int
    head_id: int
    head_name: str = ""
    name: str
    invoice_no: str | None
    entry_date: date
    amount: Decimal
    note: str | None
    attachment_file_id: int | None
    attachment_name: str | None = None
    created_by_id: int | None
    created_at: datetime


class EntryPage(Page[EntryRead]):
    """A page plus the total of the whole filtered set (not just this page)."""

    total_amount: Decimal = Decimal("0.00")


class AttachmentRead(BaseModel):
    file_id: int
    original_name: str
    size_bytes: int
    content_type: str


# --- Reports -----------------------------------------------------------------------------------


class GroupTotal(BaseModel):
    key: str
    label: str
    count: int
    amount: Decimal


class FeeCollectionRow(BaseModel):
    payment_id: int
    receipt_no: str
    paid_at: datetime
    student_id: int
    student_name: str
    admission_no: str
    class_section_label: str | None
    method: str
    source: str
    provider: str | None
    collected_by: str | None
    reference: str | None
    amount: Decimal


class FeeCollectionReport(BaseModel):
    date_from: date
    date_to: date
    group_by: str
    rows: list[FeeCollectionRow]
    groups: list[GroupTotal]
    count: int
    total: Decimal
    reversed_count: int
    reversed_total: Decimal


class DailyRow(BaseModel):
    day: date
    count: int
    total: Decimal
    by_method: dict[str, Decimal]


class DailyCollectionReport(BaseModel):
    date_from: date
    date_to: date
    rows: list[DailyRow]
    total: Decimal


class BalanceRow(BaseModel):
    student_id: int
    admission_no: str
    full_name: str
    class_section_label: str
    total_amount: Decimal
    total_discount: Decimal
    total_paid: Decimal
    total_carried: Decimal
    balance: Decimal
    accrued_fine: Decimal
    overdue_balance: Decimal


class BalanceReport(BaseModel):
    academic_year_id: int
    as_of: date
    rows: list[BalanceRow]
    by_class: list[GroupTotal]
    total_amount: Decimal
    total_paid: Decimal
    total_balance: Decimal
    total_accrued_fine: Decimal


class LedgerRow(BaseModel):
    id: int
    entry_date: date
    head_id: int
    head_name: str
    name: str
    invoice_no: str | None
    amount: Decimal


class LedgerReport(BaseModel):
    date_from: date
    date_to: date
    rows: list[LedgerRow]
    by_head: list[GroupTotal]
    total: Decimal


class IncomeExpenseMonth(BaseModel):
    month: str  # YYYY-MM
    income: Decimal
    fee_collections: Decimal
    expense: Decimal
    net: Decimal


class IncomeExpenseReport(BaseModel):
    date_from: date
    date_to: date
    income_by_head: list[GroupTotal]
    expense_by_head: list[GroupTotal]
    # Fee payments received (completed, net of reversals), labelled separately from manual income.
    fee_collections: Decimal
    fee_collections_label: str
    total_income: Decimal
    total_income_including_fees: Decimal
    total_expense: Decimal
    net: Decimal
    months: list[IncomeExpenseMonth]


class StatementPayment(BaseModel):
    payment_id: int
    receipt_no: str
    paid_at: datetime
    method: str
    status: str
    amount: Decimal


class FeeStatement(BaseModel):
    account: StudentFeeAccount
    payments: list[StatementPayment]
    total_paid: Decimal
