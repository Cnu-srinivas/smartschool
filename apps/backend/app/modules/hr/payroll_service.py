"""Payroll: salary structures, preview/generation of payslips, draft -> finalized -> paid,
payslip PDF and the payroll report.

Fixes legacy docs/31 §2: totals are computed on the server only (``calc.compute_payslip``),
leave without pay is deducted from approved unpaid leave, one payslip per staff/month is a
unique constraint, every transition is permission-checked and audited, and generation is
atomic per call.

Paying a payslip posts exactly one salary expense through the finance service (same
transaction; head from HR settings ``salary_expense_head_id``, default "Salaries") and links
it in ``payslips.expense_id``; reverting the payment voids that expense and clears the link.
Month working days and leave-without-pay days exclude school-wide holidays.
"""

from __future__ import annotations

import calendar
import csv
import io
import time
from collections.abc import Iterable, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal

import structlog
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.config import get_settings
from app.core.db import utcnow
from app.core.deps import CurrentUser, get_school_settings_row
from app.core.errors import Conflict, NotFound, ServiceUnavailable, ValidationFailed
from app.core.pagination import Page, PageParams, apply_sort, paginate
from app.core.pdf import render_pdf
from app.core.security import sign_value, verify_signature
from app.modules.core_staff.models import Staff
from app.modules.finance import service as finance_service
from app.modules.finance.models import Expense
from app.modules.hr import repository as repo
from app.modules.hr.calc import (
    ZERO,
    ComponentInput,
    PayslipComputation,
    compute_payslip,
    month_bounds,
    overlap,
    working_days,
)
from app.modules.hr.common import csv_safe, get_hr_settings, get_staff_or_404, school_holidays
from app.modules.hr.models import (
    LeaveRequest,
    Payslip,
    PayslipLine,
    PayslipStatus,
    SalaryComponent,
)
from app.modules.hr.schemas import (
    BulkResult,
    DepartmentTotal,
    GenerateSkip,
    PayrollGenerateRequest,
    PayrollGenerateResult,
    PayrollPreview,
    PayrollPreviewItem,
    PayrollPreviewRequest,
    PayrollReport,
    PayrollReportRow,
    PayslipDetail,
    PayslipLineRead,
    PayslipPayment,
    PayslipRead,
    SalaryComponentRead,
    SalaryStructureRead,
    SalaryStructureUpdate,
    SignedUrl,
)
from app.modules.system_config.print_templates import get_print_template

logger = structlog.get_logger(__name__)
PAYSLIP_SORTABLE = {
    "staff_name": Payslip.staff_name,
    "employee_id": Payslip.employee_id,
    "net": Payslip.net,
    "status": Payslip.status,
    "period": Payslip.year,
    "created_at": Payslip.created_at,
    "id": Payslip.id,
}
PDF_LINK_SECONDS = 300

# --- Salary structure -------------------------------------------------------------------------


async def get_structure(db: AsyncSession, staff_id: int) -> SalaryStructureRead:
    staff = await get_staff_or_404(db, staff_id)
    comps = (await repo.components_for(db, [staff.id]))[staff.id]
    return SalaryStructureRead(
        staff_id=staff.id,
        basic_salary=staff.basic_salary,
        components=[SalaryComponentRead.model_validate(c) for c in comps],
    )


async def set_structure(
    db: AsyncSession, actor: CurrentUser, staff_id: int, data: SalaryStructureUpdate
) -> SalaryStructureRead:
    staff = await get_staff_or_404(db, staff_id)
    names = [c.name.lower() for c in data.components]
    if len(set(names)) != len(names):
        raise ValidationFailed(
            "Component names must be unique", details={"components": "duplicate name"}
        )
    before = await get_structure(db, staff_id)
    if data.basic_salary is not None:
        staff.basic_salary = data.basic_salary
    await db.execute(delete(SalaryComponent).where(SalaryComponent.staff_id == staff.id))
    for order, comp in enumerate(data.components):
        db.add(SalaryComponent(staff_id=staff.id, sort_order=order, **comp.model_dump()))
    await db.flush()
    after = await get_structure(db, staff_id)
    await audit.record(
        db,
        actor,
        "update",
        "salary_structure",
        staff.id,
        audit.diff(
            before.model_dump(mode="json", exclude={"components": {"__all__": {"id"}}}),
            after.model_dump(mode="json", exclude={"components": {"__all__": {"id"}}}),
        ),
    )
    await db.commit()
    return after


# --- Computation ------------------------------------------------------------------------------


def lwp_days_in_month(
    leaves: Sequence[LeaveRequest],
    year: int,
    month: int,
    weekend_days: Sequence[int],
    holidays: Iterable[date] = (),
) -> Decimal:
    """Working days of approved unpaid leave that fall inside the month."""
    start, end = month_bounds(year, month)
    holiday_set = set(holidays)
    total = 0
    for lr in leaves:
        window = overlap(lr.start_date, lr.end_date, start, end)
        if window is not None:
            total += working_days(window[0], window[1], weekend_days, holiday_set)
    return Decimal(total)


async def _compute_for(
    db: AsyncSession, staff: Sequence[Staff], year: int, month: int
) -> dict[int, PayslipComputation]:
    settings = await get_hr_settings(db)
    start, end = month_bounds(year, month)
    holidays = await school_holidays(db, start, end)
    month_working_days = working_days(start, end, settings.weekend_days, holidays)
    ids = [s.id for s in staff]
    comps = await repo.components_for(db, ids)
    leaves: dict[int, list[LeaveRequest]] = {}
    for lr in await repo.approved_leave_in_range(db, ids, start, end, unpaid_only=True):
        leaves.setdefault(lr.staff_id, []).append(lr)
    out = {}
    for s in staff:
        out[s.id] = compute_payslip(
            basic=s.basic_salary,
            components=[ComponentInput(c.name, c.kind, c.calc_type, c.value) for c in comps[s.id]],
            working_days=month_working_days,
            lwp_days=lwp_days_in_month(
                leaves.get(s.id, []), year, month, settings.weekend_days, holidays
            ),
            tax_percent=settings.payroll_tax_percent,
        )
    return out


def _lines(calc: PayslipComputation) -> list[PayslipLineRead]:
    return [
        PayslipLineRead(
            name=ln.name, kind=ln.kind, calc_type=ln.calc_type, rate=ln.rate, amount=ln.amount
        )
        for ln in calc.lines
    ]


def _amounts(calc: PayslipComputation) -> dict[str, object]:
    return {
        "basic": calc.basic,
        "total_earnings": calc.total_earnings,
        "gross": calc.gross,
        "working_days": calc.working_days,
        "lwp_days": calc.lwp_days,
        "lwp_deduction": calc.lwp_deduction,
        "total_other_deductions": calc.total_other_deductions,
        "tax_percent": calc.tax_percent,
        "tax": calc.tax,
        "total_deductions": calc.total_deductions,
        "net": calc.net,
    }


async def _staff_for(
    db: AsyncSession, staff_ids: Sequence[int] | None, department_id: int | None
) -> list[Staff]:
    stmt = repo.staff_list_stmt(
        search=None, is_active=True, department_id=department_id, staff_ids=staff_ids
    )
    return list((await db.execute(stmt.order_by(Staff.first_name, Staff.id))).scalars())


async def preview(db: AsyncSession, data: PayrollPreviewRequest) -> PayrollPreview:
    staff = await _staff_for(db, data.staff_ids, data.department_id)
    computed = await _compute_for(db, staff, data.year, data.month)
    existing = await repo.payslips_for_period(db, data.year, data.month, [s.id for s in staff])
    items = []
    for s in staff:
        calc = computed[s.id]
        slip = existing.get(s.id)
        items.append(
            PayrollPreviewItem(
                staff_id=s.id,
                employee_id=s.employee_id,
                staff_name=s.full_name,
                department=s.department.name if s.department else None,
                designation=s.designation.name if s.designation else None,
                existing_payslip_id=slip.id if slip else None,
                existing_status=slip.status if slip else None,
                warnings=calc.warnings,
                lines=_lines(calc),
                **_amounts(calc),  # type: ignore[arg-type]
            )
        )
    return PayrollPreview(
        year=data.year,
        month=data.month,
        items=items,
        total_gross=sum((i.gross for i in items), ZERO),
        total_deductions=sum((i.total_deductions for i in items), ZERO),
        total_net=sum((i.net for i in items), ZERO),
    )


def _apply(slip: Payslip, staff: Staff, calc: PayslipComputation) -> None:
    slip.staff_name = staff.full_name
    slip.employee_id = staff.employee_id
    slip.department_id = staff.department_id
    slip.department_name = staff.department.name if staff.department else None
    slip.designation_name = staff.designation.name if staff.designation else None
    for key, value in _amounts(calc).items():
        setattr(slip, key, value)
    slip.lines = [
        PayslipLine(
            name=ln.name,
            kind=ln.kind,
            calc_type=ln.calc_type,
            rate=ln.rate,
            amount=ln.amount,
            sort_order=i,
        )
        for i, ln in enumerate(calc.lines)
    ]


async def generate(
    db: AsyncSession, actor: CurrentUser, data: PayrollGenerateRequest
) -> PayrollGenerateResult:
    wanted = list(dict.fromkeys(data.staff_ids))
    all_staff = {
        s.id: s
        for s in (
            await db.execute(repo.staff_list_stmt(search=None, is_active=None, staff_ids=wanted))
        ).scalars()
    }
    skipped: list[GenerateSkip] = []
    eligible: list[Staff] = []
    for sid in wanted:
        s = all_staff.get(sid)
        if s is None:
            skipped.append(GenerateSkip(staff_id=sid, reason="not_found"))
        elif not s.is_active:
            skipped.append(GenerateSkip(staff_id=sid, reason="staff_disabled"))
        else:
            eligible.append(s)
    computed = await _compute_for(db, eligible, data.year, data.month)
    existing = await repo.payslips_for_period(db, data.year, data.month, [s.id for s in eligible])
    created: list[int] = []
    regenerated: list[int] = []
    for s in eligible:
        calc = computed[s.id]
        if calc.net < 0:
            skipped.append(GenerateSkip(staff_id=s.id, reason="negative_net"))
            continue
        slip = existing.get(s.id)
        if slip is not None:
            if slip.status is PayslipStatus.DRAFT and data.regenerate_drafts:
                _apply(slip, s, calc)
                slip.generated_by_id = actor.id
                await db.flush()
                regenerated.append(slip.id)
            else:
                skipped.append(GenerateSkip(staff_id=s.id, reason=f"exists_{slip.status.value}"))
            continue
        slip = Payslip(
            staff_id=s.id,
            year=data.year,
            month=data.month,
            status=PayslipStatus.DRAFT,
            generated_by_id=actor.id,
        )
        _apply(slip, s, calc)
        try:
            async with db.begin_nested():
                db.add(slip)
                await db.flush()
        except IntegrityError:
            # A concurrent run created it first: the unique (staff, year, month) wins.
            skipped.append(GenerateSkip(staff_id=s.id, reason="exists_draft"))
            continue
        created.append(slip.id)
    await audit.record(
        db,
        actor,
        "generate",
        "payroll",
        f"{data.year}-{data.month:02d}",
        {
            "created": created,
            "regenerated": regenerated,
            "skipped": [x.model_dump() for x in skipped],
        },
    )
    await db.commit()
    return PayrollGenerateResult(created=created, regenerated=regenerated, skipped=skipped)


# --- Payslips ---------------------------------------------------------------------------------


async def _payslip_or_404(db: AsyncSession, payslip_id: int) -> Payslip:
    slip = await db.get(Payslip, payslip_id)
    if slip is None:
        raise NotFound("Payslip not found")
    return slip


def _detail(slip: Payslip) -> PayslipDetail:
    return PayslipDetail.model_validate(slip)


async def list_payslips(
    db: AsyncSession,
    params: PageParams,
    *,
    year: int | None,
    month: int | None,
    status: PayslipStatus | None,
    department_id: int | None,
    staff_id: int | None,
) -> Page[PayslipRead]:
    stmt = repo.payslip_list_stmt(
        year=year,
        month=month,
        status=status.value if status else None,
        department_id=department_id,
        staff_id=staff_id,
        search=params.search,
    )
    stmt = apply_sort(
        stmt,
        params.sort,
        PAYSLIP_SORTABLE,
        [Payslip.year.desc(), Payslip.month.desc(), Payslip.staff_name, Payslip.id],
    )
    rows, total = await paginate(db, stmt, params)
    return Page[PayslipRead](
        items=[PayslipRead.model_validate(r) for r in rows],
        total=total,
        page=params.page,
        size=params.size,
    )


async def get_payslip(db: AsyncSession, payslip_id: int) -> PayslipDetail:
    return _detail(await _payslip_or_404(db, payslip_id))


async def get_my_payslip(db: AsyncSession, staff_id: int, payslip_id: int) -> PayslipDetail:
    slip = await _payslip_or_404(db, payslip_id)
    if slip.staff_id != staff_id or slip.status is PayslipStatus.DRAFT:
        raise NotFound("Payslip not found")
    return _detail(slip)


async def _finalize(db: AsyncSession, actor: CurrentUser, slip: Payslip) -> None:
    slip.status = PayslipStatus.FINALIZED
    slip.finalized_at = utcnow()
    slip.finalized_by_id = actor.id
    await audit.record(db, actor, "finalize", "payslip", slip.id, {"net": slip.net})


async def finalize(db: AsyncSession, actor: CurrentUser, payslip_id: int) -> PayslipDetail:
    slip = await _payslip_or_404(db, payslip_id)
    if slip.status is not PayslipStatus.DRAFT:
        raise Conflict(
            f"Only draft payslips can be finalized (this one is {slip.status.value})",
            code="invalid_status",
        )
    await _finalize(db, actor, slip)
    await db.commit()
    return _detail(slip)


async def bulk_finalize(db: AsyncSession, actor: CurrentUser, ids: Sequence[int]) -> BulkResult:
    done: list[int] = []
    skipped: list[GenerateSkip] = []
    for pid in dict.fromkeys(ids):
        slip = await db.get(Payslip, pid)
        if slip is None:
            skipped.append(GenerateSkip(staff_id=0, reason=f"payslip_{pid}_not_found"))
        elif slip.status is not PayslipStatus.DRAFT:
            skipped.append(
                GenerateSkip(staff_id=slip.staff_id, reason=f"payslip_{pid}_{slip.status.value}")
            )
        else:
            await _finalize(db, actor, slip)
            done.append(slip.id)
    await db.commit()
    return BulkResult(done=done, skipped=skipped)


async def pay(
    db: AsyncSession, actor: CurrentUser, payslip_id: int, data: PayslipPayment
) -> PayslipDetail:
    slip = await _payslip_or_404(db, payslip_id)
    if slip.status is not PayslipStatus.FINALIZED:
        raise Conflict("Only finalized payslips can be marked as paid", code="invalid_status")
    if data.paid_on > utcnow().date():
        raise ValidationFailed(
            "The payment date cannot be in the future", details={"paid_on": "future"}
        )
    # Resolve the expense head before touching the payslip, so a bad setting changes nothing.
    head_id = await _salary_head_id(db) if slip.expense_id is None and slip.net > 0 else None
    slip.status = PayslipStatus.PAID
    slip.paid_on = data.paid_on
    slip.payment_method = data.payment_method
    slip.payment_reference = data.reference
    slip.payment_note = data.note
    slip.paid_by_id = actor.id
    if head_id is not None:
        slip.expense_id = (await _post_salary_expense(db, actor, slip, head_id)).id
    await audit.record(
        db,
        actor,
        "pay",
        "payslip",
        slip.id,
        {
            "net": slip.net,
            "paid_on": data.paid_on,
            "payment_method": data.payment_method,
            "reference": data.reference,
            "expense_id": slip.expense_id,
        },
    )
    await db.commit()
    return _detail(slip)


async def _salary_head_id(db: AsyncSession) -> int:
    configured = (await get_hr_settings(db)).salary_expense_head_id
    if configured is not None:
        if not await finance_service.expense_head_usable(db, configured):
            raise Conflict(
                "The salary expense head in HR settings is missing or inactive; "
                "choose another one first",
                code="salary_expense_head_invalid",
                details={"salary_expense_head_id": configured},
            )
        return configured
    return (
        await finance_service.ensure_expense_head(
            db, finance_service.SALARY_HEAD_NAME, "Staff salaries (posted by payroll)"
        )
    ).id


async def _post_salary_expense(
    db: AsyncSession, actor: CurrentUser, slip: Payslip, head_id: int
) -> Expense:
    period = f"{slip.year}-{slip.month:02d}"
    assert slip.paid_on is not None  # noqa: S101 - set by pay()
    method = slip.payment_method.value if slip.payment_method else ""
    return await finance_service.record_system_expense(
        db,
        actor,
        head_id=head_id,
        name=f"Salary {period}: {slip.staff_name} ({slip.employee_id})",
        amount=slip.net,
        entry_date=slip.paid_on,
        invoice_no=f"PAYSLIP-{slip.id}",
        note=(
            f"Payslip #{slip.id}, paid by {method}"
            + (f", ref. {slip.payment_reference}" if slip.payment_reference else "")
        ),
    )


async def revert(db: AsyncSession, actor: CurrentUser, payslip_id: int) -> PayslipDetail:
    """paid -> finalized (clears the payment) or finalized -> draft."""
    slip = await _payslip_or_404(db, payslip_id)
    previous = slip.status
    voided_expense_id = None
    if slip.status is PayslipStatus.PAID:
        if slip.expense_id is not None:
            voided_expense_id = slip.expense_id
            await finance_service.void_system_expense(
                db, actor, slip.expense_id, f"Payslip #{slip.id} payment reverted"
            )
            slip.expense_id = None
        slip.status = PayslipStatus.FINALIZED
        slip.paid_on = slip.payment_method = slip.payment_reference = slip.payment_note = None
        slip.paid_by_id = None
    elif slip.status is PayslipStatus.FINALIZED:
        slip.status = PayslipStatus.DRAFT
        slip.finalized_at = None
        slip.finalized_by_id = None
    else:
        raise Conflict("A draft payslip cannot be reverted", code="invalid_status")
    await audit.record(
        db,
        actor,
        "revert",
        "payslip",
        slip.id,
        {"from": previous, "to": slip.status, "voided_expense_id": voided_expense_id},
    )
    await db.commit()
    return _detail(slip)


async def delete_payslip(db: AsyncSession, actor: CurrentUser, payslip_id: int) -> None:
    slip = await _payslip_or_404(db, payslip_id)
    if slip.status is not PayslipStatus.DRAFT:
        raise Conflict("Only draft payslips can be deleted; revert it first", code="invalid_status")
    await audit.record(
        db,
        actor,
        "delete",
        "payslip",
        slip.id,
        {"staff_id": slip.staff_id, "period": f"{slip.year}-{slip.month:02d}", "net": slip.net},
    )
    await db.delete(slip)
    await db.commit()


# --- PDF --------------------------------------------------------------------------------------


async def payslip_pdf(db: AsyncSession, payslip_id: int) -> tuple[bytes, str]:
    slip = await _payslip_or_404(db, payslip_id)
    school = await get_school_settings_row(db)
    context = {
        "school": {
            "name": school.name if school else "",
            "address": school.address if school else "",
            "phone": school.phone if school else "",
            "currency": school.currency_symbol if school else "",
        },
        "slip": _detail(slip).model_dump(mode="json"),
        "period": f"{calendar.month_name[slip.month]} {slip.year}",
        "earnings": [ln for ln in slip.lines if ln.kind.value == "earning"],
        "deductions": [ln for ln in slip.lines if ln.kind.value == "deduction"],
        # System Settings -> Print Header Footer (renders nothing when not configured).
        "print_template": await get_print_template(db, "payslip"),
    }
    try:
        pdf = await render_pdf("hr/payslip.html", context)
    except OSError as exc:  # WeasyPrint without system Pango/Cairo
        logger.error("payslip_pdf_unavailable", payslip_id=slip.id, error=str(exc))
        raise ServiceUnavailable("PDF rendering is not available on this server") from exc
    filename = f"payslip-{slip.employee_id}-{slip.year}-{slip.month:02d}.pdf"
    return pdf, filename


def _pdf_value(payslip_id: int, expires: int) -> str:
    return f"payslip-pdf:{payslip_id}:{expires}"


async def pdf_link(db: AsyncSession, payslip_id: int) -> SignedUrl:
    await _payslip_or_404(db, payslip_id)
    expires = int(time.time()) + PDF_LINK_SECONDS
    settings = get_settings()
    base = f"{settings.app_base_url.rstrip('/')}{settings.api_v1_prefix}"
    signature = sign_value(_pdf_value(payslip_id, expires))
    url = f"{base}/payslips/{payslip_id}/pdf/signed?expires={expires}&signature={signature}"
    return SignedUrl(url=url, expires_at=datetime.fromtimestamp(expires, tz=UTC))


def check_pdf_signature(payslip_id: int, expires: int, signature: str) -> bool:
    return expires >= int(time.time()) and verify_signature(
        _pdf_value(payslip_id, expires), signature
    )


# --- Report -----------------------------------------------------------------------------------


async def payroll_report(
    db: AsyncSession,
    *,
    year: int,
    month: int | None,
    department_id: int | None,
    status: PayslipStatus | None,
) -> PayrollReport:
    stmt = repo.payslip_list_stmt(
        year=year,
        month=month,
        status=status.value if status else None,
        department_id=department_id,
        staff_id=None,
        search=None,
    )
    stmt = stmt.where(Payslip.status != PayslipStatus.DRAFT) if status is None else stmt
    slips = list(
        (
            await db.execute(
                stmt.order_by(Payslip.month, Payslip.department_name, Payslip.staff_name)
            )
        ).scalars()
    )
    rows = [
        PayrollReportRow(
            payslip_id=p.id,
            staff_id=p.staff_id,
            employee_id=p.employee_id,
            staff_name=p.staff_name,
            department=p.department_name,
            year=p.year,
            month=p.month,
            status=p.status,
            gross=p.gross,
            total_deductions=p.total_deductions,
            tax=p.tax,
            net=p.net,
            paid_on=p.paid_on,
            payment_method=p.payment_method,
        )
        for p in slips
    ]
    groups: dict[str | None, DepartmentTotal] = {}
    for r in rows:
        g = groups.setdefault(
            r.department,
            DepartmentTotal(
                department=r.department, count=0, gross=ZERO, total_deductions=ZERO, net=ZERO
            ),
        )
        g.count += 1
        g.gross += r.gross
        g.total_deductions += r.total_deductions
        g.net += r.net
    return PayrollReport(
        rows=rows,
        by_department=sorted(groups.values(), key=lambda g: g.department or ""),
        total_gross=sum((r.gross for r in rows), ZERO),
        total_deductions=sum((r.total_deductions for r in rows), ZERO),
        total_net=sum((r.net for r in rows), ZERO),
    )


def payroll_report_csv(report: PayrollReport) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(
        [
            "employee_id",
            "name",
            "department",
            "year",
            "month",
            "status",
            "gross",
            "total_deductions",
            "tax",
            "net",
            "paid_on",
            "payment_method",
        ]
    )
    for r in report.rows:
        writer.writerow(
            [
                csv_safe(r.employee_id),
                csv_safe(r.staff_name),
                csv_safe(r.department or ""),
                r.year,
                r.month,
                r.status.value,
                r.gross,
                r.total_deductions,
                r.tax,
                r.net,
                r.paid_on or "",
                r.payment_method.value if r.payment_method else "",
            ]
        )
    writer.writerow(
        [
            "",
            "TOTAL",
            "",
            "",
            "",
            "",
            report.total_gross,
            report.total_deductions,
            "",
            report.total_net,
            "",
            "",
        ]
    )
    return out.getvalue()
