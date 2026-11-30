"""``migrate verify``: row-count and money reconciliation between legacy and target.

New-side figures are restricted to rows reached through ``legacy_id_map``, so data created
directly in the rewrite never distorts the comparison. Money is compared exactly (Decimal);
legacy floats are rounded half-up to cents the same way the migration does.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from smartschool_migration import convert as cv
from smartschool_migration.config import MigrationSettings
from smartschool_migration.legacy import LegacyDB
from smartschool_migration.steps.fees import parse_amount_detail
from smartschool_migration.target import make_engine

ZERO = Decimal("0.00")


@dataclass
class Check:
    group: str
    name: str
    legacy: Any
    new: Any
    ok: bool
    note: str = ""


@dataclass
class VerifyResult:
    checks: list[Check] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(c.ok for c in self.checks)

    def add(self, group: str, name: str, legacy: Any, new: Any, note: str = "") -> None:
        self.checks.append(Check(group, name, legacy, new, legacy == new, note))


# (entity in legacy_id_map, legacy table, WHERE on the legacy table)
COVERAGE = (
    ("class", "classes", ""),
    ("section", "sections", ""),
    ("subject", "subjects", ""),
    ("subject_group", "subject_groups", ""),
    ("department", "department", ""),
    ("designation", "staff_designation", ""),
    ("staff", "staff", ""),
    ("student", "students", ""),
    ("enrollment", "student_session", ""),
    ("user", "users", ""),
    ("exam", "exam_group_class_batch_exams", ""),
    ("exam_student", "exam_group_class_batch_exam_students", ""),
    ("fee_invoice", "student_fees_master", ""),
    ("income", "income", ""),
    ("expense", "expenses", ""),
    ("payslip", "staff_payslip", ""),
    ("student_leave", "student_applyleave", ""),
)


async def _mapped(session: AsyncSession, entity: str) -> int:
    return int(
        await session.scalar(
            text("SELECT count(*) FROM legacy_id_map WHERE entity = :e"), {"e": entity}
        )
        or 0
    )


async def _errors(session: AsyncSession, entity: str) -> int:
    return int(
        await session.scalar(
            text(
                "SELECT count(DISTINCT legacy_id) FROM legacy_migration_issues"
                " WHERE entity = :e AND severity = 'error' AND legacy_id IS NOT NULL"
            ),
            {"e": entity},
        )
        or 0
    )


async def verify(settings: MigrationSettings) -> VerifyResult:
    legacy = LegacyDB(settings.legacy_mysql_url.get_secret_value())
    engine = make_engine(settings.target_database_url.get_secret_value())
    out = VerifyResult()
    try:
        async with AsyncSession(engine) as session:
            await _coverage(out, legacy, session)
            await _students_per_class(out, legacy, session)
            await _fees(out, legacy, session)
            await _finance(out, legacy, session)
            await _payroll(out, legacy, session)
            await _attendance_and_marks(out, legacy, session)
    finally:
        legacy.close()
        await engine.dispose()
    return out


async def _coverage(out: VerifyResult, legacy: LegacyDB, session: AsyncSession) -> None:
    for entity, table, where in COVERAGE:
        total = legacy.count(table, where)
        mapped = await _mapped(session, entity)
        errors = await _errors(session, entity)
        out.add(
            "rows",
            f"{table} -> {entity}",
            total,
            mapped + errors,
            f"mapped {mapped} + skipped {errors} (see `migrate report`)" if errors else "",
        )


async def _students_per_class(out: VerifyResult, legacy: LegacyDB, session: AsyncSession) -> None:
    rows = legacy.query(
        "SELECT se.session AS y, c.class AS c, s.section AS s,"
        " COUNT(DISTINCT ss.student_id) AS n FROM student_session ss"
        " JOIN sessions se ON se.id = ss.session_id JOIN classes c ON c.id = ss.class_id"
        " JOIN sections s ON s.id = ss.section_id GROUP BY se.session, c.class, s.section"
    )
    old = {
        (
            str(r["y"]).strip().lower(),
            str(r["c"]).strip().lower()[:50],
            str(r["s"]).strip().lower()[:50],
        ): int(r["n"])
        for r in rows
    }
    new_rows = await session.execute(
        text(
            "SELECT lower(ay.name), lower(cl.name), lower(sec.name), count(DISTINCT e.student_id)"
            " FROM enrollments e"
            " JOIN legacy_id_map m ON m.entity = 'enrollment' AND m.new_id = e.id"
            " JOIN academic_years ay ON ay.id = e.academic_year_id"
            " JOIN class_sections cs ON cs.id = e.class_section_id"
            " JOIN classes cl ON cl.id = cs.class_id JOIN sections sec ON sec.id = cs.section_id"
            " GROUP BY 1, 2, 3"
        )
    )
    new = {(y, c, s): int(n) for y, c, s, n in new_rows}
    for key in sorted(set(old) | set(new)):
        out.add(
            "students per class",
            " / ".join(key),
            old.get(key, 0),
            new.get(key, 0),
            "multi-class enrolments are merged into one class"
            if old.get(key) != new.get(key)
            else "",
        )


def _legacy_fee_figures(
    legacy: LegacyDB,
) -> tuple[dict[str, Decimal], dict[str, Decimal], dict[str, Decimal], dict[str, Decimal]]:
    """Per session: collected (amount + fine), fines, discounts, outstanding (per line >= 0)."""
    collected: dict[str, Decimal] = defaultdict(Decimal)
    fines: dict[str, Decimal] = defaultdict(Decimal)
    discounts: dict[str, Decimal] = defaultdict(Decimal)
    paid_line: dict[tuple[int, int], Decimal] = defaultdict(Decimal)
    last = -1
    while True:
        rows = legacy.query(
            "SELECT d.id, d.student_fees_master_id AS sfm, d.fee_groups_feetype_id AS fgt,"
            " d.amount_detail, se.session FROM student_fees_deposite d"
            " JOIN student_fees_master m ON m.id = d.student_fees_master_id"
            " JOIN student_session ss ON ss.id = m.student_session_id"
            " JOIN sessions se ON se.id = ss.session_id"
            " WHERE d.student_transport_fee_id IS NULL AND d.id > :last ORDER BY d.id LIMIT 2000",
            {"last": last},
        )
        if not rows:
            break
        last = int(rows[-1]["id"])
        for r in rows:
            entries = parse_amount_detail(r["amount_detail"]) or []
            year = str(r["session"]).strip().lower()
            for e in entries:
                collected[year] += e.amount + e.fine
                fines[year] += e.fine
                discounts[year] += e.discount
                paid_line[(int(r["sfm"]), int(r["fgt"] or 0))] += e.amount + e.discount
    outstanding: dict[str, Decimal] = defaultdict(Decimal)
    masters = legacy.query(
        "SELECT m.id, m.is_system, m.amount, m.fee_session_group_id AS fsg, se.session,"
        " m.student_session_id AS ss, g.is_system AS group_system FROM student_fees_master m"
        " JOIN student_session ss ON ss.id = m.student_session_id"
        " JOIN sessions se ON se.id = ss.session_id"
        " JOIN fee_session_groups f ON f.id = m.fee_session_group_id"
        " JOIN fee_groups g ON g.id = f.fee_groups_id"
    )
    lines: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for f in legacy.all("fee_groups_feetype", ["id", "fee_session_group_id", "amount"]):
        lines[int(f["fee_session_group_id"] or 0)].append(f)
    # The same group assigned twice to one enrolment is one invoice in the rewrite (the
    # migration merges it): fold duplicates and their payments into the first master.
    first: dict[tuple[Any, ...], int] = {}
    for m in sorted(masters, key=lambda r: int(r["id"])):
        system = int(m["is_system"] or 0) or int(m["group_system"] or 0)
        key = (m["ss"], "ob" if system else m["fsg"])
        canonical = first.setdefault(key, int(m["id"]))
        if canonical != int(m["id"]):
            for (sfm, fgt), value in list(paid_line.items()):
                if sfm == int(m["id"]):
                    paid_line[(canonical, fgt)] += value
                    del paid_line[(sfm, fgt)]
            m["duplicate"] = True
    for m in masters:
        if m.get("duplicate"):
            continue
        year = str(m["session"]).strip().lower()
        system = int(m["is_system"] or 0) or int(m["group_system"] or 0)
        fsg_lines = lines.get(int(m["fsg"] or 0), [])
        if system:
            amount = cv.money(m["amount"])
            if amount <= 0:
                continue
            paid = sum((paid_line.get((int(m["id"]), int(f["id"])), ZERO) for f in fsg_lines), ZERO)
            outstanding[year] += max(amount - paid, ZERO)
            continue
        for f in fsg_lines:
            amount = cv.money(f["amount"])
            if amount <= 0:
                continue
            paid = paid_line.get((int(m["id"]), int(f["id"])), ZERO)
            outstanding[year] += max(amount - paid, ZERO)
    return collected, fines, discounts, outstanding


async def _fees(out: VerifyResult, legacy: LegacyDB, session: AsyncSession) -> None:
    if not legacy.has_table("student_fees_deposite"):
        return
    collected, fines, discounts, outstanding = _legacy_fee_figures(legacy)
    new_collected = {
        y: Decimal(v)
        for y, v in await session.execute(
            text(
                "SELECT lower(ay.name), sum(p.amount) FROM fee_payments p"
                " JOIN legacy_id_map m ON m.entity = 'fee_payment' AND m.new_id = p.id"
                " JOIN academic_years ay ON ay.id = p.academic_year_id"
                " WHERE p.status = 'completed' GROUP BY 1"
            )
        )
    }
    line_rows = await session.execute(
        text(
            "SELECT lower(ay.name),"
            " sum(CASE WHEN l.kind <> 'fine' THEN l.amount - l.discount_amount - l.paid_amount"
            " ELSE 0 END),"
            " sum(CASE WHEN l.kind = 'fine' THEN l.amount ELSE 0 END),"
            " sum(l.discount_amount)"
            " FROM fee_invoice_lines l JOIN fee_invoices i ON i.id = l.invoice_id"
            " JOIN (SELECT DISTINCT new_id FROM legacy_id_map WHERE entity = 'fee_invoice') m"
            " ON m.new_id = i.id"
            " JOIN academic_years ay ON ay.id = i.academic_year_id"
            " WHERE i.status = 'active' GROUP BY 1"
        )
    )
    new_outstanding, new_fines, new_discounts = {}, {}, {}
    for y, bal, fine, disc in line_rows:
        new_outstanding[y] = Decimal(bal or 0)
        new_fines[y] = Decimal(fine or 0)
        new_discounts[y] = Decimal(disc or 0)
    years = sorted(set(collected) | set(new_collected) | set(outstanding) | set(new_outstanding))
    for y in years:
        out.add(
            "fees",
            f"{y}: collected (amount + fine)",
            _m(collected.get(y)),
            _m(new_collected.get(y)),
        )
        out.add("fees", f"{y}: fines collected", _m(fines.get(y)), _m(new_fines.get(y)))
        out.add(
            "fees",
            f"{y}: discounts",
            _m(discounts.get(y)),
            _m(new_discounts.get(y)),
            "capped discounts differ (see report)",
        )
        out.add(
            "fees",
            f"{y}: outstanding (before carry-forward)",
            _m(outstanding.get(y)),
            _m(new_outstanding.get(y)),
        )
    transport = Decimal("0.00")
    for r in legacy.query(
        "SELECT amount_detail FROM student_fees_deposite WHERE student_transport_fee_id IS NOT NULL"
    ):
        transport += sum(
            (e.amount + e.fine for e in parse_amount_detail(r["amount_detail"]) or []), ZERO
        )
    if transport:
        out.checks.append(
            Check(
                "fees",
                "transport fees collected (not migrated)",
                _m(transport),
                "-",
                True,
                "no transport module in the rewrite yet",
            )
        )


def _m(value: Decimal | None) -> str:
    return f"{(value or ZERO).quantize(Decimal('0.01'))}"


async def _finance(out: VerifyResult, legacy: LegacyDB, session: AsyncSession) -> None:
    for table, entity, new_table in (
        ("income", "income", "incomes"),
        ("expenses", "expense", "expenses"),
    ):
        if not legacy.has_table(table):
            continue
        rows = legacy.query(
            f"SELECT amount FROM {table} WHERE COALESCE(is_deleted, 'no') <> 'yes' AND amount > 0"
        )
        old = sum((cv.money(r["amount"]) for r in rows), ZERO)
        new = await session.scalar(
            text(
                f"SELECT COALESCE(sum(t.amount), 0) FROM {new_table} t"
                " JOIN legacy_id_map m ON m.entity = :e AND m.new_id = t.id"
                " WHERE t.deleted_at IS NULL"
            ),
            {"e": entity},
        )
        out.add("finance", f"{table} total (not deleted)", _m(old), _m(Decimal(new or 0)))


async def _payroll(out: VerifyResult, legacy: LegacyDB, session: AsyncSession) -> None:
    if not legacy.has_table("staff_payslip"):
        return
    old: dict[str, Decimal] = defaultdict(Decimal)
    for r in legacy.query("SELECT year, net_salary FROM staff_payslip"):
        old[str(r["year"]).strip()] += cv.money(r["net_salary"])
    new = {
        str(y): Decimal(v)
        for y, v in await session.execute(
            text(
                "SELECT p.year, sum(p.net) FROM payslips p"
                " JOIN legacy_id_map m ON m.entity = 'payslip' AND m.new_id = p.id GROUP BY 1"
            )
        )
    }
    for y in sorted(set(old) | set(new)):
        out.add("payroll", f"{y}: net salary", _m(old.get(y)), _m(new.get(y)))


async def _attendance_and_marks(out: VerifyResult, legacy: LegacyDB, session: AsyncSession) -> None:
    if legacy.has_table("student_attendences"):
        old = legacy.scalar(
            "SELECT COUNT(*) FROM (SELECT DISTINCT student_session_id, date"
            " FROM student_attendences WHERE date IS NOT NULL) x"
        )
        new = await session.scalar(
            text(
                "SELECT count(*) FROM student_attendances a"
                " WHERE a.period_id IS NULL AND a.enrollment_id IN"
                " (SELECT DISTINCT new_id FROM legacy_id_map WHERE entity = 'enrollment')"
            )
        )
        out.add(
            "attendance",
            "student days (distinct enrolment/date)",
            int(old or 0),
            int(new or 0),
            "multi-class merges collapse days",
        )
    if legacy.has_table("staff_attendance"):
        old = legacy.scalar(
            "SELECT COUNT(*) FROM (SELECT DISTINCT staff_id, date FROM staff_attendance) x"
        )
        new = await session.scalar(
            text(
                "SELECT count(*) FROM staff_attendance a WHERE a.staff_id IN"
                " (SELECT new_id FROM legacy_id_map WHERE entity = 'staff')"
            )
        )
        out.add("attendance", "staff days", int(old or 0), int(new or 0))
    if legacy.has_table("exam_group_exam_results"):
        old = legacy.count("exam_group_exam_results")
        new = await session.scalar(
            text(
                "SELECT count(*) FROM exam_marks k WHERE k.exam_student_id IN"
                " (SELECT new_id FROM legacy_id_map WHERE entity = 'exam_student')"
            )
        )
        errors = await _errors(session, "exam_mark")
        out.add(
            "exams",
            "marks",
            old,
            int(new or 0) + errors,
            f"migrated {int(new or 0)} + skipped {errors}" if errors else "",
        )
