"""End-to-end: synthetic legacy MySQL -> fresh Postgres, then reconcile, rerun, dry run.

Tests run in file order and share one migrated target (session fixtures in conftest).
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from smartschool_migration import config as config_module
from smartschool_migration.cli import app
from smartschool_migration.report import write_report
from smartschool_migration.runner import MigrationError, run_migration
from smartschool_migration.verify import verify
from tests.conftest import LEGACY_URL, TARGET_URL, migration_settings
from tests.fixtures.legacy_fixture import PLAINTEXT_PASSWORD_PREFIX, SESSION_A, SESSION_B, Facts

YEAR = {SESSION_A: "2024-25", SESSION_B: "2025-26"}

SNAPSHOT_SQL = {
    "academic_years": "SELECT count(*) FROM academic_years",
    "classes": "SELECT count(*) FROM classes",
    "class_sections": "SELECT count(*) FROM class_sections",
    "subjects": "SELECT count(*) FROM subjects",
    "staff": "SELECT count(*) FROM staff",
    "students": "SELECT count(*) FROM students",
    "guardians": "SELECT count(*) FROM guardians",
    "student_guardians": "SELECT count(*) FROM student_guardians",
    "enrollments": "SELECT count(*) FROM enrollments",
    "users": "SELECT count(*) FROM users",
    "roles": "SELECT count(*) FROM roles",
    "role_permissions": "SELECT count(*) FROM role_permissions",
    "student_attendances": "SELECT count(*) FROM student_attendances",
    "staff_attendance": "SELECT count(*) FROM staff_attendance",
    "attendance_types": "SELECT count(*) FROM attendance_types",
    "staff_attendance_types": "SELECT count(*) FROM staff_attendance_types",
    "grading_scales": "SELECT count(*) FROM grading_scales",
    "fee_types": "SELECT count(*) FROM fee_types",
    "fee_groups": "SELECT count(*) FROM fee_groups",
    "fee_discounts": "SELECT count(*) FROM fee_discounts",
    "fee_structure_lines": "SELECT count(*) FROM fee_structure_lines",
    "departments": "SELECT count(*) FROM departments",
    "class_teachers": "SELECT count(*) FROM class_teachers",
    "subject_groups": "SELECT count(*) FROM subject_groups",
    "income_heads": "SELECT count(*) FROM income_heads",
    "mark_divisions": "SELECT count(*) FROM mark_divisions",
    "exam_students": "SELECT count(*) FROM exam_students",
    "exam_subjects": "SELECT count(*) FROM exam_subjects",
    "exam_marks": "SELECT count(*) FROM exam_marks",
    "grading_bands": "SELECT count(*) FROM grading_bands",
    "fee_structures": "SELECT count(*) FROM fee_structures",
    "fee_invoices": "SELECT count(*) FROM fee_invoices",
    "fee_invoice_lines": "SELECT count(*) FROM fee_invoice_lines",
    "fee_payments": "SELECT count(*) FROM fee_payments",
    "fee_payment_allocations": "SELECT count(*) FROM fee_payment_allocations",
    "fee_discount_applications": "SELECT count(*) FROM fee_discount_applications",
    "payments_total": "SELECT sum(amount) FROM fee_payments",
    "allocated_total": "SELECT sum(amount) FROM fee_payment_allocations",
    "line_totals": "SELECT sum(paid_amount) || '/' || sum(discount_amount) || '/'"
    " || sum(carried_forward_amount) FROM fee_invoice_lines",
    "receipts": "SELECT string_agg(receipt_no || '#' || receipt_seq, ',' ORDER BY receipt_no)"
    " FROM fee_payments",
    "receipt_sequences": "SELECT string_agg(academic_year_id || ':' || last_value, ','"
    " ORDER BY academic_year_id) FROM fee_receipt_sequences",
    "incomes": "SELECT count(*) FROM incomes",
    "expenses": "SELECT count(*) FROM expenses",
    "payslips": "SELECT count(*) FROM payslips",
    "payslip_lines": "SELECT count(*) FROM payslip_lines",
    "templates": "SELECT count(*) FROM notification_templates",
    "leave": "SELECT count(*) FROM student_leave_requests",
    "id_map": "SELECT count(*) FROM legacy_id_map",
}


async def snapshot(db: Any) -> dict[str, Any]:
    return {k: await db.one(sql) for k, sql in SNAPSHOT_SQL.items()}


# --- structure ------------------------------------------------------------------------------


async def test_first_run_completes(first_run: Any) -> None:
    assert first_run.run_id > 0
    assert first_run.timezone == "Asia/Kolkata"  # from legacy sch_settings
    assert first_run.steps[0] == "settings"
    assert first_run.stats["students"]["student"]["inserted"] == 48


async def test_settings_and_academics(first_run: Any, db: Any) -> None:
    names = [r[0] for r in await db.all("SELECT name FROM academic_years ORDER BY start_date")]
    assert {"2024-25", "2025-26"} <= set(names)
    row = (await db.all("SELECT start_date, end_date FROM academic_years WHERE name = '2024-25'"))[
        0
    ]
    assert (str(row[0]), str(row[1])) == ("2024-04-01", "2025-03-31")
    settings = (
        await db.all(
            "SELECT s.timezone, s.name, y.name FROM school_settings s"
            " JOIN academic_years y ON y.id = s.current_academic_year_id"
        )
    )[0]
    assert tuple(settings) == ("Asia/Kolkata", "Green Valley School", "2025-26")
    # "class 1" duplicated "Class 1": merged, both legacy ids map to the same class
    assert await db.one("SELECT count(*) FROM classes") == 4
    assert (
        await db.one("SELECT count(DISTINCT new_id) FROM legacy_id_map WHERE entity = 'class'") == 4
    )
    assert await db.one("SELECT count(*) FROM legacy_id_map WHERE entity = 'class'") == 5
    # duplicate subject code dropped on the second subject
    assert await db.one("SELECT code FROM subjects WHERE name = 'Art'") is None
    assert await db.one("SELECT count(*) FROM subject_group_class_sections") == 16


async def test_students_families_enrollments(first_run: Any, db: Any, facts: Facts) -> None:
    assert await db.one("SELECT count(*) FROM students") == facts.students
    assert await db.one("SELECT count(*) FROM guardians") == facts.families
    # siblings share one family record
    sizes = await db.all(
        "SELECT guardian_id, count(*) FROM student_guardians GROUP BY guardian_id"
        " HAVING count(*) > 1"
    )
    assert sorted(n for _, n in sizes) == [2, 2, 2, 2, 2, 3, 3]
    # one enrollment per student per year; multi-class row merged (mapped to the same id)
    legacy_rows = facts.student_sessions
    assert await db.one("SELECT count(*) FROM enrollments") == legacy_rows - facts.multi_class_rows
    assert (
        await db.one("SELECT count(*) FROM legacy_id_map WHERE entity = 'enrollment'")
        == legacy_rows
    )
    statuses = dict(await db.all("SELECT status, count(*) FROM enrollments GROUP BY status"))
    assert statuses["alumni"] == 2
    assert statuses["left"] == 3
    assert statuses["promoted"] > 30
    # roll numbers only on the latest enrollment, unique per class-section/year
    assert (
        await db.one(
            "SELECT count(*) FROM enrollments e JOIN academic_years y ON y.id = e.academic_year_id"
            " WHERE e.roll_no IS NOT NULL AND y.name = '2024-25' AND e.status = 'promoted'"
        )
        == 0
    )
    # duplicate admission number -> generated, disabled student carries its reason
    assert await db.one("SELECT count(*) FROM students WHERE admission_no LIKE 'LEGACY-%'") == 1
    disabled = (
        await db.all(
            "SELECT s.is_active, r.name, s.disabled_reason, s.disabled_at FROM students s"
            " JOIN disable_reasons r ON r.id = s.disable_reason_id"
        )
    )[0]
    assert disabled[0] is False and disabled[1] == "Transferred" and disabled[2] == "Moved city"
    # 2025-08-01 00:00 Asia/Kolkata = 2025-07-31 18:30 UTC
    assert disabled[3].isoformat().startswith("2025-07-31T18:30")
    assert await db.one("SELECT count(*) FROM students WHERE custom_fields ? 'bus_stop'") == 48


async def test_staff_roles_and_logins(first_run: Any, db: Any, facts: Facts) -> None:
    assert await db.one("SELECT count(*) FROM staff") == facts.staff
    assert await db.one("SELECT count(*) FROM staff WHERE email IS NULL") == 1  # dup email
    roles = dict(
        await db.all(
            "SELECT s.employee_id, r.name FROM users u JOIN staff s ON s.id = u.staff_id"
            " JOIN roles r ON r.id = u.role_id"
        )
    )
    assert roles["9000"] == "Super Admin" and roles["T001"] == "Teacher"
    assert roles["A001"] == "Accountant" and roles["C001"] == "Coordinator"
    keys = {
        r[0]
        for r in await db.all(
            "SELECT p.resource || ':' || p.action FROM role_permissions rp"
            " JOIN permissions p ON p.id = rp.permission_id JOIN roles r ON r.id = rp.role_id"
            " WHERE r.name = 'Coordinator'"
        )
    }
    assert {"student:view", "student:add", "student_attendance:edit"} <= keys
    assert "student:delete" not in keys
    counts = dict(await db.all("SELECT user_type, count(*) FROM users GROUP BY user_type"))
    assert counts["student"] == facts.student_logins
    assert counts["parent"] == facts.parent_logins  # the orphan parent login is skipped
    # parent login sees every child of the family
    assert (
        await db.one(
            "SELECT max(n) FROM (SELECT count(*) AS n FROM users u JOIN student_guardians sg"
            " ON sg.guardian_id = u.guardian_id WHERE u.user_type = 'parent'"
            " GROUP BY u.id) x"
        )
        == 3
    )
    assert (
        await db.one(
            "SELECT u.is_active FROM users u JOIN staff s ON s.id = u.staff_id"
            " WHERE s.employee_id = 'T003'"
        )
        is False
    )


async def test_passwords_are_never_migrated(first_run: Any, db: Any, facts: Facts) -> None:
    # student/parent accounts are locked until a set-password link is used
    assert (
        await db.one(
            "SELECT count(*) FROM users u JOIN legacy_id_map m ON m.new_id = u.id"
            " AND m.entity = 'user' WHERE NOT u.must_change_password"
        )
        == 0
    )
    # staff keep their legacy bcrypt hash (the backend verifies bcrypt and re-hashes to
    # argon2 on the next login), so they need no set-password link
    staff_hashes = [
        r[0]
        for r in await db.all(
            "SELECT u.password_hash FROM users u JOIN legacy_id_map m ON m.new_id = u.id"
            " AND m.entity = 'user_staff'"
        )
    ]
    assert staff_hashes and all(h.startswith("$2") for h in staff_hashes)
    hashes = [r[0] for r in await db.all("SELECT password_hash FROM users")]
    assert all(h.startswith(("$argon2", "$2")) for h in hashes)
    # no legacy plain-text password anywhere in the target
    rows: list[Any] = []
    for sql in (
        "SELECT username, password_hash, email FROM users",
        "SELECT message, legacy_id FROM legacy_migration_issues",
        "SELECT options::text, summary::text FROM legacy_migration_runs",
        "SELECT action, changes::text FROM audit_logs",
    ):
        rows.extend(await db.all(sql))
    dump = " ".join(str(r) for r in rows)
    assert PLAINTEXT_PASSWORD_PREFIX not in dump
    assert facts.plaintext_passwords and all(p not in dump for p in facts.plaintext_passwords)
    assert "legacy_migration" in dump  # one audit entry per run


# --- money ------------------------------------------------------------------------------------


async def test_fee_payments_reconcile(first_run: Any, db: Any, facts: Facts) -> None:
    per_year = dict(
        await db.all(
            "SELECT y.name, sum(p.amount) FROM fee_payments p"
            " JOIN academic_years y ON y.id = p.academic_year_id GROUP BY y.name"
        )
    )
    for session, amount in facts.collected.items():
        assert per_year[YEAR[session]] == amount
    assert await db.one("SELECT count(*) FROM fee_payments") == facts.payment_entries
    receipts = {r[0] for r in await db.all("SELECT receipt_no FROM fee_payments")}
    assert receipts == set(facts.receipts)  # "<deposit id>/<inv_no>" preserved
    # gap-free sequence per year, and the counter continues after the migrated receipts
    for (year_id,) in await db.all("SELECT DISTINCT academic_year_id FROM fee_payments"):
        seqs = [
            r[0]
            for r in await db.all(
                "SELECT receipt_seq FROM fee_payments WHERE academic_year_id = :y"
                " ORDER BY receipt_seq",
                y=year_id,
            )
        ]
        assert seqs == list(range(1, len(seqs) + 1))
        last = await db.one(
            "SELECT last_value FROM fee_receipt_sequences WHERE academic_year_id = :y", y=year_id
        )
        assert last == len(seqs)
    # payment = allocations + unallocated; only the overpaid entry leaves money unallocated
    unallocated = await db.all(
        "SELECT p.receipt_no, p.amount - COALESCE(sum(a.amount), 0) FROM fee_payments p"
        " LEFT JOIN fee_payment_allocations a ON a.payment_id = p.id GROUP BY p.id"
        " HAVING p.amount - COALESCE(sum(a.amount), 0) <> 0"
    )
    assert [u[1] for u in unallocated] == [Decimal("70.00")]
    # fines are posted fine lines paid by the same payment
    fines = await db.one("SELECT sum(amount) FROM fee_invoice_lines WHERE kind = 'fine'")
    assert fines == sum(facts.fines.values())
    assert (
        await db.one(
            "SELECT count(*) FROM fee_invoice_lines WHERE kind = 'fine' AND paid_amount <> amount"
        )
        == 0
    )
    # running totals equal the allocation/discount rows
    assert (
        await db.one(
            "SELECT count(*) FROM fee_invoice_lines l WHERE l.paid_amount <> COALESCE((SELECT"
            " sum(a.amount) FROM fee_payment_allocations a WHERE a.invoice_line_id = l.id), 0)"
            " OR l.discount_amount <> COALESCE((SELECT sum(d.amount) FROM"
            " fee_discount_applications d WHERE d.invoice_line_id = l.id), 0)"
        )
        == 0
    )
    methods = {
        r[0] for r in await db.all("SELECT DISTINCT method || '/' || source FROM fee_payments")
    }
    assert {"cash/counter", "online/online", "bank_transfer/offline"} <= methods
    # dates: local noon of the legacy date, stored in UTC (Asia/Kolkata = UTC+5:30)
    assert (
        await db.one(
            "SELECT count(*) FROM fee_payments WHERE"
            " to_char(paid_at AT TIME ZONE 'UTC', 'HH24:MI') <> '06:30'"
        )
        == 0
    )
    adhoc = await db.one(
        "SELECT count(*) FROM fee_discount_applications a JOIN fee_discounts d"
        " ON d.id = a.fee_discount_id WHERE d.code = 'LEGACY-ADHOC'"
    )
    coded = await db.one(
        "SELECT count(*) FROM fee_discount_applications a JOIN fee_discounts d"
        " ON d.id = a.fee_discount_id WHERE d.code = 'SIB10'"
    )
    assert adhoc > 0 and coded > 0


async def test_structures_and_carry_forward(first_run: Any, db: Any, facts: Facts) -> None:
    # Class Fees priced per class that had students (2024-25: 4 classes, 2025-26: 4) + Admission
    assert await db.one("SELECT count(*) FROM fee_structures") == 10
    rule = await db.one(
        "SELECT l.fine_rule::text FROM fee_structure_lines l JOIN fee_types t ON t.id ="
        " l.fee_type_id WHERE t.code = 'TUI' AND l.amount = 1000"
    )
    assert '"kind": "fixed"' in rule
    assert await db.one("SELECT count(*) FROM fee_types WHERE code = 'PSB'") == 0  # system type
    opening = await db.all(
        "SELECT i.student_id, l.amount, cy.name FROM fee_invoices i"
        " JOIN fee_invoice_lines l ON l.invoice_id = i.id"
        " JOIN academic_years cy ON cy.id = i.carried_from_year_id"
        " WHERE i.kind = 'opening_balance'"
    )
    assert len(opening) == len(facts.carried)
    assert sum(r[1] for r in opening) == sum(facts.carried.values())
    assert {r[2] for r in opening} == {"2024-25"}
    carried = await db.one("SELECT sum(carried_forward_amount) FROM fee_invoice_lines")
    assert carried == sum(facts.carried.values())
    # carried students have nothing left open in 2024-25
    open_after = await db.one(
        "SELECT sum(l.amount - l.discount_amount - l.paid_amount - l.carried_forward_amount)"
        " FROM fee_invoice_lines l JOIN fee_invoices i ON i.id = l.invoice_id"
        " JOIN academic_years y ON y.id = i.academic_year_id WHERE y.name = '2024-25'"
        " AND i.student_id IN (SELECT student_id FROM fee_invoices WHERE kind = 'opening_balance')"
    )
    assert open_after == 0


async def test_attendance_exams_payroll_finance(first_run: Any, db: Any, facts: Facts) -> None:
    assert await db.one("SELECT count(*) FROM student_attendances") == facts.attendance_days
    # the duplicate legacy day keeps the last record
    assert await db.one("SELECT count(*) FROM student_attendances WHERE remark = 'corrected'") == 1
    assert (
        await db.one("SELECT count(*) FROM attendance_types WHERE code = 'late_with_excuse'") == 1
    )
    assert (
        await db.one(
            "SELECT count(*) FROM student_attendances a JOIN attendance_types t"
            " ON t.id = a.attendance_type_id WHERE t.code = 'absent' AND a.in_time IS NOT NULL"
        )
        == 0
    )
    assert await db.one("SELECT count(*) FROM student_leave_requests") == 3
    assert await db.one("SELECT count(*) FROM staff_attendance") == 30
    assert await db.one("SELECT count(*) FROM exam_marks") == facts.marks
    assert await db.one("SELECT count(*) FROM exam_marks WHERE status = 'absent'") > 0
    assert (
        await db.one(
            "SELECT count(*) FROM exam_marks WHERE status = 'absent' AND marks IS NOT NULL"
        )
        == 0
    )
    bands = await db.all("SELECT grade, min_percent, max_percent FROM grading_bands ORDER BY 2")
    assert bands[-1][0] == "A+" and bands[-1][1] == Decimal("90.00")
    assert await db.one("SELECT exam_type FROM exam_groups") == "marks"
    assert await db.one("SELECT sum(net) FROM payslips") == facts.payroll_net
    assert dict(await db.all("SELECT status, count(*) FROM payslips GROUP BY status")) == {
        "paid": 3,
        "finalized": 3,
    }
    assert await db.one("SELECT count(*) FROM payslip_lines WHERE kind = 'deduction'") == 6
    assert (
        await db.one("SELECT sum(amount) FROM incomes WHERE deleted_at IS NULL")
        == facts.income_total
    )
    assert (
        await db.one("SELECT sum(amount) FROM expenses WHERE deleted_at IS NULL")
        == facts.expense_total
    )
    assert await db.one("SELECT count(*) FROM incomes WHERE deleted_at IS NOT NULL") == 1
    assert await db.one("SELECT count(*) FROM income_heads WHERE name = 'donations (2)'") == 1
    assert await db.one("SELECT count(*) FROM notification_templates WHERE event_key IS NULL") == 2


async def test_verify_reconciles(first_run: Any) -> None:
    result = await verify(migration_settings())
    failed = [(c.group, c.name, c.legacy, c.new) for c in result.checks if not c.ok]
    assert failed == []
    groups = {c.group for c in result.checks}
    assert {"rows", "students per class", "fees", "finance", "payroll", "attendance"} <= groups


async def test_report_files(first_run: Any, tmp_path: Path, facts: Facts) -> None:
    result = await write_report(migration_settings(), tmp_path, ["email", "sms"])
    assert (tmp_path / "issues.md").is_file() and (tmp_path / "issues.csv").is_file()
    issues = (tmp_path / "issues.csv").read_text()
    assert "invalid_json" in issues and "orphan_parent" in issues and "overpaid" in issues
    # 48 students + 39 parents need a set-password link; staff keep their bcrypt passwords
    assert result.set_password_users == facts.student_logins + facts.parent_logins
    batch = (tmp_path / "set_password_batches" / "batch_001.json").read_text()
    assert '"user_ids"' in batch and '"channels": ["email", "sms"]' in batch
    for path in tmp_path.rglob("*"):
        if path.is_file():
            content = path.read_text()
            assert PLAINTEXT_PASSWORD_PREFIX not in content
            assert "$2y$" not in content and "$argon2" not in content


# --- idempotency ------------------------------------------------------------------------------


async def test_rerun_is_idempotent(first_run: Any, db: Any) -> None:
    before = await snapshot(db)
    second = await run_migration(migration_settings(batch_size=5))
    after = await snapshot(db)
    assert after == before
    assert "inserted" not in second.stats["students"]["student"]
    assert second.stats["fees"]["fee_payment"]["updated"] == before["fee_payments"]
    result = await verify(migration_settings())
    assert result.ok


async def test_dry_run_changes_nothing(first_run: Any, db: Any) -> None:
    before = await snapshot(db)
    runs = await db.one("SELECT count(*) FROM legacy_migration_runs")
    result = await run_migration(migration_settings(), dry_run=True, only=["students", "fees"])
    assert result.dry_run and result.steps == ["students", "fees"]
    assert await snapshot(db) == before
    assert await db.one("SELECT count(*) FROM legacy_migration_runs") == runs


async def test_only_unknown_step_is_rejected() -> None:
    with pytest.raises(MigrationError):
        await run_migration(migration_settings(), only=["nope"])


async def test_bcrypt_hashes_kept_when_backend_supports_them(
    first_run: Any, db: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("smartschool_migration.steps.users.legacy_bcrypt_supported", lambda: True)
    await run_migration(migration_settings(), only=["users"])
    staff = await db.all(
        "SELECT password_hash, must_change_password FROM users WHERE user_type = 'staff'"
        " AND staff_id IS NOT NULL"
    )
    assert staff and all(h.startswith("$2y$10$") and not must for h, must in staff)
    # an account that has been used keeps its password on reruns
    await db.execute(
        "UPDATE users SET password_hash = 'x-own-password', password_changed_at = now()"
        " WHERE user_type = 'student' AND id = (SELECT min(id) FROM users"
        " WHERE user_type = 'student')"
    )
    await run_migration(migration_settings(), only=["users"])
    assert await db.one("SELECT count(*) FROM users WHERE password_hash = 'x-own-password'") == 1
    # portal accounts are never given a legacy password
    assert (
        await db.one(
            "SELECT count(*) FROM users WHERE user_type <> 'staff' AND NOT must_change_password"
        )
        == 0
    )


# --- CLI --------------------------------------------------------------------------------------


@pytest.fixture
def cli_env(monkeypatch: pytest.MonkeyPatch) -> CliRunner:
    monkeypatch.setenv("LEGACY_MYSQL_URL", LEGACY_URL)
    monkeypatch.setenv("TARGET_DATABASE_URL", TARGET_URL)
    monkeypatch.setenv("COLUMNS", "220")
    monkeypatch.setattr(
        config_module.MigrationSettings,
        "model_config",
        {**config_module.MigrationSettings.model_config, "env_file": None},
    )
    config_module.get_settings.cache_clear()
    yield CliRunner()
    config_module.get_settings.cache_clear()


def test_cli_plan_and_verify(first_run: Any, cli_env: CliRunner, tmp_path: Path) -> None:
    result = cli_env.invoke(app, ["plan"])
    assert result.exit_code == 0, result.output
    assert "student_fees_master" in result.output and "fee_invoices" in result.output
    result = cli_env.invoke(app, ["verify"])
    assert result.exit_code == 0, result.output
    assert "All checks passed" in result.output
    result = cli_env.invoke(app, ["report", "--out", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert "needing a password" in result.output
