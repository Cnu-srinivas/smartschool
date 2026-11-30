"""Pydantic request/response models for the library module (names prefixed ``Library``)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator

from app.core.schemas import InputModel, ORMModel
from app.modules.library.models import (
    LibraryCopyStatus,
    LibraryFineReason,
    LibraryFineStatus,
    LibraryLoanStatus,
    LibraryMemberType,
)

Money = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
CODE_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9/_.\- ]*$"
Code = Annotated[str, Field(min_length=1, max_length=50, pattern=CODE_PATTERN)]
Isbn = Annotated[str, Field(min_length=10, max_length=20, pattern=r"^[0-9Xx][0-9Xx\- ]+$")]
Note = Annotated[str, Field(max_length=500)]

# --- Books ------------------------------------------------------------------------------------


class _BookFields(InputModel):
    author: str | None = Field(None, max_length=255)
    publisher: str | None = Field(None, max_length=255)
    isbn: Isbn | None = None
    subject: str | None = Field(None, max_length=100)
    rack_no: str | None = Field(None, max_length=50)
    price: Money | None = None
    acquired_on: date | None = None
    description: str | None = Field(None, max_length=5000)


class LibraryBookCreate(_BookFields):
    title: str = Field(min_length=1, max_length=255)
    is_active: bool = True
    # Copies to create with the title: either a count (auto accession numbers) or the
    # accession numbers themselves.
    copy_count: int = Field(0, ge=0, le=200)
    accession_numbers: list[Code] | None = Field(None, max_length=200)

    @model_validator(mode="after")
    def _copies(self) -> LibraryBookCreate:
        if self.accession_numbers and self.copy_count not in (0, len(self.accession_numbers)):
            raise ValueError("copy_count must match the number of accession numbers")
        return self


class LibraryBookUpdate(_BookFields):
    title: str | None = Field(None, min_length=1, max_length=255)
    is_active: bool | None = None


class LibraryBookRead(ORMModel):
    id: int
    title: str
    author: str | None
    publisher: str | None
    isbn: str | None
    subject: str | None
    rack_no: str | None
    price: Decimal | None
    acquired_on: date | None
    description: str | None
    is_active: bool
    created_at: datetime
    total_copies: int = 0
    available_copies: int = 0
    issued_copies: int = 0


class LibraryCopyLoanBrief(BaseModel):
    loan_id: int
    member_id: int
    member_name: str
    card_no: str
    issued_on: date
    due_on: date


class LibraryCopyRead(ORMModel):
    id: int
    book_id: int
    accession_no: str
    barcode: str | None
    status: LibraryCopyStatus
    acquired_on: date | None
    price: Decimal | None
    note: str | None
    created_at: datetime
    has_history: bool = False
    current_loan: LibraryCopyLoanBrief | None = None


class LibraryBookDetail(LibraryBookRead):
    copies: list[LibraryCopyRead] = []


class LibraryCopiesCreate(InputModel):
    count: int = Field(1, ge=1, le=200)
    accession_numbers: list[Code] | None = Field(None, max_length=200)
    barcode: str | None = Field(None, min_length=1, max_length=64)
    acquired_on: date | None = None
    price: Money | None = None
    note: Note | None = None

    @model_validator(mode="after")
    def _consistent(self) -> LibraryCopiesCreate:
        if self.accession_numbers:
            if len({a.lower() for a in self.accession_numbers}) != len(self.accession_numbers):
                raise ValueError("Accession numbers must be unique")
            self.count = len(self.accession_numbers)
        if self.barcode and self.count != 1:
            raise ValueError("A barcode can only be given when adding one copy")
        return self


class LibraryCopyUpdate(InputModel):
    accession_no: Code | None = None
    barcode: str | None = Field(None, max_length=64)
    # ``issued`` is managed by loans and cannot be set here.
    status: Literal["available", "damaged", "lost", "withdrawn"] | None = None
    acquired_on: date | None = None
    price: Money | None = None
    note: Note | None = None


class LibraryCopyLookup(BaseModel):
    copy_id: int
    accession_no: str
    barcode: str | None
    status: LibraryCopyStatus
    book_id: int
    book_title: str
    author: str | None
    rack_no: str | None
    book_active: bool


class LibraryImportRowError(BaseModel):
    row: int
    field: str | None
    message: str


class LibraryBookImportReport(BaseModel):
    dry_run: bool
    total_rows: int
    valid_rows: int
    created: int
    copies_created: int
    errors: list[LibraryImportRowError]
    created_ids: list[int] = []


# --- Policies ---------------------------------------------------------------------------------


class LibraryPolicyRead(BaseModel):
    member_type: LibraryMemberType
    max_books: int
    loan_days: int
    max_renewals: int
    fine_per_day: Decimal
    max_fine: Decimal | None
    card_prefix: str
    is_default: bool = False


class LibraryPolicyUpdate(InputModel):
    max_books: int = Field(ge=0, le=100)
    loan_days: int = Field(ge=1, le=365)
    max_renewals: int = Field(ge=0, le=20)
    fine_per_day: Money
    max_fine: Money | None = None
    card_prefix: str = Field(min_length=1, max_length=20, pattern=r"^[A-Za-z0-9][A-Za-z0-9_\-]*$")


# --- Members ----------------------------------------------------------------------------------


class LibraryStudentMemberCreate(InputModel):
    student_id: int = Field(ge=1)
    card_no: Code | None = None
    note: Note | None = None


class LibraryStaffMemberCreate(InputModel):
    staff_id: int = Field(ge=1)
    card_no: Code | None = None
    note: Note | None = None


class LibraryMemberUpdate(InputModel):
    card_no: Code | None = None
    is_active: bool | None = None
    note: Note | None = None


class LibraryMemberRead(BaseModel):
    id: int
    member_type: LibraryMemberType
    student_id: int | None
    staff_id: int | None
    card_no: str
    is_active: bool
    joined_on: date
    note: str | None
    full_name: str
    # Admission number (students) or employee ID (staff).
    member_code: str | None
    class_section: str | None = None
    # The underlying student/staff record is active (inactive people cannot borrow).
    person_active: bool = True
    open_loans: int = 0
    overdue_loans: int = 0
    unpaid_fines: Decimal = Decimal("0.00")


class LibraryMemberDetail(LibraryMemberRead):
    policy: LibraryPolicyRead
    can_borrow: bool
    blocked_reason: str | None = None


class LibraryStudentCandidate(BaseModel):
    student_id: int
    full_name: str
    admission_no: str
    class_section_id: int
    class_section: str
    roll_no: str | None
    member_id: int | None
    card_no: str | None


class LibraryStaffCandidate(BaseModel):
    staff_id: int
    full_name: str
    employee_id: str
    department: str | None
    designation: str | None
    member_id: int | None
    card_no: str | None


# --- Loans ------------------------------------------------------------------------------------


class LibraryIssueCreate(InputModel):
    member_id: int = Field(ge=1)
    copy_id: int | None = Field(None, ge=1)
    # Accession number or barcode (scanner input) instead of copy_id.
    code: str | None = Field(None, min_length=1, max_length=64)
    due_on: date | None = None
    note: Note | None = None

    @model_validator(mode="after")
    def _one_copy(self) -> LibraryIssueCreate:
        if (self.copy_id is None) == (self.code is None):
            raise ValueError("Give either copy_id or code")
        return self


class LibraryReturnCreate(InputModel):
    returned_on: date | None = None
    condition: Literal["good", "damaged"] = "good"
    damage_charge: Money | None = None
    note: Note | None = None


class LibraryRenewCreate(InputModel):
    due_on: date | None = None


class LibraryLostCreate(InputModel):
    reported_on: date | None = None
    # Replacement charge; defaults to the copy price, then the book price.
    charge: Money | None = None
    note: Note | None = None


class LibraryFineBrief(BaseModel):
    id: int
    reason: LibraryFineReason
    amount: Decimal
    status: LibraryFineStatus


class LibraryLoanRead(BaseModel):
    id: int
    copy_id: int
    accession_no: str
    book_id: int
    book_title: str
    author: str | None
    member_id: int
    member_type: LibraryMemberType
    member_name: str
    card_no: str
    issued_on: date
    due_on: date
    returned_on: date | None
    status: LibraryLoanStatus
    renew_count: int
    # Days late: as of today for open loans, as of the return/lost date for closed ones.
    days_overdue: int
    # Fine the member would owe if the loan were returned today (open loans only).
    fine_estimate: Decimal
    fines: list[LibraryFineBrief] = []
    note: str | None
    return_note: str | None
    issued_by: str | None


class LibraryFineRead(BaseModel):
    id: int
    loan_id: int
    member_id: int
    member_type: LibraryMemberType
    member_name: str
    card_no: str
    book_title: str
    accession_no: str
    reason: LibraryFineReason
    days_overdue: int | None
    amount: Decimal
    status: LibraryFineStatus
    settled_on: date | None
    note: str | None
    created_at: datetime


class LibraryFinePay(InputModel):
    paid_on: date | None = None
    note: Note | None = None


class LibraryFineWaive(InputModel):
    reason: str = Field(min_length=1, max_length=500)


# --- Reports ----------------------------------------------------------------------------------


class LibraryLoanReportRow(BaseModel):
    loan_id: int
    book_title: str
    author: str | None
    isbn: str | None
    accession_no: str
    member_type: LibraryMemberType
    member_name: str
    member_code: str | None
    card_no: str
    class_section: str | None
    issued_on: date
    due_on: date
    returned_on: date | None
    status: LibraryLoanStatus
    days_overdue: int
    fine_estimate: Decimal
    fines_charged: Decimal


class LibraryInventoryReportRow(BaseModel):
    book_id: int
    title: str
    author: str | None
    isbn: str | None
    subject: str | None
    rack_no: str | None
    acquired_on: date | None
    price: Decimal | None
    total_copies: int
    available: int
    issued: int
    lost: int
    damaged: int
    withdrawn: int


# --- Portal -----------------------------------------------------------------------------------


class LibraryPortalSummary(BaseModel):
    is_member: bool
    card_no: str | None = None
    joined_on: date | None = None
    member_active: bool = False
    max_books: int | None = None
    loan_days: int | None = None
    open_loans: int = 0
    overdue_loans: int = 0
    unpaid_fines: Decimal = Decimal("0.00")


class LibraryPortalLoan(BaseModel):
    id: int
    book_title: str
    author: str | None
    accession_no: str
    issued_on: date
    due_on: date
    returned_on: date | None
    status: LibraryLoanStatus
    renew_count: int
    days_overdue: int
    fine_estimate: Decimal


class LibraryPortalFine(BaseModel):
    id: int
    book_title: str
    reason: LibraryFineReason
    days_overdue: int | None
    amount: Decimal
    status: LibraryFineStatus
    settled_on: date | None
    created_at: datetime


class LibraryCatalogBook(BaseModel):
    id: int
    title: str
    author: str | None
    publisher: str | None
    isbn: str | None
    subject: str | None
    rack_no: str | None
    total_copies: int
    available_copies: int


class LibraryDueReminderResult(BaseModel):
    run_on: date
    due_soon: int
    overdue: int
    notified: int
    skipped: int
    event_registered: bool
