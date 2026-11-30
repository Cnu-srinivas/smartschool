"""Request/response models of the hostel module. Money is ``Decimal`` (serialised as a string);
fine rules reuse the fees ``FineRule`` union."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, Field

from app.core.schemas import InputModel, ORMModel
from app.modules.fees.schemas import FineRule, NoFine
from app.modules.hostel.models import HostelAllocationStatus, HostelKind


def _blank_to_none(value: object) -> object:
    if isinstance(value, str) and not value.strip():
        return None
    return value


OptStr20 = Annotated[Annotated[str, Field(max_length=20)] | None, BeforeValidator(_blank_to_none)]
OptStr30 = Annotated[Annotated[str, Field(max_length=30)] | None, BeforeValidator(_blank_to_none)]
OptText = Annotated[Annotated[str, Field(max_length=2000)] | None, BeforeValidator(_blank_to_none)]
Money = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]

# --- Hostels / room types / rooms --------------------------------------------------------------


class HostelCreate(InputModel):
    name: str = Field(min_length=1, max_length=100)
    kind: HostelKind
    address: OptText = None
    intake: int | None = Field(default=None, ge=0, le=100_000)
    warden_staff_id: int | None = Field(default=None, ge=1)
    phone: OptStr30 = None
    description: OptText = None
    is_active: bool = True


class HostelUpdate(InputModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    kind: HostelKind | None = None
    address: OptText = None
    intake: int | None = Field(default=None, ge=0, le=100_000)
    warden_staff_id: int | None = Field(default=None, ge=1)
    phone: OptStr30 = None
    description: OptText = None
    is_active: bool | None = None


class HostelRead(ORMModel):
    id: int
    name: str
    kind: HostelKind
    address: str | None
    intake: int | None
    warden_staff_id: int | None
    warden_name: str | None = None
    phone: str | None
    description: str | None
    is_active: bool
    room_count: int = 0
    beds: int = 0
    # Students in the hostel today (selected academic year).
    occupied: int = 0
    created_at: datetime


class HostelStaffOption(BaseModel):
    id: int
    employee_id: str
    full_name: str
    is_active: bool


class HostelRoomTypeCreate(InputModel):
    name: str = Field(min_length=1, max_length=100)
    description: OptText = None


class HostelRoomTypeUpdate(InputModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: OptText = None


class HostelRoomTypeRead(ORMModel):
    id: int
    name: str
    description: str | None
    room_count: int = 0
    created_at: datetime


class HostelRoomCreate(InputModel):
    hostel_id: int = Field(ge=1)
    room_type_id: int = Field(ge=1)
    room_no: str = Field(min_length=1, max_length=30)
    floor: OptStr30 = None
    beds: int = Field(ge=1, le=100)
    cost_per_bed: Money = Decimal("0.00")
    description: OptText = None
    is_active: bool = True


class HostelRoomUpdate(InputModel):
    hostel_id: int | None = Field(default=None, ge=1)
    room_type_id: int | None = Field(default=None, ge=1)
    room_no: str | None = Field(default=None, min_length=1, max_length=30)
    floor: OptStr30 = None
    beds: int | None = Field(default=None, ge=1, le=100)
    cost_per_bed: Money | None = None
    description: OptText = None
    is_active: bool | None = None


class HostelRoomRead(BaseModel):
    id: int
    hostel_id: int
    hostel_name: str
    hostel_kind: HostelKind
    room_type_id: int
    room_type_name: str
    room_no: str
    floor: str | None
    beds: int
    cost_per_bed: Decimal
    description: str | None
    is_active: bool
    # Beds taken today (selected academic year) and still free.
    occupied: int = 0
    available: int = 0
    created_at: datetime


# --- Allocations -------------------------------------------------------------------------------


class HostelAllocationCreate(InputModel):
    student_id: int = Field(ge=1)
    room_id: int = Field(ge=1)
    bed_label: OptStr20 = None
    start_date: date | None = Field(
        default=None, description="Defaults to today (within the academic year)"
    )
    note: OptText = None


class HostelAllocationTransfer(InputModel):
    room_id: int = Field(ge=1)
    bed_label: OptStr20 = None
    effective_date: date = Field(description="First day in the new room")
    note: OptText = None


class HostelAllocationVacate(InputModel):
    vacate_date: date = Field(description="Last day in the room")
    note: OptText = None


class HostelAllocationRead(BaseModel):
    id: int
    student_id: int
    student_name: str
    admission_no: str
    gender: str | None
    enrollment_id: int
    class_section_label: str
    academic_year_id: int
    hostel_id: int
    hostel_name: str
    room_id: int
    room_no: str
    room_type_name: str
    bed_label: str | None
    cost_per_bed: Decimal
    start_date: date
    end_date: date | None
    status: HostelAllocationStatus
    note: str | None
    created_at: datetime


class HostelSyncResult(BaseModel):
    students: int = 0
    created: int = 0
    updated: int = 0
    removed: int = 0
    unchanged: int = 0
    # Lines with money on them that differ from the schedule: kept as they are.
    kept_locked: int = 0
    # Rooms with a cost per bed of 0: their periods are not billed.
    unpriced_rooms: list[str] = Field(default_factory=list)


class HostelAllocationResult(BaseModel):
    allocation: HostelAllocationRead
    sync: HostelSyncResult


class HostelFeeLineRead(BaseModel):
    period_start: date
    label: str
    allocation_id: int
    room_id: int
    room_no: str
    fee_invoice_line_id: int
    invoice_id: int
    description: str
    amount: Decimal
    discount_amount: Decimal
    paid_amount: Decimal
    balance: Decimal
    due_date: date
    status: Literal["paid", "partial", "unpaid", "void"]
    locked: bool


class HostelStudentRow(BaseModel):
    student_id: int
    enrollment_id: int
    admission_no: str
    student_name: str
    gender: str | None
    class_section_id: int
    class_section_label: str
    roll_no: str | None
    allocation: HostelAllocationRead | None
    billed_total: Decimal
    paid_total: Decimal
    balance: Decimal


class HostelStudentDetail(BaseModel):
    student_id: int
    enrollment_id: int | None
    admission_no: str
    student_name: str
    class_section_label: str | None
    academic_year_id: int
    allocations: list[HostelAllocationRead]
    fee_lines: list[HostelFeeLineRead]
    billed_total: Decimal
    paid_total: Decimal
    balance: Decimal


# --- Fee schedule ------------------------------------------------------------------------------


class HostelFeePeriodInput(InputModel):
    label: str = Field(min_length=1, max_length=50)
    start_date: date
    due_date: date
    fine_rule: FineRule = Field(default_factory=NoFine)


class HostelFeeScheduleUpdate(InputModel):
    periods: list[HostelFeePeriodInput] = Field(max_length=24)


class HostelFeePeriodRead(BaseModel):
    id: int
    label: str
    start_date: date
    end_date: date
    due_date: date
    fine_rule: FineRule
    billed_lines: int = 0


class HostelFeeScheduleRead(BaseModel):
    academic_year_id: int
    academic_year_name: str
    year_start: date
    year_end: date
    periods: list[HostelFeePeriodRead]


class HostelGenerateRequest(InputModel):
    hostel_id: int | None = Field(default=None, ge=1)
    student_ids: list[int] | None = Field(default=None, max_length=1000)


# --- Reports -----------------------------------------------------------------------------------


class HostelOccupancyRow(BaseModel):
    id: int
    label: str
    hostel_name: str
    room_type_name: str | None = None
    beds: int
    occupied: int
    available: int
    occupancy_percent: Decimal


class HostelOccupancyReport(BaseModel):
    academic_year_id: int
    as_of: date
    group_by: Literal["hostel", "room"]
    rows: list[HostelOccupancyRow]
    total_beds: int
    total_occupied: int


class HostelReportRow(BaseModel):
    allocation_id: int
    student_id: int
    admission_no: str
    student_name: str
    gender: str | None
    class_section_label: str
    guardian_name: str | None
    guardian_phone: str | None
    hostel_name: str
    room_no: str
    floor: str | None
    room_type_name: str
    bed_label: str | None
    cost_per_bed: Decimal
    start_date: date
    end_date: date | None


# --- Portal ------------------------------------------------------------------------------------


class HostelPortalAllocation(BaseModel):
    hostel_name: str
    hostel_kind: HostelKind
    hostel_address: str | None
    hostel_phone: str | None
    warden_name: str | None
    room_no: str
    floor: str | None
    room_type_name: str
    bed_label: str | None
    beds: int
    # Other students in the room today: a count only, never their names.
    roommates: int
    cost_per_bed: Decimal
    start_date: date
    end_date: date | None


class HostelPortalView(BaseModel):
    student_id: int
    academic_year_id: int
    academic_year_name: str
    allocation: HostelPortalAllocation | None
