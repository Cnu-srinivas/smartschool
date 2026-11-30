"""Core + extended demo seeders on the test database, with key invariants per area.

One test seeds everything inside the rolled-back ``db`` transaction (about 30 s) and then
checks each area through the modules' own read/portal services.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser, effective_permissions
from app.core.pagination import PageParams
from app.core.storage import LocalStorage
from app.modules.academic_years.models import AcademicYear
from app.modules.attendance.models import AttendanceHoliday
from app.modules.calendar.models import CalendarAnnualEntryHoliday
from app.modules.certificates.models import CertificateIssue
from app.modules.chat import service as chat_service
from app.modules.cms import site_service
from app.modules.downloads.models import DownloadShare
from app.modules.fees.models import FeeInvoice, FeeInvoiceLine
from app.modules.front_office.models import EnquiryStatus, FrontOfficeEnquiry
from app.modules.hostel import service as hostel_service
from app.modules.hostel.models import HostelAllocation, HostelAllocationStatus
from app.modules.inventory import masters
from app.modules.inventory.models import InventoryIssue, InventoryIssueStatus, InventoryItem
from app.modules.library import portal as library_portal
from app.modules.library.models import (
    LibraryBookCopy,
    LibraryCopyStatus,
    LibraryFine,
    LibraryFineStatus,
)
from app.modules.online_exams import attempt_service
from app.modules.online_exams.schemas import PortalOnlineExamState
from app.modules.transport import portal as transport_portal
from app.modules.transport.models import TransportAssignment, TransportFeeLine
from app.modules.users.models import User
from app.seeds.demo import new_context, run_seeders
from app.seeds.demo.context import DemoContext
from app.seeds.demo.core import SEEDERS as CORE_SEEDERS
from app.seeds.demo.extended import SEEDERS as EXTENDED_SEEDERS
from app.seeds.superadmin import seed_superadmin


async def _login(db: AsyncSession, ctx: DemoContext, username: str) -> CurrentUser:
    user = await db.get(User, ctx.user(username).user_id)
    assert user is not None
    return CurrentUser(user=user, permissions=effective_permissions(user))


async def test_extended_demo_data(db: AsyncSession, storage_dir) -> None:
    await seed_superadmin(db)
    await db.commit()
    ctx = new_context(date.today())
    ctx.refs["storage"] = LocalStorage(storage_dir)
    results = await run_seeders(db, ctx, CORE_SEEDERS, log=lambda _m: None)
    results += await run_seeders(db, ctx, EXTENDED_SEEDERS, log=lambda _m: None)
    counts = {r.name: r.counts for r in results}
    assert set(counts) >= {s.__name__ for s in EXTENDED_SEEDERS}

    student = await _login(db, ctx, "demo.student")
    parent = await _login(db, ctx, "demo.parent")
    sid = ctx.user("demo.student").student_id
    assert sid is not None

    await _transport(db, ctx)
    await _hostel(db, ctx)
    await _library(db, student, sid)
    await _inventory(db)
    await _online_exams(db, student, sid)
    await _chat(db, parent)
    await _cms(db)
    await _other_areas(db, ctx, counts)


async def _transport(db: AsyncSession, ctx: DemoContext) -> None:
    transport_sid = ctx.refs["student.transport"]
    lines = (
        await db.execute(
            select(FeeInvoiceLine.id, FeeInvoice.student_id)
            .join(TransportFeeLine, TransportFeeLine.fee_invoice_line_id == FeeInvoiceLine.id)
            .join(FeeInvoice, FeeInvoice.id == FeeInvoiceLine.invoice_id)
            .where(TransportFeeLine.student_id == transport_sid)
        )
    ).all()
    assert lines
    assert all(s == transport_sid for _, s in lines)
    # One student changed pickup point mid-year: a closed row plus an open one.
    changed = ctx.refs["transport.changed_student"]
    rows = (
        await db.scalars(
            select(TransportAssignment).where(TransportAssignment.student_id == changed)
        )
    ).all()
    assert len(rows) == 2
    assert sum(r.end_date is None for r in rows) == 1
    # The van is at capacity.
    full = await db.scalar(
        select(func.count())
        .select_from(TransportAssignment)
        .where(
            TransportAssignment.vehicle_id == ctx.refs["transport.full_vehicle_id"],
            TransportAssignment.end_date.is_(None),
        )
    )
    assert full == 5
    # The transport student sees the route on the portal.
    login = await _login(db, ctx, "demo.student.transport")
    view = await transport_portal.portal_view(db, login, transport_sid)
    assert view.assignment is not None


async def _hostel(db: AsyncSession, ctx: DemoContext) -> None:
    year = await db.get(AcademicYear, ctx.academic_year_id)
    assert year is not None
    room = await hostel_service.get_room(db, ctx.refs["hostel.full_room_id"], year)
    assert room.available == 0
    assert room.occupied == room.beds
    vacated = await db.scalar(
        select(func.count())
        .select_from(HostelAllocation)
        .where(HostelAllocation.status == HostelAllocationStatus.VACATED)
    )
    assert vacated == 1
    assert await db.scalar(
        select(HostelAllocation.id).where(
            HostelAllocation.student_id == ctx.refs["student.transport"],
            HostelAllocation.end_date.is_(None),
        )
    )


async def _library(db: AsyncSession, student: CurrentUser, sid: int) -> None:
    summary = await library_portal.summary(db, student, sid)
    assert summary.is_member
    assert summary.overdue_loans >= 1
    assert summary.open_loans >= 2
    statuses = set((await db.scalars(select(LibraryFine.status))).all())
    assert {LibraryFineStatus.PAID, LibraryFineStatus.WAIVED} <= statuses
    lost = await db.scalar(
        select(func.count())
        .select_from(LibraryBookCopy)
        .where(LibraryBookCopy.status == LibraryCopyStatus.LOST)
    )
    assert lost == 1


async def _inventory(db: AsyncSession) -> None:
    ids = (await db.scalars(select(InventoryItem.id))).all()
    low = [i for i in ids if (await masters.item_read(db, i)).low_stock]
    assert len(low) >= 4
    statuses = (await db.scalars(select(InventoryIssue.status))).all()
    assert InventoryIssueStatus.CANCELLED in statuses
    assert await db.scalar(
        select(func.count())
        .select_from(InventoryIssue)
        .where(
            InventoryIssue.returned_quantity > 0,
            InventoryIssue.returned_quantity < InventoryIssue.quantity,
        )
    )


async def _online_exams(db: AsyncSession, student: CurrentUser, sid: int) -> None:
    page = await attempt_service.portal_list(db, student, sid, PageParams(size=50))
    states = {e.title: e.state for e in page.items}
    assert states["Weekly Science quiz (open now)"] is PortalOnlineExamState.OPEN
    assert states["Half-yearly English (online)"] is PortalOnlineExamState.UPCOMING
    assert states["Unit Test 1 - Mathematics (online)"] is PortalOnlineExamState.COMPLETED


async def _chat(db: AsyncSession, parent: CurrentUser) -> None:
    unread = await chat_service.unread_count(db, parent)
    assert unread.total > 0


async def _cms(db: AsyncSession) -> None:
    assert await site_service.is_site_live(db)
    home = await site_service.public_home(db)
    titles = {n.title for n in home.news}
    assert "Students win the inter-school science fair" in titles
    assert not titles & {
        "Winter vacation schedule announced",  # scheduled
        "Summer camp registrations (closed)",  # expired
        "Draft: PTA meeting minutes",  # draft
    }
    assert home.banners
    assert home.page is not None


async def _other_areas(db: AsyncSession, ctx: DemoContext, counts: dict) -> None:
    statuses = set((await db.scalars(select(FrontOfficeEnquiry.status))).all())
    assert statuses >= {EnquiryStatus.ACTIVE, EnquiryStatus.WON, EnquiryStatus.LOST,
                        EnquiryStatus.DEAD}  # fmt: skip
    # Annual-calendar holidays became attendance holidays.
    owned = await db.scalar(select(func.count()).select_from(CalendarAnnualEntryHoliday))
    assert owned
    assert owned > 0
    assert await db.scalar(select(func.count()).select_from(AttendanceHoliday)) >= owned
    serials = (await db.scalars(select(CertificateIssue.serial_no))).all()
    assert len(serials) == counts["seed_certificates"]["certificates_issued"]
    expired = await db.scalar(
        select(func.count()).select_from(DownloadShare).where(DownloadShare.valid_until < ctx.today)
    )
    assert expired == 1
    assert counts["seed_homework"]["graded"] > 0
    assert counts["seed_homework"]["missing"] > 0
    assert counts["seed_custom_fields"]["profile_requests_pending"] == 1
    assert counts["seed_teacher_ratings"]["hidden"] == 1
