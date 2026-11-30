"""Staff leave types/allocations/requests, ~30 working days of staff attendance, salary
structures and payroll (last month paid and posted as expenses, this month in draft)."""

from __future__ import annotations

from datetime import date, time, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.core_staff.models import Staff
from app.modules.hr import attendance_service, leave_service, payroll_service
from app.modules.hr.models import AttendanceCategory, CalcType, ComponentKind, PaymentMethod
from app.modules.hr.schemas import (
    AllocationItem,
    AllocationsSet,
    AttendanceEntry,
    AttendanceSave,
    LeaveDecision,
    LeaveRequestCreate,
    LeaveTypeCreate,
    MyLeaveRequestCreate,
    PayrollGenerateRequest,
    PayslipPayment,
    SalaryComponentInput,
    SalaryStructureUpdate,
)
from app.modules.roles.models import Role
from app.seeds.demo.context import DemoContext
from app.seeds.demo.core._common import (
    add_months,
    current_year,
    demo_actor,
    school_days,
    superadmin_actor,
    weekday_on_or_after,
    weekday_on_or_before,
)

WORKING_DAYS = 30
ROLE_ALLOCATIONS = {  # role -> {leave type: days}
    "Admin": {"Casual Leave": 12, "Sick Leave": 10, "Earned Leave": 18},
    "Teacher": {"Casual Leave": 12, "Sick Leave": 10, "Earned Leave": 10},
    "Accountant": {"Casual Leave": 12, "Sick Leave": 10, "Earned Leave": 15},
    "Librarian": {"Casual Leave": 12, "Sick Leave": 10, "Earned Leave": 15},
    "Receptionist": {"Casual Leave": 12, "Sick Leave": 10, "Earned Leave": 12},
    "Exam Coordinator": {"Casual Leave": 12, "Sick Leave": 10, "Earned Leave": 12},
}
STAFF_ALLOCATION = {"Casual Leave": 10, "Sick Leave": 8, "Earned Leave": 8}


def _components(staff: Staff) -> list[SalaryComponentInput]:
    teaching = staff.basic_salary >= Decimal(40000)
    out = [
        SalaryComponentInput(
            name="House Rent Allowance",
            kind=ComponentKind.EARNING,
            calc_type=CalcType.PERCENT_OF_BASIC,
            value=Decimal(20),
        ),
        SalaryComponentInput(
            name="Dearness Allowance",
            kind=ComponentKind.EARNING,
            calc_type=CalcType.PERCENT_OF_BASIC,
            value=Decimal(10),
        ),
        SalaryComponentInput(
            name="Conveyance",
            kind=ComponentKind.EARNING,
            calc_type=CalcType.FIXED,
            value=Decimal(1600),
        ),
        SalaryComponentInput(
            name="Provident Fund",
            kind=ComponentKind.DEDUCTION,
            calc_type=CalcType.PERCENT_OF_BASIC,
            value=Decimal(12),
        ),
        SalaryComponentInput(
            name="Professional Tax",
            kind=ComponentKind.DEDUCTION,
            calc_type=CalcType.FIXED,
            value=Decimal(200),
        ),
    ]
    if teaching:
        out.insert(
            3,
            SalaryComponentInput(
                name="Academic Allowance",
                kind=ComponentKind.EARNING,
                calc_type=CalcType.FIXED,
                value=Decimal(2500),
            ),
        )
    return out


async def seed_hr(db: AsyncSession, ctx: DemoContext) -> dict[str, int]:
    root = await superadmin_actor(db, ctx)
    principal = await demo_actor(db, ctx, "demo.principal")
    year = await current_year(db, ctx)
    rng = ctx.rng
    queue = ctx.refs.get("queue")
    keys: dict[str, int] = ctx.refs["staff_keys"]

    # Leave types and allocations.
    await leave_service.create_type(db, root, LeaveTypeCreate(name="Earned Leave", is_paid=True))
    types = {t.name: t.id for t in await leave_service.list_types(db)}
    for name, type_id in types.items():
        ctx.refs[f"leave_type.{name}"] = type_id
    roles = {r.name: r.id for r in (await db.execute(select(Role))).scalars()}
    for role, items in ROLE_ALLOCATIONS.items():
        await leave_service.set_allocations(
            db,
            root,
            year,
            AllocationsSet(
                role_id=roles[role],
                items=[
                    AllocationItem(leave_type_id=types[t], days=Decimal(d))
                    for t, d in items.items()
                ],
            ),
        )
    active = list(
        (
            await db.execute(
                select(Staff)
                .where(
                    Staff.is_active.is_(True),
                    Staff.deleted_at.is_(None),
                    Staff.employee_id.like("GV%"),
                )
                .order_by(Staff.id)
            )
        ).scalars()
    )
    with_login = {u.staff_id for u in ctx.users if u.staff_id}
    for staff in active:
        if staff.id not in with_login:
            await leave_service.set_allocations(
                db,
                root,
                year,
                AllocationsSet(
                    staff_id=staff.id,
                    items=[
                        AllocationItem(leave_type_id=types[t], days=Decimal(d))
                        for t, d in STAFF_ALLOCATION.items()
                    ],
                ),
            )

    # Approved leave inside the attendance window (shows as "On Leave"), an unpaid day last
    # month (payroll deducts it), pending/rejected requests and a self-service request.
    holidays = {date.fromisoformat(d) for d in ctx.refs.get("holidays", {})}
    days = [d for d in school_days(ctx.today, WORKING_DAYS, skip=holidays) if d >= year.start_date]
    leave_days: dict[int, set[date]] = {}
    requests = {"approved": 0, "pending": 0, "rejected": 0}

    async def request(
        key: str, type_name: str, start: date, end: date, reason: str, actor: Any = None
    ) -> int:
        if actor is not None:
            read = await leave_service.create_request(
                db,
                actor,
                queue,
                keys[key],
                year,
                MyLeaveRequestCreate(
                    leave_type_id=types[type_name], start_date=start, end_date=end, reason=reason
                ),
            )
        else:
            read = await leave_service.create_request(
                db,
                root,
                queue,
                keys[key],
                year,
                LeaveRequestCreate(
                    staff_id=keys[key],
                    leave_type_id=types[type_name],
                    start_date=start,
                    end_date=end,
                    reason=reason,
                ),
            )
        return read.id

    sick = (days[-8], days[-7])
    rid = await request("t.ritu", "Sick Leave", *sick, "Viral fever")
    await leave_service.approve(db, principal, queue, rid, LeaveDecision(note="Take care"))
    leave_days[keys["t.ritu"]] = set(sick)
    requests["approved"] += 1
    last_month = add_months(ctx.today.replace(day=1), -1)
    lwp_day = weekday_on_or_after(last_month + timedelta(days=9))
    if lwp_day >= year.start_date:
        rid = await request(
            "s.venkat", "Leave Without Pay", lwp_day, lwp_day, "Personal work (unpaid)"
        )
        await leave_service.approve(db, principal, queue, rid, LeaveDecision())
        leave_days[keys["s.venkat"]] = {lwp_day}
        requests["approved"] += 1
    casual = (days[-15], days[-15])
    rid = await request("t.harpreet", "Casual Leave", *casual, "District sports meet (escort)")
    await leave_service.approve(db, principal, queue, rid, LeaveDecision(note="Approved"))
    leave_days[keys["t.harpreet"]] = set(casual)
    requests["approved"] += 1

    teacher = await demo_actor(db, ctx, "demo.teacher")
    start = weekday_on_or_after(ctx.today + timedelta(days=8))
    await request(
        "demo.teacher",
        "Casual Leave",
        start,
        weekday_on_or_after(start + timedelta(days=1)),
        "Sister's wedding",
        actor=teacher,
    )
    requests["pending"] += 1
    start = weekday_on_or_after(ctx.today + timedelta(days=4))
    await request("demo.librarian", "Earned Leave", start, start + timedelta(days=2), "Family trip")
    requests["pending"] += 1
    teacher2 = await demo_actor(db, ctx, "demo.teacher2")
    start = weekday_on_or_after(ctx.today + timedelta(days=2))
    rid = await request(
        "demo.teacher2", "Casual Leave", start, start, "Personal work", actor=teacher2
    )
    await leave_service.reject(
        db,
        principal,
        queue,
        rid,
        LeaveDecision(note="Term 2 papers that day; please choose another date"),
    )
    requests["rejected"] += 1

    # Staff attendance.
    await attendance_service.ensure_default_types(db)
    att_types = {t.category: t.id for t in await attendance_service.list_types(db, True)}
    marked = 0
    for day in days:
        entries = []
        for staff in active:
            if staff.date_of_joining and staff.date_of_joining > day:
                continue
            if day in leave_days.get(staff.id, set()):
                category = AttendanceCategory.LEAVE
            else:
                category = rng.choices(
                    [
                        AttendanceCategory.PRESENT,
                        AttendanceCategory.LATE,
                        AttendanceCategory.ABSENT,
                        AttendanceCategory.HALF_DAY,
                    ],
                    weights=[91, 5, 2, 2],
                )[0]
            present = category in (
                AttendanceCategory.PRESENT,
                AttendanceCategory.LATE,
                AttendanceCategory.HALF_DAY,
            )
            late = category is AttendanceCategory.LATE
            entries.append(
                AttendanceEntry(
                    staff_id=staff.id,
                    attendance_type_id=att_types[category],
                    in_time=time(8, rng.randint(35, 59))
                    if present and not late
                    else (time(9, rng.randint(5, 40)) if late else None),
                    out_time=time(15, rng.randint(30, 59)) if present else None,
                    remark="Traffic" if late and rng.random() < 0.4 else None,
                )
            )
        if entries:
            await attendance_service.save(db, root, AttendanceSave(date=day, entries=entries))
            marked += len(entries)

    # Salary structures and payroll.
    for staff in active:
        await payroll_service.set_structure(
            db, root, staff.id, SalaryStructureUpdate(components=_components(staff))
        )
    ids = [s.id for s in active]
    prev_month = add_months(ctx.today.replace(day=1), -1)
    generated = await payroll_service.generate(
        db,
        root,
        PayrollGenerateRequest(year=prev_month.year, month=prev_month.month, staff_ids=ids),
    )
    await payroll_service.bulk_finalize(db, root, generated.created)
    paid_on = weekday_on_or_before(min(ctx.today, ctx.today.replace(day=1) + timedelta(days=1)))
    for slip_id in generated.created:
        await payroll_service.pay(
            db,
            root,
            slip_id,
            PayslipPayment(
                payment_method=PaymentMethod.BANK_TRANSFER,
                paid_on=paid_on,
                reference=f"SAL-{prev_month:%Y%m}-{slip_id:04d}",
            ),
        )
    teaching = [i for i in ids if i in set(ctx.teacher_ids)]
    current = await payroll_service.generate(
        db,
        root,
        PayrollGenerateRequest(year=ctx.today.year, month=ctx.today.month, staff_ids=teaching),
    )
    ctx.refs["payroll.paid_month"] = f"{prev_month:%Y-%m}"
    ctx.refs["payroll.paid_payslip_ids"] = generated.created
    ctx.refs["payroll.draft_payslip_ids"] = current.created
    return {
        "leave_types": len(types),
        **{f"staff_leave_{k}": v for k, v in requests.items()},
        "staff_attendance_days": len(days),
        "staff_attendance_records": marked,
        "salary_structures": len(active),
        "payslips_paid": len(generated.created),
        "payslips_draft": len(current.created),
    }
