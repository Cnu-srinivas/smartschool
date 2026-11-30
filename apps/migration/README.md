# Smart School legacy data migration

`apps/migration` is a standalone tool. It copies a legacy Smart School MySQL database into the
rewrite's PostgreSQL schema, for the modules that exist so far. You can rerun it safely: every
migrated row is recorded in `legacy_id_map`, so a rerun updates rows it already migrated and
never duplicates them.

The tool reuses the backend and does not copy its code. `apps/backend` is a uv *virtual*
project (`package = false`). The path dependency `smartschool-backend = { path = "../backend" }`
installs the backend's dependencies, and `smartschool_migration/backend.py` adds `apps/backend`
to `sys.path`. The backend's models, Argon2 hasher, permission catalog, seeders and
attendance/HR defaults are imported from there.

```
src/smartschool_migration/
  cli.py          typer CLI (the `migrate` script)
  config.py       settings from apps/migration/.env
  backend.py      backend import path, bcrypt capability check, unusable password
  legacy.py       read-only MySQL reader (keyset pagination, expanding IN params)
  target.py       bookkeeping tables: legacy_id_map, legacy_migration_issues, legacy_migration_runs
  context.py      run state + generic idempotent upsert (id map + natural-key adoption)
  convert.py      legacy value conversions (money -> Decimal, zero dates, time, flags, enums)
  runner.py       step orchestration, dry run, prepare-target
  plan.py / verify.py / report.py
  steps/          settings, academics, staff, students, users, attendance, exams, fees,
                  finance, payroll, communications (run in this order)
tests/            pytest; fixtures/legacy_fixture.py generates the synthetic legacy school
```

## Setup

```bash
cd apps/migration
uv sync
cp .env.example .env      # set LEGACY_MYSQL_URL, TARGET_DATABASE_URL, SCHOOL_TIMEZONE, BATCH_SIZE
```

| Variable | Meaning |
|---|---|
| `LEGACY_MYSQL_URL` | `mysql+pymysql://user:pass@host:port/db`. The tool only reads, so use a read-only account. |
| `TARGET_DATABASE_URL` | `postgresql+asyncpg://user:pass@host:port/db`, the rewrite's database. |
| `SCHOOL_TIMEZONE` | IANA zone. Legacy stores naive local dates and times; they are read in this zone and stored in UTC. If empty, the tool uses legacy `sch_settings.timezone`, and falls back to UTC with a warning. `--timezone` overrides it. |
| `BATCH_SIZE` | Rows read per batch. The large steps also commit once per batch. Default 500; `--batch-size` overrides it. |
| `REPORT_DIR` | Where `migrate report` writes its files (default `reports/`, which is git-ignored). |

`.env` and `reports/` are git-ignored. Reports contain usernames and legacy ids.

For a local legacy database, the tests use this container:

```bash
docker run -d --name smartschool-legacy-mysql -e MYSQL_ROOT_PASSWORD=legacy_dev \
  -e MYSQL_DATABASE=legacy -p 53306:3306 mysql:8.0
# load a real dump, or the empty install schema:
(echo "SET SESSION sql_mode='';"; cat ../../application/controllers/install/database.sql) \
  | docker exec -i smartschool-legacy-mysql mysql -uroot -plegacy_dev legacy
```

## Commands

| Command | What it does |
|---|---|
| `uv run migrate plan` | Connects to both databases. Prints the row count of each legacy table, where it goes and notes. Lists legacy tables that have rows but that no step migrates, marked **data** or **config**. Shows how many rows are already mapped. |
| `uv run migrate prepare-target [--create-schema]` | Runs the backend's idempotent seeds: permissions, system roles, school settings, attendance types. Creates the bookkeeping tables. `--create-schema` also runs `metadata.create_all`; use it for dev and test only, because production uses Alembic. |
| `uv run migrate run [--only students,fees] [--dry-run] [--batch-size N] [--timezone Asia/Kolkata]` | Runs the migration. `--only` selects steps. Earlier runs count as prerequisites, because the id map persists. `--dry-run` runs everything in one transaction and then rolls it back, so it reports counts and issues without writing anything. |
| `uv run migrate verify` | Reconciles row counts and money: legacy vs new, per entity, per session and per class. Exits with 1 on any difference. |
| `uv run migrate report [--out DIR] [--channels email,sms]` | Writes `issues.md` and `issues.csv` (skipped and adjusted rows with reasons), `set_password_users.csv`, and `set_password_batches/*.json`. |

Steps: `settings, academics, staff, students, users, attendance, exams, fees, finance, payroll, communications`.

## Mapping (legacy → rewrite)

| Legacy | Rewrite | Notes |
|---|---|---|
| `sessions` | `academic_years` | Only sessions that data refers to, plus the current one. Dates come from the name (`2024-25`) and `sch_settings.start_month`. An existing year with the same name is adopted. |
| `sch_settings` | `school_settings`, `student_module_settings` | Name, contact details, timezone, currency, start month, current year, attendance mode (day/period), admission-number generator. |
| `classes`, `sections`, `class_sections` | `classes`, `sections`, `class_sections` | Names are unique case-insensitively. Duplicates are merged: both legacy ids map to one row. A pair used by enrolments but missing from `class_sections` is created. |
| `subjects` | `subjects` | A duplicate code is dropped from the later subject. `type` becomes theory/practical. |
| `subject_groups` (+ `_subjects`, `_class_sections`) | `subject_groups`, `subject_group_subjects`, `subject_group_class_sections` | One group per class-section per year, as in legacy. |
| `department`, `staff_designation` | `departments`, `designations` | |
| `roles` | `roles` | Matched by name to the seeded system roles. Other roles are created. |
| `roles_permissions` + `permission_category.short_code` | `role_permissions` | For custom roles only, through `ResourceDef.legacy` in `core/permissions.py`. System roles keep the rewrite's reviewed defaults. Grants are only ever added. |
| `staff` | `staff` | `employee_id` is unique (generated `LEGACY-<id>` when missing or duplicated). A duplicate email is left empty. Bank, social and contract fields are mapped. |
| `class_teacher` | `class_teachers` | |
| `categories`, `school_houses`, `disable_reason` | `student_categories`, `student_houses`, `disable_reasons` | |
| `students` | `students` | A missing or duplicate admission number becomes `LEGACY-<id>`. Height and weight text becomes numbers. `disable_at` is interpreted as local midnight. `custom_field_values` go into `custom_fields`. |
| `students` father/mother/guardian columns | `guardians` + `student_guardians` | Students sharing `parent_id` (siblings) share one family. Its details come from the lowest student id. |
| `student_session` | `enrollments` | One per student per year. Multi-class rows are merged into the `default_login` row, and their ids map to the kept enrolment. Status: `is_alumni` → alumni, `is_leave` → left, a later session exists → promoted, otherwise active. Legacy `students.roll_no` goes on the latest enrolment only (unique per class-section and year). |
| `staff` login | `users` (staff) | Username is `employee_id`. Email is the staff email, so staff can still log in with it. Role comes from `staff_roles`. See passwords below. |
| `users` role=student / parent | `users` (student / parent) | The legacy username is kept (suffixed if taken). A parent is linked to the family, so it sees every child. A parent login with no children is skipped. |
| `attendence_type` | `attendance_types` | Matched by key: present/late/absent/holiday/half_day. Others (e.g. late_with_excuse) are created and flagged for review. |
| `student_attendences` | `student_attendances` | Daily records (`period_id` NULL). Upserted on (enrolment, date). For a duplicate day the last record wins. In/out times are cleared for absent and holiday. `biometric_attendence` becomes source=biometric. |
| `student_applyleave` | `student_leave_requests` | Status 0/1/2 → pending/approved/rejected. The reviewer is the approving staff login. |
| `staff_attendance_type`, `staff_attendance` | `staff_attendance_types`, `staff_attendance` | The HR default types are reused. Upserted on (staff, date). |
| `grades` | `grading_scales` + `grading_bands` | One scale per legacy `exam_type`. Legacy's swapped from/upto bounds are normalised. |
| `mark_divisions` | `mark_divisions` | |
| `exam_groups` | `exam_groups` | `basic_system` → marks, `school_grade_system` → grade_only, `coll_grade_system`/`gpa` → gpa, `average_passing` → average. |
| `exam_group_class_batch_exams` | `exams` | Per academic year. `is_publish` and rank-generated flags are kept. |
| `exam_group_exam_connections` | `exam_group_links` | Weightage must be in (0, 100]. |
| `exam_group_class_batch_exam_subjects` | `exam_subjects` | **One row per paper × class-section** of the exam's students, because legacy papers have no class. |
| `exam_group_class_batch_exam_students` | `exam_students` | Exam roll number, teacher remark, rank. |
| `exam_group_exam_results` | `exam_marks` | present (marks), absent or exempt (marks NULL). |
| `feetype`, `fee_groups` | `fee_types`, `fee_groups` | The system "Balance Master" group and "Previous Session Balance" type are not copied. |
| `fees_discounts` | `fee_discounts` | fix/percentage, limit → `max_uses`, `expire_date` → `valid_until`. Adds the inactive `LEGACY-ADHOC` discount for discounts given at the counter without a code. |
| `fee_session_groups` + `fee_groups_feetype` | `fee_structures` + `fee_structure_lines` | One structure per (group, session, class) for each class whose students were assigned the group. Fine rules: fix → fixed, percentage → percentage, cumulative → none (reported). |
| `student_fees_master` | `fee_invoices` + `fee_invoice_lines` | A snapshot line per fee type. The same group assigned twice is merged. |
| `student_fees_master` (`is_system=1`) | `fee_invoices` kind `opening_balance` | `carried_from_year` is the student's previous year. The carried amount is marked as `carried_forward_amount` on that year's open lines, oldest due date first, as the rewrite's own carry-forward does. |
| `student_fees_deposite.amount_detail` | `fee_payments` + `fee_payment_allocations` | **One payment per JSON entry.** `amount` is allocated to the line. `amount_fine` becomes a posted `fine` line paid by the same payment. `amount_discount` becomes a `fee_discount_applications` amount (the discount from `student_applied_discounts`, or `LEGACY-ADHOC`). `receipt_no` = legacy `"<deposit id>/<inv_no>"`. `receipt_seq` is gap-free per year, and `fee_receipt_sequences` is advanced past it. Method: Cash/Cheque/DD/upi/card/bank_transfer → counter; `bank_payment` → offline; gateway names → online. `received_by` becomes the collector's login. `paid_at` is local noon of the legacy date, stored in UTC. |
| `income_head`/`income`, `expense_head`/`expenses` | `income_heads`/`incomes`, `expense_heads`/`expenses` | `is_deleted` becomes `deleted_at`. Rows with amount ≤ 0 or no date are skipped. |
| `staff_payslip` + `payslip_allowance` | `payslips` + `payslip_lines` | The month name becomes a number. `generated` → finalized, `paid` → paid. The legacy net is kept. Staff and department snapshot. `working_days` is the number of Monday–Friday days. |
| `email_template`, `sms_template` | `notification_templates` (custom, `event_key` NULL) | Placeholders are kept verbatim. |

Money is always `Decimal`. Legacy `float(10,2)` values are converted through `str()` and
rounded half-up to cents, never through float arithmetic. Every conversion is in `convert.py`.

## Passwords

- **Staff** hold PHP `password_hash` bcrypt values. The backend's hasher is currently
  Argon2-only and cannot verify bcrypt. The tool checks this at runtime
  (`backend.legacy_bcrypt_supported()`):
  - **When the backend can verify bcrypt:** the tool copies the hash with
    `must_change_password = false`. At the first login the backend's `verify_and_update`
    re-hashes it to Argon2.
  - **Today (it cannot):** the account gets an **unusable password** (an Argon2 hash of a
    discarded random secret) and `must_change_password = true`.
- **Students and parents** have plain-text legacy passwords. The tool **never selects that
  column**. Each account gets an unusable password and `must_change_password`.
- The tool never writes a password or hash to logs, reports, issues or run summaries. The
  tests check this with sentinel plain-text passwords.
- A rerun leaves alone the password of any account that has been used (`last_login_at` or
  `password_changed_at` set).
- **Set-password links.** `migrate report` writes `set_password_users.csv` and
  `set_password_batches/batch_NNN.json` (at most 500 users per batch, only users with an email
  or phone on file). Send each batch to the communications module. It emails or texts each user
  their username and a single-use set-password link that is valid for 72 h:

  ```bash
  for f in reports/set_password_batches/*.json; do
    curl -fsS -X POST "$API/api/v1/communications/login-credentials" \
      -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" --data @"$f"
  done
  ```

  - The token must belong to a staff user with `login_credentials_send:add`. Super-admin
    accounts need a super-admin token.
  - For accounts with no email or phone, reset the password from the admin UI (students:
    `POST /students/{id}/logins/reset-password`).

## Idempotency and reruns

- **Mapping.** `legacy_id_map(entity, legacy_id, new_id)` maps every migrated row. A rerun
  updates a mapped row in place, so its id is unchanged.
- **Natural keys.**
  - Reference data is *adopted* by its natural key: a class name, fee type code or academic
    year name that already exists in the target is reused.
  - High-volume rows (attendance, exam marks, allocations, discount applications) are upserted
    on their unique keys.
- **Lines and totals.**
  - Grading bands and payslip lines are replaced as a whole.
  - Invoice running totals (`paid_amount`, `discount_amount`, `carried_forward_amount`) are
    recomputed on every run.
- **Recorded outcomes.** Issues are replaced per step on each run. `legacy_migration_runs`
  records every run, and one `audit_logs` entry (`legacy_migration`) is written per run.
- **Rerun only until go-live.** Rerun freely while you rehearse. After go-live, do not rerun
  `fees` or `users`: running totals and account flags are re-derived from legacy.
- **Deleted legacy payments.** A payment deleted in legacy after a run stays in the target.
  `verify` shows the difference. For a clean final run, start from an empty target.

## Known gaps (not migrated)

- **Files.** Student, staff and parent photos, documents, income/expense attachments, leave
  documents and bank slips are not copied. Legacy stores bare file names under `uploads/`, and
  the rewrite needs `files` rows through the storage service. Counts are reported as `info`.
- **Transport and hostel.** Transport fees (`student_transport_fees` and their deposits) are
  not migrated because the module doesn't exist yet. `verify` shows the transport total
  separately.
- **Pending offline bank-slip submissions** (`offline_fees_payments.is_active = 0`) are not
  migrated. Approved ones are already in `amount_detail`.
- **Period-wise attendance** (`student_subject_attendances`) is not migrated, because timetable
  period ids differ. It is reported with a count.
- **Cumulative (slab) fines** (`cumulative_fine`) have no equivalent, so the fine rule becomes
  `none`. Fines already collected are migrated.
- **Discounts assigned but never used** (`student_fees_discounts` with no application) have no
  equivalent. The rewrite applies discounts to invoice lines.
- **Multi-class enrolments** are merged into one enrolment per year, because of the
  `UNIQUE(student_id, academic_year_id)` constraint in the rewrite.
- **Not in scope:**
  - timetable (`subject_timetable`);
  - homework, lesson plans, library, inventory, hostel, front office and CMS;
  - online exams and the legacy `exams`/`exam_schedules` tables;
  - certificates, alumni events, chat, calendar and notices;
  - event notification templates (`notification_setting`);
  - admit card and marksheet designs;
  - legacy `logs`/`userlog`.

  `migrate plan` lists every legacy table that has rows and no mapping.

## Cutover runbook

1. **Rehearse** on a copy of production:
   1. Restore the legacy dump into MySQL.
   2. Create an empty Postgres database and run `uv run alembic upgrade head` in `apps/backend`.
   3. Run `migrate prepare-target`, then `migrate plan`, `migrate run`, `migrate verify` and
      `migrate report`.
   4. Fix the data, or accept each issue in `issues.md`. Repeat until `verify` is clean, apart
      from differences you have explained.
2. **Freeze legacy.** Turn on `sch_settings.maintenance_mode`, stop the cron jobs and disable
   the payment gateways. Tell staff that no collections may be taken.
3. **Back up.**
   - Take `mysqldump --single-transaction --routines legacy > legacy-final.sql` and store it
     somewhere safe.
   - Back up `uploads/` as well.
   - Take a `pg_dump` of the target before the run.
4. **Prepare the target.** Start from a fresh database: run Alembic `upgrade head`, then
   `migrate prepare-target`. Then create the first super admin with the backend seeds
   (`python -m app.seeds`).
5. **Run** `SCHOOL_TIMEZONE=<zone> uv run migrate run`. Watch the progress output, and check
   that the summary shows no errors that the rehearsal didn't already explain.
6. **Verify** with `uv run migrate verify`. It must pass or match the rehearsal exactly:
   - Fees collected per session.
   - Outstanding per session.
   - Students per class, section and session.
   - Income/expense totals.
   - Payroll net.
   - Row coverage.
   
   Spot-check a few students' fee statements, receipts and marksheets in the UI.
7. **Report** with `uv run migrate report`. Archive `issues.md` and `issues.csv` with the
   cutover records.
8. **Go live.**
   1. Set the current academic year and check `school_settings`.
   2. Review the roles created from legacy custom roles, and any attendance types flagged
      `custom_type`.
   3. Send the set-password links in batches, as shown above: staff first, then parents and
      students.
9. **Clean up.**
   - Delete `reports/` (it contains personal identifiers) once archived securely.
   - Keep `legacy_id_map` for tracing. The two other bookkeeping tables can be dropped.
   - Keep legacy read-only for a period.

## Tests

```bash
uv run ruff check && uv run ruff format --check && uv run pytest
```

The tests need the MySQL container (`smartschool-legacy-mysql`, port 53306) and the dev
Postgres (port 55439). Override them with `LEGACY_TEST_MYSQL_URL` (database name must start
with `legacy_test`) and `TEST_DATABASE_URL` (database name must start with `test`); both
databases are dropped and recreated.

The fixture generator (`tests/fixtures/legacy_fixture.py`, seeded) builds a school with:

- 2 sessions with promotion, leavers, alumni and a multi-class student;
- sibling families;
- student and parent logins;
- staff with a custom role;
- attendance with a duplicate day;
- an exam with marks and absences;
- fees with multi-entry `amount_detail`, discounts, fines, an overpayment, invalid JSON, a
  transport deposit and carried-forward balances;
- income, expenses, payroll and templates.

The tests check counts, relations and money reconciliation (`verify`), and that no plain-text
password reaches the target. They also check that a rerun and a `--dry-run` leave the database
unchanged, that bcrypt hashes are kept when the backend supports them, and that the CLI works.
