# Legacy data migration (phase 3)

Owner: data migration agent. Code is in `apps/migration/` (uv project, `migrate` CLI). The full
mapping table, password strategy and cutover runbook are in `apps/migration/README.md`.

## Summary

- **Direction and reuse.**
  - It reads a legacy Smart School MySQL database and writes to the rewrite's PostgreSQL.
  - It reuses the backend's models, Argon2 hasher, permission catalog (`ResourceDef.legacy`
    short codes), seeders and attendance/HR defaults. `apps/backend` is a virtual uv project:
    the path dependency installs its dependencies, and the tool adds it to `sys.path`.
- **Commands:** `plan`, `prepare-target`, `run [--only] [--dry-run] [--batch-size] [--timezone]`,
  `verify` and `report`.
- **Idempotent.**
  - `legacy_id_map(entity, legacy_id, new_id)` means a rerun updates mapped rows rather than
    duplicating them.
  - Reference data is adopted by its natural key.
  - Attendance, marks, allocations and discount applications are upserted on their unique keys.
  - Issues go to `legacy_migration_issues` and runs to `legacy_migration_runs`, with one
    `audit_logs` row per run.
- **Scope.** It migrates these modules:
  - settings, academic years, classes, sections, class-sections, subjects and subject groups;
  - staff, departments, designations, roles (with custom-role permissions) and class teachers;
  - students, categories, houses, disable reasons, families (siblings share one
    `guardians` row), enrollments and custom fields;
  - logins for staff, students and parents;
  - student and staff attendance and leave requests;
  - exam groups, exams, papers, students, marks, grading scales and divisions;
  - fees: types, groups, discounts, structures, invoices, opening balances with
    carry-forward, payments per `amount_detail` entry, fines and discounts;
  - income and expense;
  - payslips and their lines;
  - custom email and SMS templates.
- **Money and time.**
  - Money is `Decimal` end to end; legacy floats go through `str()` and are rounded half-up to
    cents.
  - Legacy naive dates and times are read in `SCHOOL_TIMEZONE` (or legacy
    `sch_settings.timezone`) and stored in UTC.
  - Payment dates become local noon, so that finance reports, which group by UTC day, keep the
    legacy date.
- **Passwords are never migrated in plain text.**
  - Student and parent password columns are never selected.
  - Staff bcrypt hashes are kept only when the backend can verify bcrypt; the tool detects
    this at runtime.
  - Every other account gets an unusable Argon2 hash and `must_change_password`.
  - `migrate report` writes batches for `POST /api/v1/communications/login-credentials`
    (username plus a 72 h set-password link).
- **Verify** reconciles legacy against new for:
  - row coverage per entity (mapped + skipped = legacy rows);
  - students per session, class and section;
  - fees per session: collected (amount + fine), fines, discounts and outstanding;
  - income and expense totals;
  - payroll net per year;
  - attendance days and exam marks.
- **Tests:** 21 pytest tests. They run against a real MySQL 8 container loaded with the legacy
  install SQL and a seeded synthetic school, and a fresh Postgres DB (`test_m_migration`).
  They cover counts, relations, money reconciliation, rerun idempotency, dry run, the password
  guarantees, the bcrypt path and the CLI.

## Deliberate choices

- **Legacy receipt numbers.** The legacy receipt number (`"<deposit id>/<inv_no>"`) is stored
  as `fee_payments.receipt_no`, because there is no `legacy_receipt_no` column; the id map also
  holds it. Receipt numbers the rewrite generates later have the form `"<year>/<seq:06d>"`, so
  the two cannot collide.
  - `receipt_seq` is gap-free per year.
  - `fee_receipt_sequences` is advanced past the migrated receipts.
- **Over-collected lines.** When legacy collected more than a line's amount, the allocation is
  capped at the line balance and the excess stays on the payment as `unallocated_amount`
  (reported). Payment totals still reconcile with legacy.
- **Class-less legacy data gets a class.**
  - Legacy fee session groups have no class, so structures are created per class that was
    actually assigned the group.
  - Legacy exam papers have no class, so each paper gets one `exam_subjects` row per
    class-section of the exam's students.
- **Carried-forward balances** ("Balance Master") become `opening_balance` invoices. Their
  amount is marked as `carried_forward_amount` on the previous year's open lines, the same way
  the rewrite's own carry-forward works, so arrears are not counted twice.

## Not migrated (see README "Known gaps")

- Files: photos, documents, attachments and bank slips.
- Transport fees, and pending offline bank-slip submissions.
- Period-wise attendance.
- Cumulative slab fines (the rule becomes `none`; fines already collected are migrated).
- Discounts that were assigned but never applied.
- Event notification templates.
- Later-phase modules.

## Requests for backend / foundation

1. **Legacy staff passwords.** Add bcrypt verification to `app.core.security._password_hasher`
   (`PasswordHash((Argon2Hasher(), BcryptHasher()))` with `pwdlib[bcrypt]`).
   - Login already calls `verify_and_update`, so bcrypt hashes would be re-hashed to Argon2 on
     first use.
   - The migration detects the capability. After this change, rerun `migrate run --only users`
     before go-live: staff keep their passwords and need no set-password link.
2. **Alembic must ignore the bookkeeping tables.** Add an `include_object` filter in
   `apps/backend/alembic/env.py` that skips `legacy_id_map`, `legacy_migration_issues` and
   `legacy_migration_runs`. Otherwise autogenerate will propose dropping them.
3. **Optional `fee_payments.legacy_receipt_no`** (String(40), nullable, indexed), if you want
   `receipt_no` to always follow the rewrite's format. The migration would then fill that
   column and generate `"<year>/<seq>"` receipt numbers. Today the legacy number is in
   `receipt_no`.
4. **File import.** Add a storage-service entry point to import legacy `uploads/` files and
   link them: `students.photo_file_id`, `guardians.*_photo_file_id`, `student_documents`,
   `staff.photo_file_id`, `staff_documents`, `incomes`/`expenses.attachment_file_id` and leave
   documents. The migration can then call it using the id map.
5. **Multi-class enrolments.** If `multi_class_student` is wanted, relax
   `UNIQUE(enrollments.student_id, academic_year_id)` or add an `enrollment_class_sections`
   table. Until then, legacy multi-class rows are merged (reported).
6. **HR `ensure_default_types` commits inside the function.** Make it flush-only, like the
   attendance module's version, so callers can use it inside a transaction. The migration
   currently reuses only its `DEFAULT_TYPES` data.
7. **Transport module.** When it exists, extend the `fees` step for `student_transport_fees`
   and their deposits. The totals are already reported by `verify`.
8. **Placeholder discount value.** `fee_discounts` has `CHECK(value > 0)`, so the inactive
   `LEGACY-ADHOC` discount (discounts given at the counter without a code) carries a
   placeholder value of 0.01. A `kind = 'manual'` without a value would be cleaner.
