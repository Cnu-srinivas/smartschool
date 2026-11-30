"""Step ``fees``: fee types, groups, discounts, structures, invoices, payments.

Legacy -> rewrite:

- ``fee_session_groups`` (a fee group in a session, class-agnostic) + ``fee_groups_feetype``
  lines -> one ``fee_structures`` row per (session group, class) for every class whose
  students were assigned the group, with one ``fee_structure_lines`` row per fee type.
- ``student_fees_master`` -> ``fee_invoices`` with a snapshot line per fee type of the group.
  The carry-forward "Balance Master" (``is_system = 1``) rows become ``opening_balance``
  invoices; the carried amount is marked as ``carried_forward_amount`` on the previous
  year's lines, as the rewrite's carry-forward does, so arrears are not counted twice.
- ``student_fees_deposite.amount_detail`` (JSON, one entry per collection) -> one
  ``fee_payments`` row per entry. ``amount`` is allocated to the fee line, ``amount_fine``
  becomes a posted ``fine`` line paid by the same payment, ``amount_discount`` becomes a
  ``fee_discount_applications`` amount (the discount recorded in
  ``student_applied_discounts``, or the inactive ``LEGACY-ADHOC`` discount). The legacy
  receipt number ``"<deposit id>/<inv_no>"`` is kept as the payment's ``receipt_no``;
  ``receipt_seq`` continues per academic year and ``fee_receipt_sequences`` is advanced so
  new receipts never collide.
- Money is ``Decimal`` from the legacy text/float values (rounded half-up to cents). If a
  line was over-collected in legacy, the allocation is capped at the line balance and the
  excess stays on the payment as ``unallocated_amount`` (reported); totals still reconcile.

Transport-fee deposits (``student_transport_fee_id``) are not migrated (no transport module).
"""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import bindparam, func, select, text

from smartschool_migration import convert as cv
from smartschool_migration.context import Context
from smartschool_migration.steps.common import (
    dedupe,
    existing_by_lower,
    lower_key,
    map_aliases,
    pairs,
    upsert_rows,
)

STEP = "fees"
PLAN = [
    ("feetype", "fee_types", "code unique; the system balance type is not migrated"),
    ("fee_groups", "fee_groups", "the system 'Balance Master' group is not migrated"),
    ("fees_discounts", "fee_discounts", "code unique; + inactive LEGACY-ADHOC"),
    ("fee_session_groups + fee_groups_feetype", "fee_structures + lines", "per class"),
    ("student_fees_master", "fee_invoices + fee_invoice_lines", "snapshot per student"),
    ("student_fees_master is_system=1", "fee_invoices (opening_balance)", "carry-forward"),
    ("student_fees_deposite.amount_detail", "fee_payments + allocations", "one per entry"),
    ("amount_detail.amount_fine", "fee_invoice_lines (fine)", "posted and paid"),
    ("amount_detail.amount_discount", "fee_discount_applications", ""),
    ("student_transport_fees, offline_fees_payments (pending)", "-", "NOT migrated"),
]

ADHOC_CODE = "LEGACY-ADHOC"


# --- legacy amount_detail --------------------------------------------------------------------


@dataclass(slots=True)
class Entry:
    inv_no: int
    paid_on: date | None
    amount: Decimal
    discount: Decimal
    fine: Decimal
    mode: str
    description: str | None
    received_by: int | None


def parse_amount_detail(raw: Any) -> list[Entry] | None:
    """Entries of a deposit's ``amount_detail`` JSON (``None`` when unparseable)."""
    if raw is None or str(raw).strip() in {"", "null", "[]", "{}"}:
        return []
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if isinstance(data, dict):
        items = list(data.items())
    elif isinstance(data, list):
        items = [(str(i + 1), v) for i, v in enumerate(data)]
    else:
        return None
    entries = []
    for key, value in items:
        if not isinstance(value, dict):
            return None
        inv = cv.int_or_none(value.get("inv_no")) or cv.int_or_none(key)
        if inv is None:
            return None
        entries.append(
            Entry(
                inv_no=inv,
                paid_on=cv.to_date(value.get("date")),
                amount=cv.money(value.get("amount")),
                discount=cv.money(value.get("amount_discount")),
                fine=cv.money(value.get("amount_fine")),
                mode=(cv.text(value.get("payment_mode")) or "").lower(),
                description=cv.text(value.get("description")),
                received_by=cv.int_or_none(value.get("received_by")),
            )
        )
    return sorted(entries, key=lambda e: (e.paid_on or date.min, e.inv_no))


def payment_method(mode: str) -> tuple[str, str]:
    """Legacy ``payment_mode`` -> (method, source)."""
    mode = mode.strip().lower().replace(" ", "_")
    if mode in {"", "cash"}:
        return "cash", "counter"
    if mode in {"cheque", "check", "dd", "demand_draft"}:
        return "cheque", "counter"
    if mode in {"bank_transfer", "neft", "rtgs", "imps"}:
        return "bank_transfer", "counter"
    if mode == "bank_payment":
        return "bank_transfer", "offline"
    if mode in {"upi", "card"}:
        return mode, "counter"
    return "online", "online"  # gateway names (Razorpay, Stripe, Paytm, ...)


# --- run -------------------------------------------------------------------------------------


async def run(ctx: Context) -> None:
    setup = await _setup(ctx)
    await ctx.commit()
    await _structures(ctx, setup)
    await ctx.commit()
    total = 0
    for batch in ctx.legacy.batches("students", ctx.batch_size, ["id"]):
        await _student_batch(ctx, setup, [int(r["id"]) for r in batch])
        await ctx.commit()
        total += len(batch)
        ctx.say(f"fees: {total} students")
    await _advance_receipt_sequences(ctx)
    transport = ctx.legacy.count("student_fees_deposite", "student_transport_fee_id IS NOT NULL")
    if transport:
        ctx.issue(
            "fee_payment",
            "student_fees_deposite",
            None,
            "transport_not_migrated",
            f"{transport} transport-fee deposit rows not migrated (no transport module)",
            "warning",
        )
    pending = ctx.legacy.count("offline_fees_payments", "is_active = 0")
    if pending:
        ctx.issue(
            "fee_payment",
            "offline_fees_payments",
            None,
            "pending_offline",
            f"{pending} pending bank-slip submissions not migrated; review them in legacy",
            "warning",
        )
    await ctx.commit()


@dataclass
class Setup:
    groups: dict[int, dict[str, Any]] = field(default_factory=dict)  # legacy fee_groups
    fsg: dict[int, dict[str, Any]] = field(default_factory=dict)  # legacy fee_session_groups
    lines_of_fsg: dict[int, list[dict[str, Any]]] = field(default_factory=dict)
    type_names: dict[int, str] = field(default_factory=dict)  # legacy feetype id -> name
    system_groups: set[int] = field(default_factory=set)
    adhoc_discount: int = 0
    currency: str = "USD"
    year_start: dict[int, date] = field(default_factory=dict)  # new year id -> start
    year_name: dict[int, str] = field(default_factory=dict)
    receipt_seq: dict[int, int] = field(default_factory=dict)  # new year id -> last seq


async def _setup(ctx: Context) -> Setup:
    from app.modules.academic_years.models import AcademicYear
    from app.modules.fees.models import FeeDiscount, FeeGroup, FeePayment, FeeType
    from app.modules.settings.models import SchoolSettings

    s = Setup()
    # Fee types
    types = []
    codes: set[str] = set()
    for row in ctx.legacy.all("feetype"):
        name = cv.text(row.get("type"), 100)
        s.type_names[int(row["id"])] = name or f"Fee {row['id']}"
        if cv.int_or_none(row.get("is_system")):
            continue
        if not name:
            ctx.skip("fee_type", "feetype", row["id"], "missing_name", "Empty fee type name")
            continue
        code = cv.slug(cv.text(row.get("code")) or name)
        if code.lower() in codes:
            ctx.warn("fee_type", "feetype", row["id"], "code_changed", "Duplicate code; suffixed")
            code = cv.slug(f"{code[:22]}-{row['id']}")
        codes.add(code.lower())
        types.append(
            (
                row["id"],
                {
                    "name": name,
                    "code": code,
                    "description": cv.text(row.get("description")),
                    "is_active": True,
                },
            )
        )
    await ctx.upsert(
        "fee_type",
        FeeType,
        types,
        adopt=await existing_by_lower(ctx, FeeType, "code"),
        adopt_key=lower_key("code"),
    )

    # Fee groups
    groups = []
    for row in ctx.legacy.all("fee_groups"):
        s.groups[int(row["id"])] = row
        if cv.int_or_none(row.get("is_system")):
            s.system_groups.add(int(row["id"]))
            continue
        name = cv.text(row.get("name"), 100)
        if not name:
            ctx.skip("fee_group", "fee_groups", row["id"], "missing_name", "Empty group name")
            continue
        groups.append(
            (
                row["id"],
                {"name": name, "description": cv.text(row.get("description")), "is_active": True},
            )
        )
    unique, aliases = dedupe(ctx, "fee_group", "fee_groups", groups, lower_key("name"), "name")
    await ctx.upsert(
        "fee_group",
        FeeGroup,
        unique,
        adopt=await existing_by_lower(ctx, FeeGroup),
        adopt_key=lower_key("name"),
    )
    await map_aliases(ctx, "fee_group", aliases)

    # Discounts
    discounts = []
    dcodes: set[str] = {ADHOC_CODE.lower()}
    for row in ctx.legacy.all("fees_discounts"):
        name = cv.text(row.get("name"), 100) or f"Discount {row['id']}"
        pct = (cv.text(row.get("type")) or "").lower().startswith("percent")
        value = cv.money(row.get("percentage") if pct else row.get("amount"))
        if value <= 0 or (pct and value > 100):
            ctx.skip(
                "fee_discount",
                "fees_discounts",
                row["id"],
                "invalid_value",
                "Discount value must be > 0 (and <= 100 for a percentage)",
            )
            continue
        code = cv.slug(cv.text(row.get("code")) or name)
        if code.lower() in dcodes:
            code = cv.slug(f"{code[:22]}-{row['id']}")
            ctx.warn(
                "fee_discount",
                "fees_discounts",
                row["id"],
                "code_changed",
                "Duplicate code; suffixed with the legacy id",
            )
        dcodes.add(code.lower())
        limit = cv.int_or_none(row.get("discount_limit"))
        discounts.append(
            (
                row["id"],
                {
                    "name": name,
                    "code": code,
                    "description": cv.text(row.get("description")),
                    "kind": "percentage" if pct else "fixed",
                    "value": value,
                    "valid_from": None,
                    "valid_until": cv.to_date(row.get("expire_date")),
                    "max_uses": limit if limit and limit > 0 else None,
                    "is_active": cv.yes(row.get("is_active") or "yes"),
                },
            )
        )
    discounts.append(
        (
            ADHOC_CODE,
            {
                "name": "Legacy discount given at collection",
                "code": ADHOC_CODE,
                "description": "Discounts recorded with legacy payments without a discount code."
                " Inactive: cannot be applied to new invoices.",
                "kind": "fixed",
                "value": Decimal("0.01"),
                "valid_from": None,
                "valid_until": None,
                "max_uses": None,
                "is_active": False,
            },
        )
    )
    mapped = await ctx.upsert(
        "fee_discount",
        FeeDiscount,
        discounts,
        adopt=await existing_by_lower(ctx, FeeDiscount, "code"),
        adopt_key=lower_key("code"),
    )
    s.adhoc_discount = mapped[ADHOC_CODE]

    for row in ctx.legacy.all("fee_session_groups"):
        s.fsg[int(row["id"])] = row
    lines: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for row in ctx.legacy.all("fee_groups_feetype"):
        lines[int(row.get("fee_session_group_id") or 0)].append(row)
    s.lines_of_fsg = dict(lines)

    settings = (await ctx.session.execute(select(SchoolSettings).limit(1))).scalar_one_or_none()
    s.currency = settings.currency_code if settings else "USD"
    for i, start, name in await ctx.session.execute(
        select(AcademicYear.id, AcademicYear.start_date, AcademicYear.name)
    ):
        s.year_start[int(i)] = start
        s.year_name[int(i)] = name
    for y, seq in await ctx.session.execute(
        select(FeePayment.academic_year_id, func.max(FeePayment.receipt_seq)).group_by(
            FeePayment.academic_year_id
        )
    ):
        s.receipt_seq[int(y)] = int(seq or 0)
    return s


def _fine_rule(ctx: Context, row: dict[str, Any], key: Any) -> dict[str, Any]:
    kind = (cv.text(row.get("fine_type")) or "none").lower()
    if kind in {"fix", "fixed"}:
        amount = cv.money(row.get("fine_amount"))
        if amount > 0:
            return {"kind": "fixed", "amount": str(amount), "grace_days": 0}
    elif kind == "percentage":
        pct = cv.money(row.get("fine_percentage"))
        if 0 < pct <= 100:
            return {"kind": "percentage", "percent": str(pct), "grace_days": 0}
    elif kind == "cumulative":
        ctx.warn(
            "fee_structure_line",
            "fee_groups_feetype",
            key,
            "fine_rule_dropped",
            "Cumulative (slab) fines have no equivalent; rule set to none",
        )
    return {"kind": "none"}


async def _structures(ctx: Context, s: Setup) -> None:
    from app.modules.fees.models import FeeStructure, FeeStructureLine

    pairs = ctx.legacy.query(
        "SELECT DISTINCT sfm.fee_session_group_id AS fsg, ss.class_id AS class_id"
        " FROM student_fees_master sfm JOIN student_session ss ON ss.id = sfm.student_session_id"
        " WHERE sfm.is_system = 0"
    )
    structures = []
    for p in pairs:
        fsg = s.fsg.get(int(p["fsg"] or 0))
        new_class = await ctx.idmap.get("class", p["class_id"])
        if fsg is None or new_class is None:
            ctx.skip(
                "fee_structure",
                "fee_session_groups",
                p["fsg"],
                "missing_parent",
                "Session group or class not migrated",
            )
            continue
        if int(fsg.get("fee_groups_id") or 0) in s.system_groups:
            continue
        group = await ctx.idmap.get("fee_group", fsg.get("fee_groups_id"))
        year = await ctx.idmap.get("academic_year", fsg.get("session_id"))
        if group is None or year is None:
            ctx.skip(
                "fee_structure",
                "fee_session_groups",
                fsg["id"],
                "missing_parent",
                "Fee group or session not migrated",
            )
            continue
        structures.append(
            (
                f"{fsg['id']}:{new_class}",
                {
                    "fee_group_id": group,
                    "academic_year_id": year,
                    "class_id": new_class,
                    "class_section_id": None,
                    "is_active": True,
                },
            )
        )
    key = lambda v: f"{v['fee_group_id']}:{v['academic_year_id']}:{v['class_id']}"  # noqa: E731
    unique, aliases = dedupe(
        ctx, "fee_structure", "fee_session_groups", structures, key, "group in the same session"
    )
    live = await ctx.session.execute(
        select(
            FeeStructure.fee_group_id,
            FeeStructure.academic_year_id,
            FeeStructure.class_id,
            FeeStructure.id,
        ).where(FeeStructure.deleted_at.is_(None), FeeStructure.class_id.is_not(None))
    )
    existing = {f"{g}:{y}:{c}": int(i) for g, y, c, i in live}
    mapped = await ctx.upsert("fee_structure", FeeStructure, unique, adopt=existing, adopt_key=key)
    await map_aliases(ctx, "fee_structure", aliases)

    lines = []
    for skey, structure_id in mapped.items():
        fsg_id, new_class = skey.split(":")
        year = next(v["academic_year_id"] for k, v in unique if k == skey)
        seen_types: set[int] = set()
        for row in s.lines_of_fsg.get(int(fsg_id), []):
            fee_type = await ctx.idmap.get("fee_type", row.get("feetype_id"))
            amount = cv.money(row.get("amount"))
            if fee_type is None or amount <= 0:
                ctx.skip(
                    "fee_structure_line",
                    "fee_groups_feetype",
                    row["id"],
                    "invalid_line",
                    "Fee type not migrated or amount <= 0",
                )
                continue
            if fee_type in seen_types:
                ctx.skip(
                    "fee_structure_line",
                    "fee_groups_feetype",
                    row["id"],
                    "duplicate_type",
                    "Same fee type twice in a group",
                )
                continue
            seen_types.add(fee_type)
            due = cv.to_date(row.get("due_date"))
            if due is None:
                due = s.year_start.get(year) or date.today()
                ctx.warn(
                    "fee_structure_line",
                    "fee_groups_feetype",
                    row["id"],
                    "due_date_defaulted",
                    "No due date; set to the academic year start",
                )
            lines.append(
                (
                    f"{row['id']}:{new_class}",
                    {
                        "fee_structure_id": structure_id,
                        "fee_type_id": fee_type,
                        "amount": amount,
                        "due_date": due,
                        "fine_rule": _fine_rule(ctx, row, row["id"]),
                    },
                )
            )
    have = {
        f"{st}:{ft}": int(i)
        for st, ft, i in await ctx.session.execute(
            select(
                FeeStructureLine.fee_structure_id, FeeStructureLine.fee_type_id, FeeStructureLine.id
            )
        )
    }
    await ctx.upsert(
        "fee_structure_line",
        FeeStructureLine,
        lines,
        adopt=have,
        adopt_key=lambda v: f"{v['fee_structure_id']}:{v['fee_type_id']}",
    )
    for fsg_id, fsg in s.fsg.items():
        if int(fsg.get("fee_groups_id") or 0) not in s.system_groups and not any(
            k.startswith(f"{fsg_id}:") for k, _ in structures
        ):
            ctx.issue(
                "fee_structure",
                "fee_session_groups",
                fsg_id,
                "unassigned",
                "Group was never assigned to a student; no class to price it for",
                "info",
            )


# --- per-student batch ------------------------------------------------------------------------


@dataclass
class LineState:
    key: str
    amount: Decimal
    paid: Decimal = Decimal("0.00")
    discount: Decimal = Decimal("0.00")

    @property
    def open(self) -> Decimal:
        return self.amount - self.paid - self.discount


async def _student_batch(ctx: Context, s: Setup, student_ids: list[int]) -> None:
    from app.modules.fees.models import FeeInvoice, FeeInvoiceLine

    sfms = ctx.legacy.query(
        "SELECT sfm.id, sfm.is_system, sfm.student_session_id, sfm.fee_session_group_id,"
        " sfm.amount, ss.student_id, ss.session_id, ss.class_id"
        " FROM student_fees_master sfm JOIN student_session ss ON ss.id = sfm.student_session_id"
        " WHERE ss.student_id IN :ids ORDER BY sfm.id",
        {"ids": student_ids},
    )
    if not sfms:
        return
    enrollment_years = await _enrollment_years(ctx, student_ids)

    invoices: list[tuple[str, dict[str, Any]]] = []
    invoice_lines: dict[str, list[tuple[str, dict[str, Any]]]] = {}
    line_alias: dict[str, str] = {}  # "<sfm>:<fgt>" -> invoice line legacy key
    invoice_alias: dict[str, str] = {}
    opening: dict[str, tuple[int, int, int]] = {}  # sfm -> (student, from_year, to_year)
    seen_invoice: dict[str, str] = {}
    for m in sfms:
        sfm = str(m["id"])
        enrollment = await ctx.idmap.get("enrollment", m["student_session_id"])
        student = await ctx.idmap.get("student", m["student_id"])
        year = await ctx.idmap.get("academic_year", m["session_id"])
        fsg = s.fsg.get(int(m["fee_session_group_id"] or 0))
        if enrollment is None or student is None or year is None or fsg is None:
            ctx.skip(
                "fee_invoice",
                "student_fees_master",
                sfm,
                "missing_parent",
                "Enrolment, session or fee session group not migrated",
            )
            continue
        fgts = s.lines_of_fsg.get(int(fsg["id"]), [])
        is_opening = bool(cv.int_or_none(m.get("is_system"))) or (
            int(fsg.get("fee_groups_id") or 0) in s.system_groups
        )
        if is_opening:
            amount = cv.money(m.get("amount"))
            if amount <= 0:
                ctx.skip(
                    "fee_invoice",
                    "student_fees_master",
                    sfm,
                    "zero_balance",
                    "Carried balance is zero; nothing to migrate",
                )
                continue
            previous = [
                y
                for y in enrollment_years.get(student, [])
                if s.year_start.get(y, date.max) < s.year_start.get(year, date.min)
            ]
            from_year = max(previous, key=lambda y: s.year_start[y]) if previous else None
            natural = f"ob:{enrollment}:{from_year}"
            if natural in seen_invoice:
                invoice_alias[sfm] = seen_invoice[natural]
                for f in fgts:
                    line_alias[f"{sfm}:{f['id']}"] = f"{seen_invoice[natural]}:ob"
                continue
            seen_invoice[natural] = sfm
            from_name = s.year_name.get(from_year, "previous years") if from_year else "legacy"
            due = next((d for f in fgts if (d := cv.to_date(f.get("due_date")))), None)
            invoices.append(
                (
                    sfm,
                    {
                        "student_id": student,
                        "enrollment_id": enrollment,
                        "academic_year_id": year,
                        "kind": "opening_balance",
                        "status": "active",
                        "fee_structure_id": None,
                        "fee_group_id": None,
                        "carried_from_year_id": from_year,
                        "title": f"Balance brought forward from {from_name}"[:200],
                        "cancelled_at": None,
                        "created_by_id": None,
                    },
                )
            )
            invoice_lines[sfm] = [
                (
                    f"{sfm}:ob",
                    {
                        "kind": "opening_balance",
                        "fee_type_id": None,
                        "structure_line_id": None,
                        "parent_line_id": None,
                        "description": f"Opening balance ({from_name})"[:200],
                        "amount": amount,
                        "due_date": due or s.year_start.get(year),
                        "fine_rule": {"kind": "none"},
                        "fine_as_of": None,
                    },
                )
            ]
            for f in fgts:
                line_alias[f"{sfm}:{f['id']}"] = f"{sfm}:ob"
            if from_year is not None:
                opening[sfm] = (student, from_year, year)
            continue

        new_class = await ctx.idmap.get("class", m["class_id"])
        structure = await ctx.idmap.get("fee_structure", f"{fsg['id']}:{new_class}")
        if structure is None:
            ctx.skip(
                "fee_invoice",
                "student_fees_master",
                sfm,
                "missing_parent",
                "Fee structure not migrated",
            )
            continue
        natural = f"st:{enrollment}:{structure}"
        if natural in seen_invoice:
            ctx.warn(
                "fee_invoice",
                "student_fees_master",
                sfm,
                "duplicate_merged",
                f"Group assigned twice; merged into {seen_invoice[natural]}",
            )
            invoice_alias[sfm] = seen_invoice[natural]
            for f in fgts:
                line_alias[f"{sfm}:{f['id']}"] = f"{seen_invoice[natural]}:{f['id']}"
            continue
        seen_invoice[natural] = sfm
        group_name = cv.text(s.groups.get(int(fsg.get("fee_groups_id") or 0), {}).get("name"))
        invoices.append(
            (
                sfm,
                {
                    "student_id": student,
                    "enrollment_id": enrollment,
                    "academic_year_id": year,
                    "kind": "regular",
                    "status": "active",
                    "fee_structure_id": structure,
                    "fee_group_id": await ctx.idmap.get("fee_group", fsg.get("fee_groups_id")),
                    "carried_from_year_id": None,
                    "title": (group_name or "Fees")[:200],
                    "cancelled_at": None,
                    "created_by_id": None,
                },
            )
        )
        rows = []
        for f in fgts:
            sline = await ctx.idmap.get("fee_structure_line", f"{f['id']}:{new_class}")
            if sline is None:
                continue  # reported once with the structure line
            amount = cv.money(f.get("amount"))
            rows.append(
                (
                    f"{sfm}:{f['id']}",
                    {
                        "kind": "fee",
                        "fee_type_id": await ctx.idmap.get("fee_type", f.get("feetype_id")),
                        "structure_line_id": sline,
                        "parent_line_id": None,
                        "description": s.type_names.get(int(f.get("feetype_id") or 0), "Fee")[:200],
                        "amount": amount,
                        "due_date": cv.to_date(f.get("due_date")) or s.year_start.get(year),
                        "fine_rule": await _line_rule(ctx, sline),
                        "fine_as_of": None,
                    },
                )
            )
        invoice_lines[sfm] = rows

    have = await _existing_invoices(ctx, [v["enrollment_id"] for _, v in invoices])
    inv_ids = await ctx.upsert(
        "fee_invoice",
        FeeInvoice,
        invoices,
        adopt=have,
        adopt_key=lambda v: (
            f"st:{v['enrollment_id']}:{v['fee_structure_id']}"
            if v["kind"] == "regular"
            else f"ob:{v['enrollment_id']}:{v['carried_from_year_id']}"
        ),
    )
    inv_map = await ctx.idmap.load("fee_invoice")
    await ctx.idmap.put_many(
        "fee_invoice", [(d, inv_map[k]) for d, k in invoice_alias.items() if k in inv_map]
    )
    line_items = []
    for sfm, rows in invoice_lines.items():
        if sfm not in inv_ids:
            continue
        line_items.extend((k, {**v, "invoice_id": inv_ids[sfm]}) for k, v in rows)
    await _reset_running_totals(ctx, list(inv_ids.values()))
    line_ids = await ctx.upsert("fee_invoice_line", FeeInvoiceLine, line_items)
    states = {k: LineState(k, v["amount"]) for k, v in line_items}
    for alias, target in line_alias.items():
        if target in line_ids:
            line_ids[alias] = line_ids[target]
            states[alias] = states[target]
    await _payments(ctx, s, sfms, inv_ids, invoice_alias, line_ids, states, line_items)
    await _carry_forward(ctx, opening, inv_ids)


async def _line_rule(ctx: Context, structure_line_id: int) -> dict[str, Any]:
    from app.modules.fees.models import FeeStructureLine

    cache = ctx.cache.setdefault("fine_rules", {})
    if structure_line_id not in cache:
        cache[structure_line_id] = await ctx.session.scalar(
            select(FeeStructureLine.fine_rule).where(FeeStructureLine.id == structure_line_id)
        )
    return dict(cache[structure_line_id] or {"kind": "none"})


async def _enrollment_years(ctx: Context, legacy_students: list[int]) -> dict[int, list[int]]:
    from app.modules.core_students.models import Enrollment

    new_ids = [i for s in legacy_students if (i := await ctx.idmap.get("student", s))]
    out: dict[int, list[int]] = defaultdict(list)
    for student, year in await ctx.session.execute(
        select(Enrollment.student_id, Enrollment.academic_year_id).where(
            Enrollment.student_id.in_(new_ids or [0])
        )
    ):
        out[int(student)].append(int(year))
    return out


async def _existing_invoices(ctx: Context, enrollments: list[int]) -> dict[str, int]:
    from app.modules.fees.models import FeeInvoice

    rows = await ctx.session.execute(
        select(
            FeeInvoice.enrollment_id,
            FeeInvoice.fee_structure_id,
            FeeInvoice.carried_from_year_id,
            FeeInvoice.kind,
            FeeInvoice.id,
        ).where(FeeInvoice.enrollment_id.in_(enrollments or [0]), FeeInvoice.status == "active")
    )
    out = {}
    for e, st, cf, kind, i in rows:
        key = f"st:{e}:{st}" if str(kind) == "regular" else f"ob:{e}:{cf}"
        out[key] = int(i)
    return out


async def _reset_running_totals(ctx: Context, invoice_ids: list[int]) -> None:
    """Zero the running totals before re-deriving them (reruns re-apply every amount)."""
    if invoice_ids:
        await ctx.session.execute(
            text(
                "UPDATE fee_invoice_lines SET paid_amount = 0, discount_amount = 0,"
                " carried_forward_amount = 0 WHERE invoice_id = ANY(:ids)"
            ),
            {"ids": invoice_ids},
        )


async def _payments(
    ctx: Context,
    s: Setup,
    sfms: list[dict[str, Any]],
    inv_ids: dict[str, int],
    invoice_alias: dict[str, str],
    line_ids: dict[str, int],
    states: dict[str, LineState],
    line_items: list[tuple[str, dict[str, Any]]],
) -> None:
    from app.modules.fees.models import (
        FeeDiscountApplication,
        FeeInvoiceLine,
        FeePayment,
        FeePaymentAllocation,
    )

    sfm_ids = [int(m["id"]) for m in sfms]
    deposits = ctx.legacy.query(
        "SELECT id, student_fees_master_id, fee_groups_feetype_id, amount_detail, created_at"
        " FROM student_fees_deposite WHERE student_fees_master_id IN :ids ORDER BY id",
        {"ids": sfm_ids},
    )
    if not deposits:
        await _write_totals(ctx, states, line_ids)
        return
    applied: dict[tuple[int, int], int] = {}
    for a in ctx.legacy.query(
        "SELECT a.student_fees_deposite_id AS dep, a.sub_invoice_id AS inv,"
        " d.fees_discount_id AS discount FROM student_applied_discounts a"
        " JOIN student_fees_discounts d ON d.id = a.student_fees_discount_id"
        " WHERE a.student_fees_deposite_id IN :ids",
        {"ids": [int(d["id"]) for d in deposits]},
    ):
        applied[(int(a["dep"]), int(a["inv"] or 0))] = int(a["discount"] or 0)

    line_meta = dict(line_items)
    inv_of_sfm = {str(m["id"]): m for m in sfms}
    payment_map = await ctx.idmap.load("fee_payment")
    existing_seq: dict[int, int] = {}
    dep_ids = {str(d["id"]) for d in deposits}
    known = [v for k, v in payment_map.items() if k.split("/")[0] in dep_ids]
    if known:
        existing_seq = await pairs(
            ctx, select(FeePayment.id, FeePayment.receipt_seq).where(FeePayment.id.in_(known))
        )

    payments: list[tuple[str, dict[str, Any]]] = []
    fines: list[tuple[str, dict[str, Any]]] = []
    allocations: list[tuple[str, str, Decimal]] = []  # (payment key, line key|fine key, amount)
    discount_apps: dict[tuple[str, int], Decimal] = defaultdict(Decimal)
    for d in deposits:
        dep = int(d["id"])
        sfm = str(d["student_fees_master_id"])
        line_key = f"{sfm}:{d['fee_groups_feetype_id']}"
        owner_sfm = invoice_alias.get(sfm, sfm)
        invoice_id = inv_ids.get(owner_sfm)
        entries = parse_amount_detail(d.get("amount_detail"))
        if entries is None:
            ctx.skip(
                "fee_payment",
                "student_fees_deposite",
                dep,
                "invalid_json",
                "amount_detail is not valid JSON; payments not migrated",
            )
            continue
        if invoice_id is None:
            if entries:
                ctx.skip(
                    "fee_payment",
                    "student_fees_deposite",
                    dep,
                    "missing_parent",
                    "Invoice (student_fees_master) not migrated",
                )
            continue
        m = inv_of_sfm[sfm]
        student = await ctx.idmap.get("student", m["student_id"])
        year = await ctx.idmap.get("academic_year", m["session_id"])
        state = states.get(line_key)
        if state is None and entries:
            ctx.warn(
                "fee_payment",
                "student_fees_deposite",
                dep,
                "line_not_migrated",
                "Fee line not migrated (amount 0 or removed); payments kept unallocated",
            )
        for e in entries:
            pkey = f"{dep}/{e.inv_no}"
            if e.amount < 0 or e.discount < 0 or e.fine < 0:
                ctx.skip(
                    "fee_payment",
                    "student_fees_deposite",
                    pkey,
                    "negative_amount",
                    "Negative amount in amount_detail",
                )
                continue
            paid_on = e.paid_on or cv.to_date(d.get("created_at"))
            if paid_on is None:
                ctx.skip(
                    "fee_payment",
                    "student_fees_deposite",
                    pkey,
                    "missing_date",
                    "Payment has no date",
                )
                continue
            if e.paid_on is None:
                ctx.warn(
                    "fee_payment",
                    "student_fees_deposite",
                    pkey,
                    "date_defaulted",
                    "No payment date; used the deposit row's creation date",
                )
            if e.discount > 0 and state is not None:
                disc = min(e.discount, max(state.open, Decimal("0.00")))
                if disc < e.discount:
                    ctx.warn(
                        "fee_discount_application",
                        "student_fees_deposite",
                        pkey,
                        "discount_capped",
                        "Discount above the line balance; capped",
                    )
                if disc > 0:
                    state.discount += disc
                    discount_id = (
                        await ctx.idmap.get("fee_discount", applied.get((dep, e.inv_no)))
                        or s.adhoc_discount
                    )
                    discount_apps[(line_key, discount_id)] += disc
            total = e.amount + e.fine
            if total <= 0:
                continue  # a discount-only entry: no money moved
            method, source = payment_method(e.mode)
            year_id = year or 0
            seq = existing_seq.get(payment_map.get(pkey, -1))
            if seq is None:
                s.receipt_seq[year_id] = s.receipt_seq.get(year_id, 0) + 1
                seq = s.receipt_seq[year_id]
            payments.append(
                (
                    pkey,
                    {
                        "receipt_no": pkey[:40],
                        "receipt_seq": seq,
                        "academic_year_id": year,
                        "student_id": student,
                        "amount": total,
                        "currency": s.currency,
                        "method": method,
                        "source": source,
                        "status": "completed",
                        "reference": None,
                        "note": (e.description or None),
                        "paid_at": cv.local_to_utc(paid_on, ctx.tz),
                        "collected_by_id": await ctx.idmap.get("user_staff", e.received_by),
                        "provider": None,
                        "provider_payment_id": None,
                        "reversed_at": None,
                        "reversed_by_id": None,
                        "reversal_reason": None,
                    },
                )
            )
            if state is not None and e.amount > 0:
                alloc = min(e.amount, max(state.open, Decimal("0.00")))
                if alloc < e.amount:
                    ctx.warn(
                        "fee_payment",
                        "student_fees_deposite",
                        pkey,
                        "overpaid",
                        f"{e.amount - alloc} above the line balance kept unallocated",
                    )
                if alloc > 0:
                    state.paid += alloc
                    allocations.append((pkey, line_key, alloc))
            if e.fine > 0 and state is not None:
                parent = line_meta.get(state.key, {})
                fines.append(
                    (
                        pkey,
                        {
                            "invoice_id": inv_ids[state.key.split(":")[0]],
                            "kind": "fine",
                            "fee_type_id": parent.get("fee_type_id"),
                            "structure_line_id": None,
                            "parent_line_id": line_ids[state.key],
                            "description": f"Late fine: {parent.get('description', 'fee')}"[:200],
                            "amount": e.fine,
                            "due_date": paid_on,
                            "fine_rule": {"kind": "none"},
                            "fine_as_of": paid_on,
                        },
                    )
                )
                allocations.append((pkey, f"fine:{pkey}", e.fine))
            elif e.fine > 0:
                ctx.warn(
                    "fee_payment",
                    "student_fees_deposite",
                    pkey,
                    "fine_unallocated",
                    "Fine collected on a line that was not migrated; kept unallocated",
                )

    fine_ids = await ctx.upsert("fee_fine_line", FeeInvoiceLine, fines)
    pay_ids = await ctx.upsert("fee_payment", FeePayment, payments)
    rows = []
    merged: dict[tuple[int, int], Decimal] = defaultdict(Decimal)
    for pkey, lkey, amount in allocations:
        line_id = fine_ids.get(pkey) if lkey.startswith("fine:") else line_ids.get(lkey)
        if pkey in pay_ids and line_id:
            merged[(pay_ids[pkey], line_id)] += amount
    for (payment_id, line_id), amount in merged.items():
        rows.append({"payment_id": payment_id, "invoice_line_id": line_id, "amount": amount})
    if pay_ids:
        # Reruns: drop allocations of these payments that no longer apply, then upsert.
        await ctx.session.execute(
            text("DELETE FROM fee_payment_allocations WHERE payment_id = ANY(:p)"),
            {"p": list(pay_ids.values())},
        )
    await upsert_rows(
        ctx, FeePaymentAllocation.__table__, rows, ["payment_id", "invoice_line_id"], ["amount"]
    )
    ctx.count("fee_payment_allocation", "upserted", len(rows))
    apps = [
        {
            "invoice_line_id": line_ids[lk],
            "fee_discount_id": did,
            "amount": amount,
            "applied_by_id": None,
        }
        for (lk, did), amount in discount_apps.items()
        if lk in line_ids and amount > 0
    ]
    await upsert_rows(
        ctx,
        FeeDiscountApplication.__table__,
        apps,
        ["invoice_line_id", "fee_discount_id"],
        ["amount"],
    )
    ctx.count("fee_discount_application", "upserted", len(apps))
    for key, fine_id in fine_ids.items():
        fine_amount = dict(fines)[key]["amount"]
        states[f"fine:{key}"] = LineState(f"fine:{key}", fine_amount, paid=fine_amount)
        line_ids[f"fine:{key}"] = fine_id
    await _write_totals(ctx, states, line_ids)


async def _write_totals(
    ctx: Context, states: dict[str, LineState], line_ids: dict[str, int]
) -> None:
    rows = {}
    for key, st in states.items():
        line_id = line_ids.get(key)
        if line_id is not None:
            rows[line_id] = {"lid": line_id, "paid": st.paid, "disc": st.discount}
    if rows:
        stmt = text(
            "UPDATE fee_invoice_lines SET paid_amount = :paid, discount_amount = :disc,"
            " updated_at = now() WHERE id = :lid"
        ).bindparams(bindparam("paid"), bindparam("disc"), bindparam("lid"))
        await ctx.session.execute(stmt, list(rows.values()))


async def _carry_forward(
    ctx: Context, opening: dict[str, tuple[int, int, int]], inv_ids: dict[str, int]
) -> None:
    """Mark each carried balance on the source year's open lines (oldest due date first)."""
    for sfm, (student, from_year, _to_year) in opening.items():
        if sfm not in inv_ids:
            continue
        amount = await ctx.session.scalar(
            text(
                "SELECT amount FROM fee_invoice_lines"
                " WHERE invoice_id = :i AND kind = 'opening_balance'"
            ),
            {"i": inv_ids[sfm]},
        )
        remaining = Decimal(amount or 0)
        rows = await ctx.session.execute(
            text(
                "SELECT l.id,"
                " l.amount - l.discount_amount - l.paid_amount - l.carried_forward_amount"
                " FROM fee_invoice_lines l JOIN fee_invoices i ON i.id = l.invoice_id"
                " WHERE i.student_id = :s AND i.academic_year_id = :y AND i.status = 'active'"
                " AND l.kind <> 'fine'"
                " AND l.amount - l.discount_amount - l.paid_amount - l.carried_forward_amount > 0"
                " ORDER BY l.due_date, l.id"
            ),
            {"s": student, "y": from_year},
        )
        for line_id, balance in rows:
            if remaining <= 0:
                break
            take = min(Decimal(balance), remaining)
            await ctx.session.execute(
                text(
                    "UPDATE fee_invoice_lines SET carried_forward_amount ="
                    " carried_forward_amount + :t WHERE id = :i"
                ),
                {"t": take, "i": line_id},
            )
            remaining -= take
        if remaining > 0:
            ctx.warn(
                "fee_invoice",
                "student_fees_master",
                sfm,
                "carried_exceeds_balance",
                f"{remaining} carried forward exceeds the previous year's open balance",
            )


async def _advance_receipt_sequences(ctx: Context) -> None:
    await ctx.session.execute(
        text(
            "INSERT INTO fee_receipt_sequences (academic_year_id, last_value)"
            " SELECT academic_year_id, MAX(receipt_seq) FROM fee_payments GROUP BY academic_year_id"
            " ON CONFLICT (academic_year_id) DO UPDATE"
            " SET last_value = GREATEST(fee_receipt_sequences.last_value, EXCLUDED.last_value),"
            " updated_at = now()"
        )
    )
