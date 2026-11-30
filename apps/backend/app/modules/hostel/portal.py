"""Student / parent portal: the student's (or linked child's) hostel room for the current year.

Gate: the ``hostel`` module and the panel's ``hostel_rooms`` feature (403 ``feature_disabled``),
then ownership (404). Roommates are a count only: no other student's personal data.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser, resolve_academic_year
from app.core.ownership import ensure_student_access
from app.modules.core_staff.models import Staff
from app.modules.hostel import repository as repo
from app.modules.hostel.allocations import current_allocation, enrollment_for
from app.modules.hostel.models import HostelRoomType
from app.modules.hostel.schemas import HostelPortalAllocation, HostelPortalView
from app.modules.hostel.service import reference_day
from app.modules.transport.common import ensure_portal_feature


async def portal_view(db: AsyncSession, current: CurrentUser, student_id: int) -> HostelPortalView:
    await ensure_portal_feature(db, current, "hostel_rooms", "hostel")
    await ensure_student_access(db, current, student_id)
    year = await resolve_academic_year(db, None)
    view = HostelPortalView(
        student_id=student_id,
        academic_year_id=year.id,
        academic_year_name=year.name,
        allocation=None,
    )
    enrollment = await enrollment_for(db, student_id, year.id)
    if enrollment is None:
        return view
    day = await reference_day(db, year)
    allocation = current_allocation(await repo.enrollment_allocations(db, [enrollment.id]), day)
    if allocation is None:
        return view
    room = await repo.get_room(db, allocation.room_id)
    hostel = await repo.get_hostel(db, room.hostel_id) if room else None
    if room is None or hostel is None:  # pragma: no cover - in-use checks keep them
        return view
    room_type = await db.get(HostelRoomType, room.room_type_id)
    warden = await db.get(Staff, hostel.warden_staff_id) if hostel.warden_staff_id else None
    on_day = max(day, allocation.start_date)
    view.allocation = HostelPortalAllocation(
        hostel_name=hostel.name,
        hostel_kind=hostel.kind,
        hostel_address=hostel.address,
        hostel_phone=hostel.phone,
        warden_name=warden.full_name if warden else None,
        room_no=room.room_no,
        floor=room.floor,
        room_type_name=room_type.name if room_type else "",
        bed_label=allocation.bed_label,
        beds=room.beds,
        roommates=await repo.room_mates(db, room.id, on_day, allocation.id),
        cost_per_bed=room.cost_per_bed,
        start_date=allocation.start_date,
        end_date=allocation.end_date,
    )
    return view
