"""Transport notification hook (post-commit, never raises).

``transport_assigned`` is registered in ``communications/events.py``. The hook does nothing if the
event is ever removed; otherwise it sends (student + guardians, idempotent per
assignment) as soon as the event exists. Fee reminders for transport lines need nothing here:
they are ordinary fees invoice lines, so ``fee_due_reminder`` covers them.
"""

from __future__ import annotations

from functools import partial

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.communications.events import get_event
from app.modules.communications.notify import notification_hook, notify_safely
from app.modules.communications.recipients import student_recipients
from app.modules.core_students.models import Enrollment, Student
from app.modules.transport.models import (
    TransportAssignment,
    TransportPickupPoint,
    TransportRoute,
    TransportRouteStop,
    TransportVehicle,
)
from app.workers.queue import JobQueue

ASSIGNED_EVENT = "transport_assigned"
PORTAL_LINK = "/portal/transport"


@notification_hook("transport.assigned")
async def notify_assigned(
    db: AsyncSession,
    assignment_id: int,
    *,
    queue: JobQueue | None = None,
    actor_id: int | None = None,
) -> None:
    if get_event(ASSIGNED_EVENT) is None:
        return
    async with db.begin_nested():
        row = (
            await db.execute(
                select(
                    TransportAssignment, Student, Enrollment, TransportRoute, TransportPickupPoint
                )
                .join(Student, Student.id == TransportAssignment.student_id)
                .join(Enrollment, Enrollment.id == TransportAssignment.enrollment_id)
                .join(TransportRoute, TransportRoute.id == TransportAssignment.route_id)
                .join(
                    TransportPickupPoint,
                    TransportPickupPoint.id == TransportAssignment.pickup_point_id,
                )
                .where(TransportAssignment.id == assignment_id)
            )
        ).first()
        if row is None:
            return
        assignment, student, enrollment, route, point = row
        stop = (
            await db.execute(
                select(TransportRouteStop).where(
                    TransportRouteStop.route_id == route.id,
                    TransportRouteStop.pickup_point_id == point.id,
                )
            )
        ).scalar_one_or_none()
        vehicle = (
            await db.get(TransportVehicle, assignment.vehicle_id) if assignment.vehicle_id else None
        )
        context = {
            "student_name": student.full_name,
            "admission_no": student.admission_no,
            "class_section": enrollment.class_section.label,
            "route": route.title,
            "pickup_point": point.name,
            "pickup_time": stop.pickup_time.strftime("%H:%M") if stop and stop.pickup_time else "",
            "drop_time": stop.drop_time.strftime("%H:%M") if stop and stop.drop_time else "",
            "vehicle_no": vehicle.vehicle_no if vehicle else "",
            "driver_name": (vehicle.driver_name or "") if vehicle else "",
            "driver_phone": (vehicle.driver_phone or "") if vehicle else "",
            "start_date": assignment.start_date.isoformat(),
        }
        student_id = student.id
    await notify_safely(
        db,
        ASSIGNED_EVENT,
        partial(student_recipients, db, [student_id]),
        context,
        queue=queue,
        dedupe_key=f"transport_assignment:{assignment_id}",
        link=PORTAL_LINK,
        actor_id=actor_id,
    )
