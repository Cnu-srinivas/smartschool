"""Core demo seeders: run them on the test database and check the key invariants.

Run: ``TEST_DATABASE_URL=postgresql+asyncpg://smartschool:smartschool_dev@localhost:55439/test_demo_core
uv run pytest tests/seeds/test_demo_core.py``. The seeding happens inside the rolled-back
``db`` transaction of one test (about 30-40 s); the guard tests are instant.
"""

from __future__ import annotations

from datetime import date, time
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, PermissionDenied, Unauthorized
from app.core.rate_limit import RateLimiter
from app.core.storage import LocalStorage
from app.modules.academic_years.models import AcademicYear
from app.modules.academics import service as academics_service
from app.modules.academics.models import TimetableEntry
from app.modules.academics.schemas import TimetableEntryInput, TimetableSave
from app.modules.attendance import reports as attendance_reports
from app.modules.auth import service as auth_service
from app.modules.core_students.models import Enrollment
from app.modules.exams import results_service
from app.modules.fees import billing
from app.modules.fees.models import (
    FeeInvoiceLine,
    FeePayment,
    FeePaymentAllocation,
    PaymentStatus,
)
from app.modules.hr.models import Payslip, PayslipStatus
from app.modules.users.models import User
from app.seeds.demo import (
    DemoRefused,
    check_can_seed,
    ensure_not_production,
    new_context,
    run_seeders,
)
from app.seeds.demo.context import DEMO_PASSWORD, DemoContext
from app.seeds.demo.core import SEEDERS
from app.seeds.demo.core._common import superadmin_actor
from app.seeds.superadmin import seed_superadmin

EXPECTED_ROLES = {
    "demo.admin": "Admin",
    "demo.principal": "Admin",
    "demo.teacher": "Teacher",
    "demo.teacher2": "Teacher",
    "demo.accountant": "Accountant",
    "demo.librarian": "Librarian",
    "demo.receptionist": "Receptionist",
    "demo.limited": "Exam Coordinator",
    "demo.newhire": "Teacher",
    "demo.disabled": "Teacher",
}
REFUSED = {"demo.disabled", "demo.student.disabled"}


async def _login(db: AsyncSession, username: str) -> auth_service.AuthResult:
    client = auth_service.ClientInfo(ip="203.0.113.7", user_agent="pytest")
    return await auth_service.login(db, RateLimiter(None), username, DEMO_PASSWORD, client)


async def _seed(db: AsyncSession, storage_dir: object) -> DemoContext:
    await seed_superadmin(db)
    await db.commit()
    ctx = new_context()
    ctx.refs["storage"] = LocalStorage(storage_dir)  # type: ignore[arg-type]
    results = await run_seeders(db, ctx, SEEDERS, log=lambda _m: None)
    assert [r.name for r in results] == [s.__name__ for s in SEEDERS]
    return ctx


async def test_core_demo_data(db: AsyncSession, storage_dir: object) -> None:
    ctx = await _seed(db, storage_dir)
    year = await db.get(AcademicYear, ctx.academic_year_id)
    assert year is not None

    # --- Logins: roles, authentication, refusals ----------------------------------------------
    users = {u.username: u for u in ctx.users}
    for username, role in EXPECTED_ROLES.items():
        assert users[username].role == role
    for name in ("demo.student", "demo.student.fees", "demo.student.weak", "demo.parent"):
        assert name in users
    for username in users:
        if username in REFUSED:
            with pytest.raises(PermissionDenied) as exc:
                await _login(db, username)
            assert exc.value.code == "account_disabled"
            continue
        result = await _login(db, username)
        assert result.user.username == username
    with pytest.raises(Unauthorized):
        await _login(db, "demo.nobody")
    newhire = await db.scalar(select(User).where(User.username == "demo.newhire"))
    assert newhire is not None
    assert newhire.must_change_password
    limited = await db.scalar(select(User).where(User.username == "demo.limited"))
    assert limited is not None
    assert limited.role is not None
    keys = limited.role.permission_keys
    assert "exam:view" in keys
    assert "student:add" not in keys
    assert "collect_fees:view" not in keys

    # --- Families and enrollments ------------------------------------------------------------
    parent = await db.get(User, users["demo.parent"].user_id)
    assert parent is not None
    me = await auth_service.build_me(db, parent)
    assert len(me.children) == 2
    assert len({c.class_section_label for c in me.children}) == 2
    duplicates = await db.scalar(
        select(func.count()).select_from(
            select(Enrollment.student_id, Enrollment.academic_year_id)
            .group_by(Enrollment.student_id, Enrollment.academic_year_id)
            .having(func.count() > 1)
            .subquery()
        )
    )
    assert duplicates == 0
    promoted = (
        (await db.execute(select(Enrollment).where(Enrollment.student_id == ctx.refs["student"])))
        .scalars()
        .all()
    )
    assert {e.academic_year_id for e in promoted} == {
        ctx.academic_year_id,
        ctx.previous_academic_year_id,
    }
    assert len(ctx.refs["sibling_family_guardian_ids"]) >= 15
    assert ctx.alumni_student_ids
    assert ctx.refs["left_student_ids"]
    assert len(ctx.student_ids) >= 120

    # --- Timetable: a clash is rejected and nothing is stored --------------------------------
    teacher2 = ctx.refs["staff_keys"]["demo.teacher2"]
    busy = await db.scalar(
        select(TimetableEntry).where(
            TimetableEntry.staff_id == teacher2,
            TimetableEntry.academic_year_id == year.id,
        )
    )
    assert busy is not None
    one_a = ctx.class_section_ids[("Class 1", "A")]
    before = await db.scalar(select(func.count()).where(TimetableEntry.class_section_id == one_a))
    actor = await superadmin_actor(db, ctx)
    clash = TimetableSave(
        entries=[
            TimetableEntryInput(day_of_week=busy.day_of_week, start_time=busy.start_time,
                                end_time=busy.end_time, subject_id=ctx.subject_ids["Mathematics"],
                                staff_id=teacher2, room="Room 1A")
        ]
    )  # fmt: skip
    with pytest.raises(Conflict) as conflict:
        await academics_service.save_class_timetable(db, actor, year, one_a, clash)
    assert conflict.value.code == "timetable_conflict"
    await db.rollback()  # expires every loaded object
    year = await db.get(AcademicYear, ctx.academic_year_id, populate_existing=True)
    assert year is not None
    after = await db.scalar(select(func.count()).where(TimetableEntry.class_section_id == one_a))
    assert after == before
    assert before > 0

    # --- Attendance: the weak student is around 60% ----------------------------------------
    days = sorted(ctx.refs["attendance_days"])
    five_a = ctx.class_section_ids[("Class 5", "A")]
    report = await attendance_reports.student_summary(
        db, year, five_a, date.fromisoformat(days[0]), date.fromisoformat(days[-1]), None
    )
    by_student = {r.student_id: r for r in report.rows}
    weak = by_student[ctx.refs["student.weak"]].percentage
    assert weak is not None
    assert Decimal(45) <= weak <= Decimal(75)
    others = [r.percentage for r in report.rows if r.percentage is not None]
    assert sum(others) / len(others) > Decimal(85)

    # --- Exams: weak student fails two subjects; a rank tie --------------------------------
    results = await results_service.results(db, ctx.refs["exam.Term 1"], five_a)
    rows = {r.student_id: r for r in results.rows}
    weak_row = rows[ctx.refs["student.weak"]]
    failed = {s.name for s in weak_row.subjects if s.passed is False}
    assert failed == {"Mathematics", "Science"}
    assert weak_row.status != "pass"
    tie_a, tie_b = ctx.refs["exam.tie_student_ids"]
    assert rows[tie_a].rank == rows[tie_b].rank is not None
    assert results.exam.is_published

    # --- Fees: overdue balance with a fine; reversed payment excluded ------------------------
    account = await billing.student_account(db, ctx.refs["student.fees"], year, None)
    assert account.total_balance > 0
    lines = [ln for inv in account.invoices for ln in inv.lines]
    assert any(ln.is_overdue and ln.balance > 0 for ln in lines)
    assert any(ln.kind.value == "fine" for ln in lines)
    assert any(inv.kind.value == "opening_balance" for inv in account.invoices)
    reversed_payment = await db.get(FeePayment, ctx.refs["fees.reversed_payment_id"])
    assert reversed_payment is not None
    assert reversed_payment.status is PaymentStatus.REVERSED
    paid_total = await db.scalar(select(func.sum(FeeInvoiceLine.paid_amount)))
    completed = await db.scalar(
        select(func.sum(FeePaymentAllocation.amount))
        .join(FeePayment, FeePayment.id == FeePaymentAllocation.payment_id)
        .where(FeePayment.status == PaymentStatus.COMPLETED)
    )
    assert paid_total == completed

    # --- Payroll: last month paid and posted as expenses ------------------------------------
    paid = (
        (await db.execute(select(Payslip).where(Payslip.status == PayslipStatus.PAID)))
        .scalars()
        .all()
    )
    assert paid
    assert all(p.expense_id is not None for p in paid)
    drafts = await db.scalar(select(func.count()).where(Payslip.status == PayslipStatus.DRAFT))
    assert drafts

    # --- The runner refuses to seed twice without --reset -----------------------------------
    with pytest.raises(DemoRefused):
        await check_can_seed(db, reset=False, yes=False)
    with pytest.raises(DemoRefused):
        await check_can_seed(db, reset=True, yes=False)
    assert await check_can_seed(db, reset=True, yes=True) is True


async def test_fresh_database_may_be_seeded(db: AsyncSession) -> None:
    assert await check_can_seed(db, reset=False, yes=False) is False


def test_refuses_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core import config

    class _Prod:
        is_production = True

    monkeypatch.setattr(config, "get_settings", lambda: _Prod())
    with pytest.raises(DemoRefused):
        ensure_not_production()


def test_timetable_slots_are_clash_free() -> None:
    from app.seeds.demo.core.plan import TIMETABLED
    from app.seeds.demo.core.teaching import build_timetables

    ctx = new_context()
    ctx.subject_ids = {n: i for i, n in enumerate(
        ["English", "Mathematics", "Science", "Social Studies", "Hindi", "Computer Science",
         "Physics", "Chemistry", "Biology", "Art", "Physical Education"], start=1)}  # fmt: skip
    from app.seeds.demo.core.plan import TEACHING

    keys = {k: n for n, k in enumerate(TEACHING, start=1)}
    tables = build_timetables(ctx, keys)
    seen: set[tuple[int, int, time]] = set()
    for cs in TIMETABLED:
        assert len(tables[cs]) >= 30
        for e in tables[cs]:
            if e.staff_id:
                slot = (e.staff_id, e.day_of_week, e.start_time)
                assert slot not in seen
                seen.add(slot)
