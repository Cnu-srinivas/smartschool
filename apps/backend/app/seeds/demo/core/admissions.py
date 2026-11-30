"""Online admission: the public form is open, and applications exist in every state.

Applications are created with ``admissions.service.create_staff_application`` (the same row
the public form writes, without the multipart upload/rate-limit path) and reviewed with the
service's ``approve`` / ``reject``. The service has no "draft" state, so none is seeded.
"""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.admissions import service as admissions_service
from app.modules.admissions.schemas import (
    AdmissionSettingsUpdate,
    ApplicationFields,
    ApproveRequest,
    RejectRequest,
)
from app.modules.core_staff.models import Gender
from app.modules.core_students.models import Enrollment
from app.seeds.demo.context import DemoContext
from app.seeds.demo.core._common import address, email_for, phone, superadmin_actor

# (first, last, gender, class-section, age, father, mother, outcome, note)
APPLICATIONS = [
    ("Aditi", "Bhosale", Gender.FEMALE, ("Class 1", "A"), 6, "Prakash", "Archana", "submitted",
     None),
    ("Yash", "Kamath", Gender.MALE, ("Class 3", "A"), 8, "Sandeep", "Madhu", "submitted",
     "Sibling studies in another school; asks for bus route 2"),
    ("Zara", "Merchant", Gender.FEMALE, ("Class 6", "A"), 11, "Imtiaz", "Rukhsar", "submitted",
     None),
    ("Neel", "Hegde", Gender.MALE, ("Class 1", "B"), 6, "Girish", "Vandana", "approved", None),
    ("Riya", "Sengupta", Gender.FEMALE, ("Class 4", "A"), 9, "Ashok", "Jyoti", "approved",
     "Transfer from Kolkata"),
    ("Om", "Rawat", Gender.MALE, ("Class 9", "A"), 14, "Vinod", "Seema", "rejected",
     "No seats left in Class 9 this year; waitlisted for next year"),
    ("Sana", "Mirza", Gender.FEMALE, ("Class 2", "B"), 7, "Arif", "Nazia", "rejected",
     "Incomplete documents: birth certificate missing"),
]  # fmt: skip


async def seed_admissions(db: AsyncSession, ctx: DemoContext) -> dict[str, int]:
    actor = await superadmin_actor(db, ctx)
    rng = ctx.rng
    queue = ctx.refs.get("queue")
    await admissions_service.update_settings(
        db,
        actor,
        AdmissionSettingsUpdate(
            is_open=True,
            academic_year_id=ctx.academic_year_id,
            instructions="Fill in the form and keep your reference number to check the status.",
            terms="I confirm that the information given is correct.",
            class_section_ids=sorted(ctx.class_section_ids.values()),
            max_documents=3,
        ),
    )
    counts = {"submitted": 0, "approved": 0, "rejected": 0}
    refs: dict[str, str] = {}
    for first, last, gender, cs, age, father, mother, outcome, note in APPLICATIONS:
        dob = date(ctx.today.year - age, rng.randint(1, 12), rng.randint(1, 28))
        brief = await admissions_service.create_staff_application(
            db,
            actor,
            ApplicationFields(
                class_section_id=ctx.class_section_ids[cs],
                first_name=first,
                last_name=last,
                gender=gender,
                date_of_birth=dob,
                email=email_for(first, last, "applicant"),
                current_address=address(rng),
                city="Greenfield",
                state="Karnataka",
                previous_school="Sunrise Public School" if age > 6 else None,
                note=note if outcome == "submitted" else None,
                father_name=f"{father} {last}",
                father_phone=phone(rng),
                mother_name=f"{mother} {last}",
                mother_phone=phone(rng),
                guardian_name=f"{father} {last}",
                guardian_relation="Father",
                guardian_phone=phone(rng),
                guardian_email=email_for("parent", father, last),
                guardian_address=address(rng),
            ),
            source="online",
        )
        await db.commit()
        refs[f"{first} {last}"] = brief.reference_no
        if outcome == "approved":
            cs_id = ctx.class_section_ids[cs]
            roll = str(len(ctx.students_by_class_section.get(cs_id, [])) + 1)
            result = await admissions_service.approve(
                db,
                actor,
                brief.id,
                ApproveRequest(
                    roll_no=roll,
                    admission_date=ctx.today - timedelta(days=3),
                    create_student_login=False,
                    create_parent_login=False,
                ),
                queue,  # type: ignore[arg-type]
            )
            enrollment = await db.get(
                Enrollment,
                await _enrollment_id(db, result.student_id, ctx.academic_year_id),
            )
            assert enrollment is not None  # noqa: S101
            ctx.students_by_class_section.setdefault(cs_id, []).append(
                (result.student_id, enrollment.id)
            )
            ctx.student_ids.append(result.student_id)
            ctx.refs.setdefault("online_admission_student_ids", []).append(result.student_id)
        elif outcome == "rejected":
            await admissions_service.reject(db, actor, brief.id, RejectRequest(reason=note or ""))
        counts[outcome] += 1
    ctx.refs["admission_references"] = refs
    return {f"applications_{k}": v for k, v in counts.items()}


async def _enrollment_id(db: AsyncSession, student_id: int, year_id: int) -> int:
    from sqlalchemy import select

    value = await db.scalar(
        select(Enrollment.id).where(
            Enrollment.student_id == student_id, Enrollment.academic_year_id == year_id
        )
    )
    assert value is not None  # noqa: S101
    return int(value)
