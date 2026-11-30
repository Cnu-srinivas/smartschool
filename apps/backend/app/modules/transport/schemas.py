"""Request/response models of the transport module. Money is ``Decimal`` (serialised as a
string); fine rules reuse the fees ``FineRule`` union."""

from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, Field

from app.core.schemas import InputModel, ORMModel
from app.modules.fees.schemas import FineRule, NoFine
from app.modules.transport.models import TransportAssignmentStatus


def _blank_to_none(value: object) -> object:
    if isinstance(value, str) and not value.strip():
        return None
    return value


OptStr30 = Annotated[Annotated[str, Field(max_length=30)] | None, BeforeValidator(_blank_to_none)]
OptStr50 = Annotated[Annotated[str, Field(max_length=50)] | None, BeforeValidator(_blank_to_none)]
OptStr100 = Annotated[Annotated[str, Field(max_length=100)] | None, BeforeValidator(_blank_to_none)]
OptStr150 = Annotated[Annotated[str, Field(max_length=150)] | None, BeforeValidator(_blank_to_none)]
OptText = Annotated[Annotated[str, Field(max_length=2000)] | None, BeforeValidator(_blank_to_none)]
PositiveMoney = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]
Latitude = Annotated[Decimal, Field(ge=-90, le=90, max_digits=9, decimal_places=6)]
Longitude = Annotated[Decimal, Field(ge=-180, le=180, max_digits=9, decimal_places=6)]
Distance = Annotated[Decimal, Field(ge=0, max_digits=7, decimal_places=2)]

# --- Vehicles ----------------------------------------------------------------------------------


class TransportVehicleCreate(InputModel):
    vehicle_no: str = Field(min_length=1, max_length=30)
    model: OptStr100 = None
    manufacture_year: int | None = Field(default=None, ge=1950, le=2100)
    registration_no: OptStr50 = None
    chassis_no: OptStr50 = None
    capacity: int = Field(ge=1, le=500)
    driver_name: OptStr150 = None
    driver_licence: OptStr50 = None
    driver_phone: OptStr30 = None
    note: OptText = None
    is_active: bool = True


class TransportVehicleUpdate(InputModel):
    vehicle_no: str | None = Field(default=None, min_length=1, max_length=30)
    model: OptStr100 = None
    manufacture_year: int | None = Field(default=None, ge=1950, le=2100)
    registration_no: OptStr50 = None
    chassis_no: OptStr50 = None
    capacity: int | None = Field(default=None, ge=1, le=500)
    driver_name: OptStr150 = None
    driver_licence: OptStr50 = None
    driver_phone: OptStr30 = None
    note: OptText = None
    is_active: bool | None = None


class TransportVehicleRead(ORMModel):
    id: int
    vehicle_no: str
    model: str | None
    manufacture_year: int | None
    registration_no: str | None
    chassis_no: str | None
    capacity: int
    driver_name: str | None
    driver_licence: str | None
    driver_phone: str | None
    note: str | None
    is_active: bool
    document_count: int = 0
    # Students on this vehicle today (selected academic year).
    assigned_students: int = 0
    created_at: datetime


class TransportVehicleDocumentRead(BaseModel):
    id: int
    vehicle_id: int
    title: str
    file_id: int
    original_name: str
    content_type: str
    size_bytes: int
    created_at: datetime


class TransportSignedUrl(BaseModel):
    url: str
    expires_at: datetime


# --- Routes / pickup points / stops ------------------------------------------------------------


class TransportRouteCreate(InputModel):
    title: str = Field(min_length=1, max_length=100)
    description: OptText = None
    is_active: bool = True


class TransportRouteUpdate(InputModel):
    title: str | None = Field(default=None, min_length=1, max_length=100)
    description: OptText = None
    is_active: bool | None = None


class TransportRouteRead(ORMModel):
    id: int
    title: str
    description: str | None
    is_active: bool
    stop_count: int = 0
    # For the selected academic year.
    vehicle_count: int = 0
    assigned_students: int = 0
    created_at: datetime


class TransportPickupPointCreate(InputModel):
    name: str = Field(min_length=1, max_length=150)
    address: OptText = None
    latitude: Latitude | None = None
    longitude: Longitude | None = None


class TransportPickupPointUpdate(InputModel):
    name: str | None = Field(default=None, min_length=1, max_length=150)
    address: OptText = None
    latitude: Latitude | None = None
    longitude: Longitude | None = None


class TransportPickupPointRead(ORMModel):
    id: int
    name: str
    address: str | None
    latitude: Decimal | None
    longitude: Decimal | None
    route_count: int = 0
    created_at: datetime


class TransportRouteStopCreate(InputModel):
    pickup_point_id: int = Field(ge=1)
    pickup_time: time | None = None
    drop_time: time | None = None
    distance_km: Distance | None = None
    # 1-based position; default = last.
    stop_order: int | None = Field(default=None, ge=1, le=500)


class TransportRouteStopUpdate(InputModel):
    pickup_time: time | None = None
    drop_time: time | None = None
    distance_km: Distance | None = None


class TransportRouteStopOrder(InputModel):
    stop_ids: list[int] = Field(min_length=1, max_length=500)


class TransportRouteStopRead(BaseModel):
    id: int
    route_id: int
    route_title: str
    pickup_point_id: int
    pickup_point_name: str
    address: str | None
    latitude: Decimal | None
    longitude: Decimal | None
    stop_order: int
    pickup_time: time | None
    drop_time: time | None
    distance_km: Decimal | None
    # Students using this stop today (selected academic year).
    assigned_students: int = 0


# --- Vehicles per route (academic year) --------------------------------------------------------


class TransportRouteVehicleCreate(InputModel):
    route_id: int = Field(ge=1)
    vehicle_id: int = Field(ge=1)


class TransportRouteVehicleRead(BaseModel):
    id: int
    academic_year_id: int
    route_id: int
    route_title: str
    vehicle_id: int
    vehicle_no: str
    vehicle_model: str | None
    capacity: int
    driver_name: str | None
    driver_phone: str | None
    # Students on this route with this vehicle today.
    assigned_students: int = 0


# --- Fee master --------------------------------------------------------------------------------


class TransportFeeMonthInput(InputModel):
    month: date = Field(description="Any day of the month billed (stored as the first day)")
    due_date: date
    fine_rule: FineRule = Field(default_factory=NoFine)


class TransportFeeScheduleUpdate(InputModel):
    months: list[TransportFeeMonthInput] = Field(max_length=24)


class TransportFeeMonthRead(BaseModel):
    id: int
    month: date
    due_date: date
    fine_rule: FineRule
    billed_lines: int = 0


class TransportPointFeeInput(InputModel):
    pickup_point_id: int = Field(ge=1)
    # null removes the fee (lines already billed are snapshots and stay).
    amount: PositiveMoney | None = None


class TransportPointFeesUpdate(InputModel):
    fees: list[TransportPointFeeInput] = Field(max_length=1000)


class TransportPointFeeRead(BaseModel):
    pickup_point_id: int
    pickup_point_name: str
    amount: Decimal | None
    route_titles: list[str] = Field(default_factory=list)
    assigned_students: int = 0


class TransportFeeMasterRead(BaseModel):
    academic_year_id: int
    academic_year_name: str
    year_start: date
    year_end: date
    # First days of every month of the academic year (the choices for the schedule).
    available_months: list[date]
    months: list[TransportFeeMonthRead]
    pickup_point_fees: list[TransportPointFeeRead]


# --- Student assignments -----------------------------------------------------------------------


class TransportAssignmentCreate(InputModel):
    student_id: int = Field(ge=1)
    route_id: int = Field(ge=1)
    pickup_point_id: int = Field(ge=1)
    vehicle_id: int | None = Field(default=None, ge=1)
    start_date: date | None = Field(
        default=None, description="Defaults to today (within the academic year)"
    )
    note: OptText = None


class TransportAssignmentChange(InputModel):
    route_id: int = Field(ge=1)
    pickup_point_id: int = Field(ge=1)
    vehicle_id: int | None = Field(default=None, ge=1)
    effective_date: date = Field(description="First day on the new route / stop / vehicle")
    note: OptText = None


class TransportAssignmentCancel(InputModel):
    effective_date: date = Field(description="First day without transport")
    note: OptText = None


class TransportAssignmentRead(BaseModel):
    id: int
    student_id: int
    student_name: str
    admission_no: str
    enrollment_id: int
    class_section_label: str
    academic_year_id: int
    route_id: int
    route_title: str
    pickup_point_id: int
    pickup_point_name: str
    vehicle_id: int | None
    vehicle_no: str | None
    start_date: date
    end_date: date | None
    status: TransportAssignmentStatus
    note: str | None
    # The pickup point's fee for the academic year (null = not set).
    monthly_fee: Decimal | None
    created_at: datetime


class TransportSyncResult(BaseModel):
    students: int = 0
    created: int = 0
    updated: int = 0
    removed: int = 0
    unchanged: int = 0
    # Lines with money on them that differ from the master: kept as they are.
    kept_locked: int = 0
    # Pickup points without a fee for the year: their months are not billed.
    missing_fee_points: list[str] = Field(default_factory=list)


class TransportAssignmentResult(BaseModel):
    assignment: TransportAssignmentRead
    sync: TransportSyncResult


class TransportGenerateRequest(InputModel):
    class_section_id: int | None = Field(default=None, ge=1)
    student_ids: list[int] | None = Field(default=None, max_length=1000)


class TransportFeeLineRead(BaseModel):
    month: date
    assignment_id: int
    pickup_point_id: int
    pickup_point_name: str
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


class TransportStudentRow(BaseModel):
    student_id: int
    enrollment_id: int
    admission_no: str
    student_name: str
    class_section_id: int
    class_section_label: str
    roll_no: str | None
    # Current assignment (active today, or the next one when it starts later).
    assignment: TransportAssignmentRead | None
    billed_total: Decimal
    paid_total: Decimal
    balance: Decimal


class TransportStudentDetail(BaseModel):
    student_id: int
    enrollment_id: int | None
    admission_no: str
    student_name: str
    class_section_label: str | None
    academic_year_id: int
    assignments: list[TransportAssignmentRead]
    fee_lines: list[TransportFeeLineRead]
    billed_total: Decimal
    paid_total: Decimal
    balance: Decimal


# --- Reports -----------------------------------------------------------------------------------


class TransportReportRow(BaseModel):
    assignment_id: int
    student_id: int
    admission_no: str
    student_name: str
    class_section_label: str
    guardian_name: str | None
    guardian_phone: str | None
    route_title: str
    pickup_point_name: str
    stop_order: int | None
    pickup_time: time | None
    drop_time: time | None
    distance_km: Decimal | None
    vehicle_no: str | None
    driver_name: str | None
    driver_phone: str | None
    monthly_fee: Decimal | None
    start_date: date
    end_date: date | None


class TransportSummaryRow(BaseModel):
    id: int | None
    label: str
    students: int
    # group_by=route: vehicles serving it; group_by=vehicle: 1.
    vehicles: int = 0
    # Seats (group_by=route: sum of its vehicles' seats; group_by=vehicle: its seats).
    capacity: int | None = None
    monthly_fee: Decimal | None = None


class TransportSummary(BaseModel):
    academic_year_id: int
    as_of: date
    group_by: Literal["route", "pickup_point", "vehicle"]
    rows: list[TransportSummaryRow]
    total_students: int


# --- Portal ------------------------------------------------------------------------------------


class TransportPortalStop(BaseModel):
    stop_order: int
    pickup_point_name: str
    pickup_time: time | None
    drop_time: time | None
    distance_km: Decimal | None
    is_mine: bool


class TransportPortalVehicle(BaseModel):
    vehicle_no: str
    model: str | None
    driver_name: str | None
    driver_phone: str | None


class TransportPortalAssignment(BaseModel):
    route_title: str
    pickup_point_name: str
    pickup_point_address: str | None
    latitude: Decimal | None
    longitude: Decimal | None
    pickup_time: time | None
    drop_time: time | None
    distance_km: Decimal | None
    start_date: date
    end_date: date | None
    monthly_fee: Decimal | None


class TransportPortalView(BaseModel):
    student_id: int
    academic_year_id: int
    academic_year_name: str
    assignment: TransportPortalAssignment | None
    # The student's vehicle, or the route's vehicles when none is set.
    vehicles: list[TransportPortalVehicle]
    stops: list[TransportPortalStop]
