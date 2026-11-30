"""Hostel notification hook (post-commit, never raises).

``hostel_allocated`` is registered in ``communications/events.py``. The hook does nothing if the
event is ever removed; otherwise it sends (student + guardians, idempotent per
allocation) as soon as the event exists. Hostel fee lines are ordinary fees invoice lines, so
``fee_due_reminder`` already covers them.
"""

from __future__ import annotations

from functools import partial

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.communications.events import get_event
from app.modules.communications.notify import notification_hook, notify_safely
from app.modules.communications.recipients import student_recipients
from app.modules.core_students.models import Enrollment, Student
from app.modules.hostel.models import Hostel, HostelAllocation, HostelRoom
from app.workers.queue import JobQueue

ALLOCATED_EVENT = "hostel_allocated"
PORTAL_LINK = "/portal/hostel"


@notification_hook("hostel.allocated")
async def notify_allocated(
    db: AsyncSession,
    allocation_id: int,
    *,
    queue: JobQueue | None = None,
    actor_id: int | None = None,
) -> None:
    if get_event(ALLOCATED_EVENT) is None:
        return
    async with db.begin_nested():
        row = (
            await db.execute(
                select(HostelAllocation, Student, Enrollment, HostelRoom, Hostel)
                .join(Student, Student.id == HostelAllocation.student_id)
                .join(Enrollment, Enrollment.id == HostelAllocation.enrollment_id)
                .join(HostelRoom, HostelRoom.id == HostelAllocation.room_id)
                .join(Hostel, Hostel.id == HostelRoom.hostel_id)
                .where(HostelAllocation.id == allocation_id)
            )
        ).first()
        if row is None:
            return
        allocation, student, enrollment, room, hostel = row
        context = {
            "student_name": student.full_name,
            "admission_no": student.admission_no,
            "class_section": enrollment.class_section.label,
            "hostel": hostel.name,
            "room_no": room.room_no,
            "floor": room.floor or "",
            "start_date": allocation.start_date.isoformat(),
        }
        student_id = student.id
    await notify_safely(
        db,
        ALLOCATED_EVENT,
        partial(student_recipients, db, [student_id]),
        context,
        queue=queue,
        dedupe_key=f"hostel_allocation:{allocation_id}",
        link=PORTAL_LINK,
        actor_id=actor_id,
    )
