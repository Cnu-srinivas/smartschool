"""Custom fields (3 student + 1 staff) with values, system-field toggles, profile-update
settings and requests (one approved from demo.parent, one pending from demo.student)."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.ownership import guardian_student_ids
from app.modules.custom_fields import profile_service
from app.modules.custom_fields import service as svc
from app.modules.custom_fields.models import CustomFieldEntity, CustomFieldType
from app.modules.custom_fields.schemas import (
    CustomFieldCreate,
    CustomFieldRules,
    CustomFieldSystemFieldChange,
    CustomFieldSystemFieldsUpdate,
    ProfileUpdatePortalEdit,
    ProfileUpdateReview,
    ProfileUpdateSettingsUpdate,
)
from app.modules.hr import staff_service
from app.modules.hr.schemas import StaffUpdate
from app.modules.students import service as students_service
from app.modules.students.schemas import StudentUpdate
from app.seeds.demo.context import DemoContext
from app.seeds.demo.extended._common import (
    actor_for,
    admin_actor,
    current_year,
    has_user,
    student_login,
)
from app.seeds.demo.extended._people import all_staff, demo_student_id, pupils

SIZES = ["XS", "S", "M", "L", "XL"]


async def _parent_child(db: AsyncSession, ctx: DemoContext, preferred: int) -> int:
    """demo.parent's child: demo.student when linked, else the first linked child."""
    guardian_id = ctx.user("demo.parent").guardian_id
    if guardian_id is None:
        return preferred
    children = await guardian_student_ids(db, guardian_id)
    return preferred if preferred in children or not children else children[0]


async def seed_custom_fields(db: AsyncSession, ctx: DemoContext) -> dict[str, int]:
    actor = await admin_actor(db, ctx)
    year = await current_year(db, ctx)
    defs = [
        CustomFieldCreate(
            entity=CustomFieldEntity.STUDENT,
            key="aadhaar_no",
            label="Aadhaar No",
            field_type=CustomFieldType.TEXT,
            validation=CustomFieldRules(pattern=r"^[0-9]{12}$"),
            help_text="12 digits, no spaces",
            visible_on_table=True,
            sort_order=1,
        ),
        CustomFieldCreate(
            entity=CustomFieldEntity.STUDENT,
            key="bus_pass",
            label="Bus Pass",
            field_type=CustomFieldType.CHECKBOX,
            sort_order=2,
            visible_on_portal=True,
        ),
        CustomFieldCreate(
            entity=CustomFieldEntity.STUDENT,
            key="t_shirt_size",
            label="T-shirt Size",
            field_type=CustomFieldType.SELECT,
            options=SIZES,
            visible_on_portal=True,
            sort_order=3,
        ),
        CustomFieldCreate(
            entity=CustomFieldEntity.STAFF,
            key="pan_number",
            label="PAN Number",
            field_type=CustomFieldType.TEXT,
            validation=CustomFieldRules(pattern=r"^[A-Z]{5}[0-9]{4}[A-Z]$"),
            visible_on_table=True,
        ),
    ]
    for d in defs:
        await svc.create_definition(db, actor, d)

    rows = await pupils(db, ctx)
    transport = ctx.refs.get("student.transport")
    demo_sid = demo_student_id(ctx)
    targets = [p.student_id for p in rows if p.student_id in (demo_sid, transport)]
    targets += [p.student_id for p in rows[::9] if p.student_id not in targets][:12]
    student_values = 0
    for n, sid in enumerate(targets):
        values: dict[str, object] = {"t_shirt_size": SIZES[(n + 2) % 5]}
        if n % 3 != 2:  # some students without an Aadhaar number on file
            values["aadhaar_no"] = f"{400000000000 + sid * 7919 % 99999999:012d}"
        if sid == transport or n % 4 == 0:
            values["bus_pass"] = True
        await students_service.update_student(
            db, actor, sid, year, StudentUpdate(custom_fields=values)
        )
        student_values += 1
    staff_values = 0
    for n, staff in enumerate((await all_staff(db, ctx))[:6]):
        await staff_service.update_staff(
            db, actor, staff.id, StaffUpdate(custom_fields={"pan_number": f"ABCDE{1234 + n}F"})
        )
        staff_values += 1

    await svc.update_system_fields(
        db,
        actor,
        CustomFieldEntity.STUDENT,
        CustomFieldSystemFieldsUpdate(
            fields=[
                CustomFieldSystemFieldChange(key="caste", is_enabled=False),
                CustomFieldSystemFieldChange(key="local_id_no", is_enabled=False),
                CustomFieldSystemFieldChange(key="bank_details", is_enabled=False),
                CustomFieldSystemFieldChange(key="blood_group", is_enabled=True, is_required=False),
            ]
        ),
    )

    await svc.update_profile_settings(
        db,
        actor,
        ProfileUpdateSettingsUpdate(
            student_enabled=True,
            parent_enabled=True,
            requires_approval=True,
            student_fields=["mobile_no", "email", "current_address", "custom:t_shirt_size"],
            parent_fields=[
                "guardian_phone",
                "guardian_email",
                "guardian_occupation",
                "current_address",
            ],
        ),
    )
    requests = {"approved": 0, "pending": 0}
    if demo_sid and has_user(ctx, "demo.parent"):
        parent = await actor_for(db, ctx.user("demo.parent").user_id)
        child = await _parent_child(db, ctx, demo_sid)
        result = await profile_service.portal_submit(
            db,
            parent,
            child,
            year,
            ProfileUpdatePortalEdit(fields={"guardian_occupation": "Senior architect"}),
        )
        if result.request is not None:
            await profile_service.approve_request(
                db, actor, result.request.id, year, ProfileUpdateReview(note="Verified by phone.")
            )
            requests["approved"] += 1
    if demo_sid:
        login = await student_login(db, demo_sid)
        if login is not None:
            result = await profile_service.portal_submit(
                db,
                login,
                demo_sid,
                year,
                ProfileUpdatePortalEdit(
                    fields={"mobile_no": "+91 99000 12345", "custom:t_shirt_size": "L"}
                ),
            )
            if result.request is not None:
                requests["pending"] += 1
    await db.commit()
    return {
        "custom_fields": len(defs),
        "students_with_values": student_values,
        "staff_with_values": staff_values,
        "system_field_toggles": 4,
        "profile_requests_approved": requests["approved"],
        "profile_requests_pending": requests["pending"],
    }
