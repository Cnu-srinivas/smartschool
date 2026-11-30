"""Front office: setup lookups, enquiries in every status (with follow-ups due today and
overdue), visitors, phone calls, postal dispatch/receive and complaints."""

from __future__ import annotations

from datetime import date, time, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.core_staff.models import Gender
from app.modules.front_office import enquiry_service, records_service
from app.modules.front_office import service as svc
from app.modules.front_office.models import (
    CallType,
    ComplaintStatus,
    EnquiryStatus,
    MeetingWith,
    PostalKind,
)
from app.modules.front_office.schemas import (
    FrontOfficeCheckOut,
    FrontOfficeComplaintCreate,
    FrontOfficeEnquiryConvert,
    FrontOfficeEnquiryCreate,
    FrontOfficeEnquiryUpdate,
    FrontOfficeFollowUpCreate,
    FrontOfficeLookupCreate,
    FrontOfficeLookupKind,
    FrontOfficePhoneCallCreate,
    FrontOfficePostalCreate,
    FrontOfficeVisitorCreate,
)
from app.seeds.demo.context import DemoContext
from app.seeds.demo.extended._common import staff_actor
from app.seeds.demo.extended._people import all_staff, demo_staff_id, pupils

LOOKUPS = {
    FrontOfficeLookupKind.VISITOR_PURPOSES: [
        "Parent meeting",
        "Admission enquiry",
        "Vendor / delivery",
        "Interview",
    ],
    FrontOfficeLookupKind.COMPLAINT_TYPES: [
        "Transport",
        "Academics",
        "Facilities",
        "Fees",
        "Canteen",
    ],
    FrontOfficeLookupKind.SOURCES: ["Walk-in", "Website", "Phone", "Newspaper ad", "Social media"],
    FrontOfficeLookupKind.REFERENCES: ["Existing parent", "Staff", "Alumni", "Friend"],
}

# (name, phone, class, status, enquiry offset, next follow-up offset, follow-ups)
ENQUIRIES: list[tuple[str, str, str, EnquiryStatus, int, int | None, int]] = [
    ("Rohit Malhotra", "+91 98200 31001", "Class 1", EnquiryStatus.ACTIVE, -6, 0, 1),  # due today
    ("Sneha Kulkarni", "+91 98200 31002", "Class 5", EnquiryStatus.ACTIVE, -12, -3, 1),  # overdue
    ("Faisal Qureshi", "+91 98200 31003", "Class 9", EnquiryStatus.ACTIVE, -20, -8, 2),  # overdue
    ("Priya Menon", "+91 98200 31004", "Class 2", EnquiryStatus.ACTIVE, -2, 4, 0),  # upcoming
    ("Gaurav Arora", "+91 98200 31005", "Class 6", EnquiryStatus.PASSIVE, -30, 10, 1),
    ("Meenakshi Iyer", "+91 98200 31006", "Class 1", EnquiryStatus.WON, -25, None, 2),  # converted
    ("Harjeet Sandhu", "+91 98200 31007", "Class 3", EnquiryStatus.WON, -40, None, 1),
    ("Kavita Rao", "+91 98200 31008", "Class 7", EnquiryStatus.LOST, -35, None, 2),
    ("Deepak Chauhan", "+91 98200 31009", "Class 4", EnquiryStatus.DEAD, -60, None, 1),
    ("Anita Bhatt", "+91 98200 31010", "Class 8", EnquiryStatus.ACTIVE, -1, 0, 0),  # due today
]


async def seed_front_office(db: AsyncSession, ctx: DemoContext) -> dict[str, int]:
    actor = await staff_actor(db, ctx, "Receptionist")
    today = ctx.today
    lookups: dict[FrontOfficeLookupKind, list[int]] = {}
    for kind, names in LOOKUPS.items():
        lookups[kind] = [
            (await svc.create_lookup(db, actor, kind, FrontOfficeLookupCreate(name=n))).id
            for n in names
        ]
    staff = await all_staff(db, ctx)
    reception_staff = demo_staff_id(ctx, "demo.receptionist") or (staff[0].id if staff else None)
    counts = dict.fromkeys(
        ("enquiries", "follow_ups", "converted", "visitors", "calls", "postal", "complaints"), 0
    )

    for i, (name, phone, cls, status, off, next_off, follow_ups) in enumerate(ENQUIRIES):
        enquiry_date = today + timedelta(days=off)
        row = await enquiry_service.create_enquiry(
            db,
            actor,
            FrontOfficeEnquiryCreate(
                name=name,
                phone=phone,
                email=f"{name.split()[0].lower()}@family.example",
                address="Greenfield",
                description=f"Admission enquiry for {cls}",
                enquiry_date=enquiry_date,
                next_follow_up_date=enquiry_date + timedelta(days=2),
                class_id=ctx.class_ids.get(cls),
                source_id=lookups[FrontOfficeLookupKind.SOURCES][i % 5],
                reference_id=lookups[FrontOfficeLookupKind.REFERENCES][i % 4],
                assigned_staff_id=reception_staff,
                no_of_children=1 + (i % 3 == 0),
            ),
        )
        counts["enquiries"] += 1
        # Follow-ups between the enquiry date and today; the last one sets the next date.
        for k in range(follow_ups):
            fu_day = min(today, enquiry_date + timedelta(days=1 + k * 3))
            last = k == follow_ups - 1
            final_status = (
                status
                if last
                and status in (EnquiryStatus.LOST, EnquiryStatus.DEAD, EnquiryStatus.PASSIVE)
                else None
            )
            next_day = today + timedelta(days=next_off) if (last and next_off is not None) else None
            await enquiry_service.add_follow_up(
                db,
                actor,
                row.id,
                FrontOfficeFollowUpCreate(
                    follow_up_date=fu_day,
                    next_follow_up_date=next_day if next_day and next_day >= fu_day else None,
                    response=(
                        "Called parent; shared the fee structure.",
                        "Parent visited campus.",
                        "Parent will decide after the results.",
                    )[k % 3],
                    status=final_status,
                ),
            )
            counts["follow_ups"] += 1
        if follow_ups == 0 and next_off is not None:
            await enquiry_service.update_enquiry(
                db,
                actor,
                row.id,
                FrontOfficeEnquiryUpdate(next_follow_up_date=today + timedelta(days=next_off)),
            )
        if next_off is not None and next_off < 0 and follow_ups:
            # Overdue: force the next follow-up date into the past (the follow-up form only
            # takes dates on/after the follow-up itself).
            await enquiry_service.update_enquiry(
                db,
                actor,
                row.id,
                FrontOfficeEnquiryUpdate(next_follow_up_date=today + timedelta(days=next_off)),
            )
        if status is EnquiryStatus.WON:
            cs_id = ctx.class_section_ids.get((cls, "A"))
            if cs_id:
                first, last_name = name.split(" ", 1)
                await enquiry_service.convert(
                    db,
                    actor,
                    row.id,
                    FrontOfficeEnquiryConvert(
                        class_section_id=cs_id,
                        first_name=f"{first} Jr",
                        last_name=last_name,
                        gender=Gender.FEMALE if i % 2 else Gender.MALE,
                        date_of_birth=date(today.year - 6 - (i % 5), 4, 12),
                        father_name=name,
                        father_phone=phone,
                        guardian_phone=phone,
                    ),
                )
                counts["converted"] += 1
            else:
                await enquiry_service.update_enquiry(
                    db, actor, row.id, FrontOfficeEnquiryUpdate(status=status)
                )

    # --- Visitors: today some still inside, past ones checked out ---------------------------
    rows = await pupils(db, ctx)
    purposes = lookups[FrontOfficeLookupKind.VISITOR_PURPOSES]
    visitors = [
        ("Mr. Sanjay Gupta", 0, time(9, 15), None, MeetingWith.STAFF, 0),
        ("Mrs. Lata Joshi", 0, time(10, 5), None, MeetingWith.STUDENT, 0),
        ("Courier - BlueDart", 2, time(11, 30), time(11, 40), MeetingWith.OTHER, 0),
        ("Ms. Rhea Kapoor", 3, time(10, 0), time(11, 15), MeetingWith.STAFF, -1),
        ("Mr. Arvind Das", 0, time(15, 0), time(15, 45), MeetingWith.STAFF, -2),
        ("Mr. & Mrs. Shah", 1, time(12, 0), time(12, 50), MeetingWith.OTHER, -3),
    ]
    for n, (name, purpose, t_in, t_out, meet, off) in enumerate(visitors):
        visit = await records_service.create_visitor(
            db,
            actor,
            FrontOfficeVisitorCreate(
                purpose_id=purposes[purpose],
                name=name,
                phone=f"+91 98300 4{n:04d}",
                id_proof="Driving licence" if n % 2 else "Aadhaar card",
                number_of_persons=2 if "&" in name else 1,
                visit_date=today + timedelta(days=off),
                check_in_time=t_in,
                meeting_with=meet,
                staff_id=staff[n % len(staff)].id if meet is MeetingWith.STAFF and staff else None,
                student_id=rows[n].student_id if meet is MeetingWith.STUDENT and rows else None,
            ),
        )
        if t_out is not None:
            await records_service.check_out_visitor(
                db, actor, visit.id, FrontOfficeCheckOut(check_out_time=t_out)
            )
        counts["visitors"] += 1

    calls = [
        (CallType.INCOMING, "Parent of Class 3 student", 0, 1, "Asked about the bus timing"),
        (CallType.OUTGOING, "Mr. Kulkarni", -1, None, "Reminded about pending documents"),
        (CallType.INCOMING, "Electricity board", -2, None, "Scheduled maintenance on Saturday"),
        (CallType.OUTGOING, "Book supplier", -4, 3, "Follow up on the library order"),
        (CallType.INCOMING, "Prospective parent", -5, 0, "Admission process for Class 1"),
    ]
    for n, (kind, name, off, follow, desc) in enumerate(calls):
        await records_service.create_call(
            db,
            actor,
            FrontOfficePhoneCallCreate(
                call_type=kind,
                name=name,
                phone=f"+91 98400 5{n:04d}",
                call_date=today + timedelta(days=off),
                follow_up_date=today + timedelta(days=off + follow) if follow is not None else None,
                duration_minutes=3 + n * 2,
                description=desc,
            ),
        )
        counts["calls"] += 1

    postal = [
        (
            PostalKind.DISPATCH,
            "District Education Office",
            "Green Valley Public School",
            -3,
            "DEO/2026/114",
        ),
        (
            PostalKind.DISPATCH,
            "CBSE Regional Office",
            "Green Valley Public School",
            -9,
            "CBSE/RO/88",
        ),
        (
            PostalKind.RECEIVE,
            "Green Valley Public School",
            "State Sports Council",
            -1,
            "SSC/INV/203",
        ),
        (PostalKind.RECEIVE, "Principal", "Oxford University Press", -6, "OUP/CAT/2026"),
    ]
    for kind, to_title, from_title, off, ref in postal:
        await records_service.create_postal(
            db,
            actor,
            kind,
            FrontOfficePostalCreate(
                reference_no=ref,
                to_title=to_title,
                from_title=from_title,
                address="New Delhi",
                postal_date=today + timedelta(days=off),
            ),
        )
        counts["postal"] += 1

    types = lookups[FrontOfficeLookupKind.COMPLAINT_TYPES]
    complaints = [
        (
            "Mrs. Neha Sharma",
            0,
            ComplaintStatus.OPEN,
            -1,
            "School bus arrived 20 minutes late twice this week.",
            None,
        ),
        (
            "Mr. Vikram Rao",
            2,
            ComplaintStatus.IN_PROGRESS,
            -4,
            "Water cooler on the 2nd floor is not working.",
            "Plumber called; part ordered.",
        ),
        (
            "Mrs. Asha Pillai",
            1,
            ComplaintStatus.RESOLVED,
            -12,
            "Homework load too high for Class 5 over the weekend.",
            "Discussed with class teacher; weekend homework capped.",
        ),
        (
            "Mr. Imtiaz Khan",
            4,
            ComplaintStatus.CLOSED,
            -20,
            "Canteen food quality.",
            "Vendor changed.",
        ),
        (
            "Anonymous parent",
            3,
            ComplaintStatus.OPEN,
            0,
            "Fee receipt not received by email.",
            None,
        ),
    ]
    for n, (name, type_idx, status, off, desc, action) in enumerate(complaints):
        complaint_day = today + timedelta(days=off)
        await records_service.create_complaint(
            db,
            actor,
            FrontOfficeComplaintCreate(
                complaint_type_id=types[type_idx],
                source_id=lookups[FrontOfficeLookupKind.SOURCES][n % 3],
                complainant_name=name,
                phone=f"+91 98500 6{n:04d}",
                complaint_date=complaint_day,
                description=desc,
                assigned_staff_id=staff[n % len(staff)].id if staff else None,
                action_taken=action,
                status=status,
                resolved_on=min(today, complaint_day + timedelta(days=3))
                if status in (ComplaintStatus.RESOLVED, ComplaintStatus.CLOSED)
                else None,
            ),
        )
        counts["complaints"] += 1
    await db.commit()
    return {"lookups": sum(len(v) for v in lookups.values()), **counts}
