"""Fee types, groups, structures (per class, termly due dates with fine rules), discounts,
assignment to every current student, payments (full, partial, several methods, a late fine,
one reversal), offline bank slips (pending / approved / rejected), a previous-year balance
carried forward, reminder rules, and income/expense heads with three months of entries.

Bulk counter payments use ``fees.collection.record_payment`` (the function ``collect`` wraps)
so the demo does not queue hundreds of "payment received" messages; the five most recent
payments go through ``collect`` and notify as usual. Online payment intents are not seeded:
creating one needs an enabled gateway, which needs real provider credentials.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.fees import billing, calc, collection
from app.modules.fees import service as fees_service
from app.modules.fees.models import (
    DiscountKind,
    FeeInvoice,
    FeeInvoiceLine,
    InvoiceStatus,
    LineKind,
    PaymentMethod,
    PaymentSource,
    ReminderKind,
)
from app.modules.fees.schemas import (
    AllocationInput,
    ApproveOffline,
    AssignmentRequest,
    CarryForwardRequest,
    CollectPayment,
    FeeDiscountCreate,
    FeeGroupCreate,
    FeeStructureCreate,
    FeeTypeCreate,
    FixedFine,
    NoFine,
    PercentageFine,
    PerDayFine,
    PostFines,
    RejectOffline,
    ReminderRuleInput,
    ReminderRulesUpdate,
    ReversePayment,
    StructureLineInput,
)
from app.modules.finance import service as finance_service
from app.modules.finance.schemas import EntryCreate, HeadCreate
from app.seeds.demo.context import DemoContext
from app.seeds.demo.core import plan
from app.seeds.demo.core._common import (
    add_months,
    current_year,
    demo_actor,
    money,
    pdf_upload,
    previous_year,
    superadmin_actor,
    weekday_on_or_before,
)

FEE_TYPES = [
    ("Tuition Fee", "TUITION"), ("Admission Fee", "ADMISSION"), ("Exam Fee", "EXAM"),
    ("Lab Fee", "LAB"), ("Library Fee", "LIBRARY"), ("Sports Fee", "SPORTS"),
]  # fmt: skip
METHODS = [PaymentMethod.CASH] * 5 + [PaymentMethod.UPI] * 2 + [
    PaymentMethod.CHEQUE, PaymentMethod.BANK_TRANSFER, PaymentMethod.CARD
]  # fmt: skip
INCOME_HEADS = ["Donations", "Uniform & Books Sales", "Hall Rental", "Canteen Contract"]
EXPENSE_HEADS = ["Electricity", "Maintenance", "Stationery", "Internet & Phone", "Events"]


def _tuition(class_name: str) -> Decimal:
    return money(9000 + 600 * plan.class_number(class_name))


def _reference(method: PaymentMethod, rng: Any) -> str | None:
    if method is PaymentMethod.CHEQUE:
        return f"CHQ {rng.randint(100000, 999999)}"
    if method is PaymentMethod.BANK_TRANSFER:
        return f"NEFT{rng.randint(10**9, 10**10 - 1)}"
    if method is PaymentMethod.UPI:
        return f"UPI{rng.randint(10**11, 10**12 - 1)}"
    if method is PaymentMethod.CARD:
        return f"POS-{rng.randint(1000, 9999)}"
    return None


def _at(day: date, rng: Any) -> datetime:
    return datetime.combine(day, time(rng.randint(8, 14), rng.randint(0, 59)), tzinfo=UTC)


async def _lines(db: AsyncSession, invoice_ids: list[int]) -> dict[int, list[FeeInvoiceLine]]:
    rows = (
        await db.execute(
            select(FeeInvoiceLine)
            .where(FeeInvoiceLine.invoice_id.in_(invoice_ids))
            .order_by(FeeInvoiceLine.id)
        )
    ).scalars()
    out: dict[int, list[FeeInvoiceLine]] = defaultdict(list)
    for line in rows:
        out[line.invoice_id].append(line)
    return out


async def _invoices(db: AsyncSession, year_id: int, group_id: int) -> list[FeeInvoice]:
    stmt = (
        select(FeeInvoice)
        .where(
            FeeInvoice.academic_year_id == year_id,
            FeeInvoice.fee_group_id == group_id,
            FeeInvoice.status == InvoiceStatus.ACTIVE,
        )
        .order_by(FeeInvoice.id)
    )
    return list((await db.execute(stmt)).scalars().all())


async def seed_fees(db: AsyncSession, ctx: DemoContext) -> dict[str, int]:
    root = await superadmin_actor(db, ctx)
    accountant = await demo_actor(db, ctx, "demo.accountant")
    cur = await current_year(db, ctx)
    prev = await previous_year(db, ctx)
    rng = ctx.rng
    today = ctx.today
    queue = ctx.refs.get("queue")
    storage = ctx.refs["storage"]

    types: dict[str, int] = {}
    for name, code in FEE_TYPES:
        row = await fees_service.create_type(db, root, FeeTypeCreate(name=name, code=code))
        types[code] = row.id
        ctx.refs[f"fee_type.{code}"] = row.id

    due1 = cur.start_date + timedelta(days=30)
    due2 = max(today - timedelta(days=12), due1 + timedelta(days=30))
    due3 = today + timedelta(days=40)
    groups: dict[str, int] = {}
    for name, desc in (
        ("Admission Fees", "One-time admission fee for new students"),
        ("Term 1 Fees", f"April-July {cur.name}"),
        ("Term 2 Fees", f"August-November {cur.name}"),
        ("Term 3 Fees", f"December-March {cur.name}"),
        (f"Annual Fees {prev.name}", "Previous year (kept for the opening balances)"),
    ):
        row = await fees_service.create_group(db, root, FeeGroupCreate(name=name, description=desc))
        groups[name] = row.id
        ctx.refs[f"fee_group.{name}"] = row.id

    late_fixed = FixedFine(kind="fixed", amount=money(250), grace_days=7)
    late_daily = PerDayFine(kind="per_day", amount=money(15), cap=money(750), grace_days=5)
    exam_pct = PercentageFine(kind="percentage", percent=Decimal(5), grace_days=0)
    structures: dict[tuple[str, str], int] = {}
    for class_name in plan.CLASSES:
        n = plan.class_number(class_name)
        tuition = _tuition(class_name)
        term1 = [
            StructureLineInput(
                fee_type_id=types["TUITION"], amount=tuition, due_date=due1, fine_rule=late_fixed
            ),
            StructureLineInput(fee_type_id=types["LIBRARY"], amount=money(600), due_date=due1),
            StructureLineInput(fee_type_id=types["SPORTS"], amount=money(800), due_date=due1),
        ]
        if n >= 5:
            term1.append(
                StructureLineInput(fee_type_id=types["LAB"], amount=money(1200), due_date=due1)
            )
        specs = {
            "Term 1 Fees": term1,
            "Term 2 Fees": [
                StructureLineInput(
                    fee_type_id=types["TUITION"],
                    amount=tuition,
                    due_date=due2,
                    fine_rule=late_daily,
                ),
                StructureLineInput(
                    fee_type_id=types["EXAM"], amount=money(750), due_date=due2, fine_rule=exam_pct
                ),
            ],
            "Term 3 Fees": [
                StructureLineInput(
                    fee_type_id=types["TUITION"],
                    amount=tuition,
                    due_date=due3,
                    fine_rule=late_daily,
                ),
                StructureLineInput(
                    fee_type_id=types["EXAM"], amount=money(750), due_date=due3, fine_rule=NoFine()
                ),
            ],
        }
        if n in (1, 2, 4):
            specs["Admission Fees"] = [
                StructureLineInput(
                    fee_type_id=types["ADMISSION"],
                    amount=money(5000),
                    due_date=cur.start_date + timedelta(days=15),
                )
            ]
        for group, lines in specs.items():
            row = await fees_service.create_structure(
                db,
                root,
                FeeStructureCreate(
                    fee_group_id=groups[group],
                    academic_year_id=cur.id,
                    class_id=ctx.class_ids[class_name],
                    lines=lines,
                ),
                cur,
            )
            structures[(group, class_name)] = row.id
    for class_name in ("Class 4", "Class 8"):  # last year's classes of today's 5 and 9
        row = await fees_service.create_structure(
            db,
            root,
            FeeStructureCreate(
                fee_group_id=groups[f"Annual Fees {prev.name}"],
                academic_year_id=prev.id,
                class_id=ctx.class_ids[class_name],
                lines=[
                    StructureLineInput(
                        fee_type_id=types["TUITION"],
                        amount=money(26000),
                        due_date=prev.start_date + timedelta(days=30),
                    )
                ],
            ),
            prev,
        )
        structures[("prev", class_name)] = row.id

    # Discounts.
    sibling = await fees_service.create_discount(
        db,
        root,
        FeeDiscountCreate(
            name="Sibling discount",
            code="SIBLING10",
            kind=DiscountKind.PERCENTAGE,
            value=Decimal(10),
            fee_type_ids=[types["TUITION"]],
            description="10% of tuition for the second and later children",
        ),
    )
    staff_ward = await fees_service.create_discount(
        db,
        root,
        FeeDiscountCreate(
            name="Staff ward concession",
            code="STAFFWARD",
            kind=DiscountKind.FIXED,
            value=money(2000),
            fee_type_ids=[types["TUITION"]],
            description="Fixed concession per term for children of staff",
        ),
    )
    merit = await fees_service.create_discount(
        db,
        root,
        FeeDiscountCreate(
            name="Merit scholarship",
            code="MERIT25",
            kind=DiscountKind.PERCENTAGE,
            value=Decimal(25),
            fee_type_ids=[types["TUITION"]],
            max_uses=6,
            valid_until=cur.end_date,
            description="Top Term 1 results; limited to 6 awards",
        ),
    )

    pupils = ctx.refs["_core.pupils"]
    sibling_ids: list[int] = []
    by_family: dict[int, list[Any]] = defaultdict(list)
    for p in pupils:
        if p.current is not None and p.student_id in ctx.student_ids:
            by_family[p.family.guardian_id].append(p)
    for members in by_family.values():
        if len(members) > 1:  # the eldest pays full fees
            ordered = sorted(members, key=lambda x: -plan.class_number(x.current[0]))
            sibling_ids += [m.student_id for m in ordered[1:]]
    others = [
        s
        for s in ctx.student_ids
        if s not in sibling_ids and s not in (ctx.refs["student.fees"], ctx.refs["student"])
    ]
    staff_ward_ids = others[3:5]
    merit_ids = others[10:13]
    ctx.refs["fees.sibling_discount_student_ids"] = sibling_ids
    ctx.refs["fees.staff_ward_student_ids"] = staff_ward_ids
    ctx.refs["fees.merit_student_ids"] = merit_ids

    # Assignment: discounted students first (the discount applies at assignment), then all.
    invoices = 0
    for (group, class_name), structure_id in structures.items():
        if group == "prev":
            continue
        if group.startswith("Term"):
            for discount_id, ids in ((sibling.id, sibling_ids), (staff_ward.id, staff_ward_ids)):
                result = await billing.assign(
                    db,
                    root,
                    AssignmentRequest(
                        fee_structure_id=structure_id,
                        student_ids=_in_class(ctx, ids, class_name),
                        fee_discount_ids=[discount_id],
                    ),
                )
                invoices += result.created
        if group == "Admission Fees" and class_name != "Class 1":
            new_ids = [ctx.refs["late_joiner"], *ctx.refs.get("online_admission_student_ids", [])]
            result = await billing.assign(
                db,
                root,
                AssignmentRequest(
                    fee_structure_id=structure_id, student_ids=_in_class(ctx, new_ids, class_name)
                ),
            )
            invoices += result.created
            continue
        result = await billing.assign(db, root, AssignmentRequest(fee_structure_id=structure_id))
        invoices += result.created
    for class_name in ("Class 4", "Class 8"):
        result = await billing.assign(
            db, root, AssignmentRequest(fee_structure_id=structures[("prev", class_name)])
        )
        invoices += result.created

    # Payments ------------------------------------------------------------------------------
    payments: list[int] = []
    fees_sid = ctx.refs["student.fees"]
    weak_sid = ctx.refs["student.weak"]

    async def pay(
        student_id: int,
        allocations: list[AllocationInput],
        day: date,
        *,
        method: PaymentMethod | None = None,
        note: str | None = None,
    ) -> int:
        m = method or rng.choice(METHODS)
        payment = await collection.record_payment(
            db,
            actor=accountant,
            student_id=student_id,
            allocations=allocations,
            method=m,
            source=PaymentSource.COUNTER,
            paid_at=_at(min(day, today), rng),
            collected_by_id=accountant.id,
            reference=_reference(m, rng),
            note=note,
        )
        payments.append(payment.id)
        return payment.id

    async def settle(
        group: str,
        year_id: int,
        *,
        full: float,
        partial: float,
        window: tuple[date, date],
        skip: set[int],
        with_fine: bool = False,
    ) -> None:
        rows = await _invoices(db, year_id, groups[group])
        lines = await _lines(db, [i.id for i in rows])
        for invoice in rows:
            if invoice.student_id in skip:
                continue
            roll = rng.random()
            if roll >= full + partial:
                continue
            start, end = window
            day = start + timedelta(days=rng.randint(0, max(0, (end - start).days)))
            fee_lines = [
                ln for ln in lines[invoice.id] if ln.kind is LineKind.FEE and ln.balance > 0
            ]
            if not fee_lines:
                continue
            allocations = []
            for ln in fee_lines:
                amount = ln.balance
                if roll >= full:  # partial: about half of the first line only
                    amount = money(int(ln.balance / 2 / 100) * 100 or ln.balance)
                fine = Decimal(0)
                if with_fine and day > ln.due_date:
                    fine = calc.accrued_fine(
                        ln.fine_rule,
                        ln.amount,
                        ln.due_date,
                        day,
                        balance=ln.balance,
                        posted_fines=Decimal(0),
                    )
                allocations.append(AllocationInput(line_id=ln.id, amount=amount, fine_amount=fine))
                if roll >= full:
                    break
            await pay(invoice.student_id, allocations, day)
        await db.commit()

    special = {fees_sid}
    await settle(
        "Admission Fees",
        cur.id,
        full=1.0,
        partial=0.0,
        skip=set(),
        window=(cur.start_date, cur.start_date + timedelta(days=14)),
    )
    await settle(
        f"Annual Fees {prev.name}",
        prev.id,
        full=0.86,
        partial=0.07,
        skip=special,
        window=(prev.start_date + timedelta(days=10), prev.start_date + timedelta(days=60)),
    )
    await settle(
        "Term 1 Fees",
        cur.id,
        full=0.9,
        partial=0.05,
        skip=special,
        with_fine=True,
        window=(due1 - timedelta(days=12), due1 + timedelta(days=20)),
    )
    await settle(
        "Term 2 Fees",
        cur.id,
        full=0.55,
        partial=0.12,
        skip=special | {weak_sid},
        with_fine=True,
        window=(due2 - timedelta(days=14), today - timedelta(days=1)),
    )
    await settle(
        "Term 3 Fees",
        cur.id,
        full=0.08,
        partial=0.0,
        skip=special,
        window=(today - timedelta(days=20), today - timedelta(days=1)),
    )

    # demo.student.fees: half of Term 1 tuition paid in two instalments, nothing since; the
    # overdue fines are posted as receivable lines.
    fees_invoices = [
        i for i in await _invoices(db, cur.id, groups["Term 1 Fees"]) if i.student_id == fees_sid
    ]
    t1_lines = (await _lines(db, [fees_invoices[0].id]))[fees_invoices[0].id]
    tuition_line = next(ln for ln in t1_lines if ln.fee_type_id == types["TUITION"])
    await pay(
        fees_sid,
        [AllocationInput(line_id=tuition_line.id, amount=money(3000))],
        due1 + timedelta(days=3),
        method=PaymentMethod.CASH,
        note="First instalment",
    )
    await pay(
        fees_sid,
        [AllocationInput(line_id=tuition_line.id, amount=money(2500))],
        due1 + timedelta(days=40),
        method=PaymentMethod.UPI,
        note="Second instalment",
    )
    await db.commit()
    for group in ("Term 1 Fees", "Term 2 Fees"):
        for invoice in await _invoices(db, cur.id, groups[group]):
            if invoice.student_id == fees_sid:
                await billing.post_fines(db, root, invoice.id, PostFines(as_of=today))

    # Previous-year balances carried into this year (opening-balance invoices, overdue).
    carry = await billing.carry_forward(
        db,
        root,
        CarryForwardRequest(
            from_academic_year_id=prev.id,
            to_academic_year_id=cur.id,
            due_date=max(cur.start_date + timedelta(days=20), today - timedelta(days=25)),
        ),
    )
    ctx.refs["fees.carried_invoice_ids"] = carry.invoice_ids

    # Merit scholarship on Term 3 for three good students.
    for invoice in await _invoices(db, cur.id, groups["Term 3 Fees"]):
        if invoice.student_id in merit_ids:
            from app.modules.fees.schemas import ApplyDiscount

            await billing.apply_discount(
                db, root, invoice.id, ApplyDiscount(fee_discount_id=merit.id)
            )

    # A bounced cheque: reversed with a reason (excluded from every total).
    reversed_id = await pay(
        others[20],
        await _first_open_line(db, others[20], cur.id, groups["Term 3 Fees"]),
        today - timedelta(days=6),
        method=PaymentMethod.CHEQUE,
        note="Advance for Term 3",
    )
    await db.commit()
    await collection.reverse_payment(
        db, accountant, reversed_id, ReversePayment(reason="Cheque bounced (insufficient funds)")
    )
    ctx.refs["fees.reversed_payment_id"] = reversed_id

    # The five most recent counter payments go through ``collect`` (receipt + notification).
    for sid in others[30:35]:
        allocations = await _first_open_line(db, sid, cur.id, groups["Term 2 Fees"])
        if not allocations:
            continue
        result = await collection.collect(
            db,
            accountant,
            CollectPayment(
                student_id=sid,
                method=PaymentMethod.CASH,
                paid_on=today,
                allocations=allocations,
                note="Paid at the counter",
            ),
            queue,  # type: ignore[arg-type]
        )
        payments.append(result.id)

    # Offline bank-slip submissions from the portal (pending / approved / rejected).
    parent = await demo_actor(db, ctx, "demo.parent")
    parent2 = await demo_actor(db, ctx, "demo.parent2")
    offline: dict[str, int] = {}
    for label, actor, sid, ref in (
        ("pending", parent, ctx.refs["student"], "NEFT20261019001"),
        ("approved", parent2, ctx.refs["parent2.child"], "IMPS5531209"),
        ("rejected", parent, ctx.refs["sibling.of.demo.student"], "NEFT20261012777"),
    ):
        allocations = await _first_open_line(db, sid, cur.id, groups["Term 2 Fees"])
        if not allocations:
            allocations = await _first_open_line(db, sid, cur.id, groups["Term 3 Fees"])
        line_id, amount = allocations[0].line_id, allocations[0].amount
        read = await collection.submit_offline(
            db,
            storage,
            actor,
            student_id=sid,
            amount=amount,
            paid_on=weekday_on_or_before(today - timedelta(days=2)),
            reference=ref,
            bank_from="Greenfield Co-operative Bank",
            bank_account_to="GVPS Fees A/c ****4321",
            note="Paid by bank transfer; slip attached",
            lines_json=f'[{{"line_id": {line_id}, "amount": "{amount}"}}]',
            upload=pdf_upload(f"bank-slip-{ref}.pdf", f"Bank slip {ref} INR {amount}"),
        )
        offline[label] = read.id
    approved = await collection.approve_offline(
        db,
        accountant,
        offline["approved"],
        ApproveOffline(note="Credit confirmed in statement"),
        queue,  # type: ignore[arg-type]
    )
    if approved.payment_id:
        payments.append(approved.payment_id)
    await collection.reject_offline(
        db,
        accountant,
        offline["rejected"],
        RejectOffline(note="Reference not found in the bank statement; please re-check"),
    )
    ctx.refs["fees.offline_ids"] = offline

    await fees_service.replace_reminder_rules(
        db,
        root,
        ReminderRulesUpdate(
            rules=[
                ReminderRuleInput(kind=ReminderKind.BEFORE, days=3),
                ReminderRuleInput(kind=ReminderKind.AFTER, days=7, send_sms=True),
            ]
        ),
    )

    finance = await _seed_finance(db, ctx, accountant)
    return {
        "fee_types": len(types),
        "fee_groups": len(groups),
        "fee_structures": len(structures),
        "discounts": 3,
        "invoices": invoices + len(carry.invoice_ids),
        "carried_forward": len(carry.invoice_ids),
        "payments": len(payments),
        "reversed": 1,
        "offline_submissions": len(offline),
        **finance,
    }


def _in_class(ctx: DemoContext, student_ids: list[int], class_name: str) -> list[int]:
    wanted = set(student_ids)
    cs_ids = {ctx.class_section_ids[(class_name, s)] for s in plan.sections_of(class_name)}
    return [
        sid
        for cs in cs_ids
        for sid, _ in ctx.students_by_class_section.get(cs, [])
        if sid in wanted
    ]


async def _first_open_line(
    db: AsyncSession, student_id: int, year_id: int, group_id: int
) -> list[AllocationInput]:
    stmt = (
        select(FeeInvoiceLine)
        .join(FeeInvoice, FeeInvoice.id == FeeInvoiceLine.invoice_id)
        .where(
            FeeInvoice.student_id == student_id,
            FeeInvoice.academic_year_id == year_id,
            FeeInvoice.fee_group_id == group_id,
            FeeInvoice.status == InvoiceStatus.ACTIVE,
            FeeInvoiceLine.kind == LineKind.FEE,
        )
        .order_by(FeeInvoiceLine.id)
    )
    for line in (await db.execute(stmt)).scalars():
        if line.balance > 0:
            return [AllocationInput(line_id=line.id, amount=line.balance)]
    return []


async def _seed_finance(db: AsyncSession, ctx: DemoContext, actor: Any) -> dict[str, int]:
    rng = ctx.rng
    ledgers = finance_service.LEDGERS
    heads: dict[str, dict[str, int]] = {"income": {}, "expense": {}}
    for kind, names in (("income", INCOME_HEADS), ("expense", EXPENSE_HEADS)):
        for name in names:
            row = await finance_service.create_head(
                db, ledgers[kind], actor, HeadCreate(name=name, description=f"{name} ({kind})")
            )
            heads[kind][name] = row.id
            ctx.refs[f"{kind}_head.{name}"] = row.id
    entries = 0
    first = add_months(ctx.today.replace(day=1), -2)
    month = first
    while month <= ctx.today:
        for name, (lo, hi) in (
            ("Electricity", (18000, 26000)),
            ("Internet & Phone", (3500, 4500)),
            ("Stationery", (2000, 9000)),
            ("Maintenance", (5000, 30000)),
        ):
            day = min(month + timedelta(days=rng.randint(3, 25)), ctx.today)
            await finance_service.create_entry(
                db,
                ledgers["expense"],
                actor,
                EntryCreate(
                    head_id=heads["expense"][name],
                    name=f"{name} {month:%B %Y}",
                    invoice_no=f"INV-{rng.randint(10000, 99999)}",
                    entry_date=day,
                    amount=money(rng.randint(lo, hi)),
                    note="Paid by bank transfer" if rng.random() < 0.5 else None,
                ),
            )
            entries += 1
        for name, (lo, hi) in (
            ("Uniform & Books Sales", (8000, 25000)),
            ("Canteen Contract", (15000, 15000)),
        ):
            day = min(month + timedelta(days=rng.randint(1, 27)), ctx.today)
            await finance_service.create_entry(
                db,
                ledgers["income"],
                actor,
                EntryCreate(
                    head_id=heads["income"][name],
                    name=f"{name} {month:%B %Y}",
                    entry_date=day,
                    amount=money(rng.randint(lo, hi)),
                ),
            )
            entries += 1
        month = add_months(month, 1)
    for name, amount, days_ago in (
        ("Annual Day sponsorship", 50000, 35),
        ("Alumni donation", 25000, 12),
    ):
        head = "Donations"
        await finance_service.create_entry(
            db,
            ledgers["income"],
            actor,
            EntryCreate(
                head_id=heads["income"][head],
                name=name,
                amount=money(amount),
                entry_date=ctx.today - timedelta(days=days_ago),
                note="Receipt issued by the office",
            ),
        )
        entries += 1
    await finance_service.create_entry(
        db,
        ledgers["expense"],
        actor,
        EntryCreate(
            head_id=heads["expense"]["Events"],
            name="Sports Day arrangements",
            amount=money(42000),
            entry_date=ctx.today - timedelta(days=18),
            invoice_no="EVT-2026-014",
        ),
    )
    entries += 1
    return {
        "income_expense_heads": len(INCOME_HEADS) + len(EXPENSE_HEADS),
        "income_expense_entries": entries,
    }
