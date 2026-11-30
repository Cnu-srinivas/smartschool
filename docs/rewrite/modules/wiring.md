# Phase 3 wiring (cross-module integration)

Owner: wiring agent. Scope: connect the phase-2 modules (notifications, dashboard widgets, payroll to finance, holidays in HR, binary downloads, `MeRead.staff_id`, seeds, admin MSW mocks). Public API shapes were kept; the few additive fields are listed below. Portal code (`app/modules/portal`, `features/portal`, `(portal)` routes, `src/mocks/portal-handlers.ts`) and `apps/migration` were not touched.

## 1. Schema changes (need an Alembic revision)

| Table | Change |
|---|---|
| `payslips` | **new column** `expense_id BIGINT NULL`, FK `fk_payslips_expense_id_expenses` → `expenses.id` `ON DELETE RESTRICT`, **unique** constraint `uq_payslips_expense_id` |

Nothing else changed in the database. HR settings (`school_settings.extra["hr"]`) gained the JSON key `salary_expense_head_id` (no migration needed).

## 2. Notifications (`notify()` integration)

### New communications API

- `app.modules.communications.notify.notify_safely(...)`: same signature as `notify()`; `recipients` may also be a zero-argument async callable. **Call it after the business `commit()`.** Recipient resolution, template rendering and the `message_logs` writes run inside a SAVEPOINT, then it commits and dispatches. It never raises: a failure is logged (`notify_failed`) and rolled back to the savepoint, so the caller's committed and loaded ORM objects stay usable (a full rollback would expire them and break response building). It returns `None` on failure.
- `@notification_hook("<label>")`: a decorator for a module's post-commit hook. It swallows and logs any exception, and rolls back only when the session is unusable. Rule: do reads inside `async with db.begin_nested():`.
- `notify()` was refactored into `_prepare()` (resolve and write, no commit) plus commit and dispatch. Its behaviour is unchanged.
- `communications.service.send_credential_links(db, queue, actor, user_ids, channels=("email",))`: issues a single-use set-password token (72 h) and sends `login_credential` (forced; the admin explicitly asked). Each user's token is written in a savepoint; it never raises. `send_login_credentials` (the Communicate page) now shares `_issue_credential_token`.

### Events wired

| Event | Where | Rules |
|---|---|---|
| `student_admission` | `students.service.create_student`, `admissions.service.approve` → `students.service.after_admission` → `students/notifications.py` | Once per student (`dedupe_key=student_admission:<id>`), to the student and guardians, after the commit. The CSV import does **not** notify (bulk); see §8. |
| `login_credential` | `students/accounts.py` (`send_credentials`) for create-student "send credentials", `POST /students/{id}/logins` and `/logins/reset-password` with `send_email` | **The plain password is never emailed.** The account gets its username plus a set-password link (reset token). The admin still sees the one-time password in the response. `emailed_to` is cleared when nothing could be queued. The fixed template `students/templates/email/student_login_credentials.*` was removed. |
| `absent_student` | `attendance.service.save_sheet` (PUT `/attendance/sheet`) and `run_auto_absent` (cron) → `attendance/notifications.py` | Only rows written in this save whose type is an absence (not present-counting, not holiday, not `leave`). **Only for today's date** in the school timezone (back-filled days are not sent). Deduped per student **per day** (`absent_student:<student>:<date>`), including period mode. The auto-absent job now inserts with `RETURNING enrollment_id` (`repository.insert_missing_records`) and notifies exactly the students it marked. Channels and recipient flags follow Notification Settings (default: SMS to guardian and student). |
| `leave_status` (students) | `attendance.leave_service.approve_leave` / `reject_leave` | To the student and guardians. Deduped per request and status, so a revoke (approved → rejected) is sent again. |
| `leave_status` (staff) | `hr.leave_service.approve` / `reject` | To the staff member (`staff_recipients`), link `/admin/hr/my-leave`. This replaces the fixed `hr_leave_decided` email (template removed). The "new request" email to `leave_notification_email` is unchanged (a fixed admin email). |
| `exam_result_published` | `POST /exams/{id}/publish` (router) → `exams/notifications.py` | Only when the exam actually changed to published. Deduped per exam and student, so publish → unpublish → publish notifies nobody twice. The `exams.results_published` log event is gone. `results_service.set_published` now returns `(exam, changed)`. |
| `fee_payment_received` | `fees.collection.collect` (counter), `approve_offline`, `payments.service.complete` (online: verify, webhook, recheck, reconcile) → `fees/notifications.py` | Deduped per payment (`fee_payment:<id>`), so webhook replays and re-checks never notify twice. Reversed payments are not notified. |
| `fee_due_reminder` | `fees.reminders.run_reminders` (cron and `POST /fee-reminders/run`) | `send_email` / `send_sms` job calls replaced by `notify_safely` with the editable templates. Channels = the rule's email/SMS switches, plus `in_app`, then filtered by Notification Settings. **SMS for this event is off by default** in Notification Settings. The claim-then-send order is kept (a crash can drop a reminder, never duplicate it), plus a dedupe key per rule, day and lines. `emails` / `sms` in the run result now count queued or sent `message_logs` of the batch. The fixed `fees/templates/email/fee_reminder.*` was removed. |

Ordering and commit semantics: every hook runs **after** the owning service's `commit()`, and after the response object has been built where the service returns ORM data. A notification problem can never roll back or fail the business action (tested by monkeypatching `_prepare` to raise during a fee collection).

Routers gained a `queue: JobQueue = Depends(get_queue)` parameter where needed: attendance sheet save and leave approve/reject, exam publish, fee collection and offline approval. Service signatures got an optional trailing `queue=None`.

## 3. Dashboard widgets

New providers (all SQL aggregates; money totals are decimal strings, chart values are numbers):

| File | Widgets |
|---|---|
| `fees/widgets.py` (module `fees_collection`) | `monthly_fees_collection_widget` (stat, month in the school timezone, hint = number of payments), `fees_awaiting_payment_widget` (stat, year balance, hint = students with dues), `fees_overview_widget` (donut: paid / due / discount / carried_forward for the year) |
| `finance/widgets.py` | `monthly_expense_widget` (stat, module `expense`), `income_donut_graph` / `expense_donut_graph` (this month by head), `fees_collection_expense_monthly_chart` (days of this month) and `fees_collection_expense_yearly_chart` (months of the academic year): grouped bars fees vs expense |
| `attendance/widgets.py` (module `student_attendance`) | `today_attendance_widget` (donut by type, distinct students), `student_present_today_widget` (stat, hint out of enrolled), `student_approved_leave_widget` (stat, hint = upcoming) |
| `hr/widgets.py` (module `human_resource`) | `staff_present_today_widget` (present/late/half day, hint out of active staff), `staff_approved_leave_widget` |

- Shared helpers: `app/modules/dashboard/helpers.py` (school timezone, UTC bounds of local days, month helpers).
- New data shape for grouped bars: `series[].values` + `keys` + `totals`.
- Frontend: `features/dashboard/components/grouped-bar-chart.tsx` (accessible, no library). Series labels are translated through `dashboard.series.*`, new hints in `dashboard.hints.*`, titles in `dashboard.widgets.*`, and `lg` widgets span the full row.
- The dashboard registry test used `monthly_expense_widget` as a placeholder key; it now uses `enquiry_overview_widget`, which has no provider.

## 4. Payroll → finance

- `finance.service` gained `record_system_expense`, `void_system_expense`, `ensure_expense_head` (default "Salaries") and `expense_head_usable`. None of them commits; they are audited.
- `hr.payroll_service.pay`: the expense head is resolved **before** the payslip is touched. It is the HR setting `salary_expense_head_id`, or else the "Salaries" head, created on first use. A configured head that is missing or inactive gives 409 `salary_expense_head_invalid` and changes nothing. In the same transaction it posts **one** expense (`amount = net`, `entry_date = paid_on`, `invoice_no = PAYSLIP-<id>`, a descriptive name and note) and links `payslips.expense_id`. There is no expense when net ≤ 0.
- `revert` paid → finalized soft-deletes (voids) that expense (audited with a reason) and clears the link. Paying again posts a new expense. The link column is unique.
- `PUT /hr/settings` accepts `salary_expense_head_id` (validated; `null` clears it). `PayslipRead` has `expense_id`.
- Frontend: HR settings tab has a "Salary expense head" select. It is shown only when the user can list expense heads.

## 5. HR working days exclude holidays

`attendance.service.school_holiday_dates(db, start, end)` (school-wide rows only) is the public service. HR calls it through `hr.common.school_holidays`, never through the attendance tables. It is used by:

- leave `compute_days`: `WorkingDays.holidays_applied` is now `true`, and a new `holidays: [date]` field lists the dates;
- payroll month working days and leave-without-pay days.

## 6. Downloads (frontend) and the exams endpoint

- **Fees:** `openReceipt` opens the **PDF** through `api.blob` in a new tab. On 503 `pdf_unavailable` (no Pango) it falls back to the printable HTML; other errors close the tab and toast.
- **HR:**
  - the payslip PDF uses `openFile("/payslips/{id}/pdf")`. The signed-link endpoint remains, and staff documents still use signed URLs;
  - CSV exports (staff report, payroll report, attendance register) and the import template use `api.download`;
  - `stripBom` was removed.
- **Students:** the import template uses `api.download`.
- **Exams:**
  - `downloadPdf` and `downloadExamCsv` use `api.download`, and the marks template too;
  - the backend `encoding=base64` option was **removed** from `/exams/{id}/marksheets.pdf`, `/admit-cards.pdf` and the portal marksheet. They always return `application/pdf` with `Content-Disposition`. The test was updated.
- **Attendance and finance:** CSV exports use `api.download`, so the server file is saved as-is and the text/BOM workaround is gone.

## 7. Auth, seeds, mocks

- **Auth:** `MeRead.staff_id` (staff accounts only). The frontend `meSchema` has `staff_id`, and the MSW `toMe` fills it.
  - `useMyStaffId()` (HR) reads it instead of calling `GET /staff/me`.
  - The teacher timetable defaults to `/timetables/teacher/{me.staff_id}` and shows the "not linked" state without a request.
- **Seeds:** `app.seeds.seed_module_defaults` is called from `run_all`. It is idempotent:
  - student attendance types;
  - HR staff attendance types;
  - the default grading scale "Standard (A+ to E)", validated with grade points, created only while `grading_scales` is empty;
  - HR leave types Casual, Sick and Leave Without Pay (unpaid), created only while the table is empty;
  - one **disabled** `payment_gateway_settings` row per provider.

  Notification templates need no rows: the defaults live in `communications.events`. Fee payment methods are an enum.
- **MSW:**
  - `src/mocks/module-kit.ts` holds the shared guard, pagination, CRUD, state scoped per mock db (reset after each test) and reference data: class-sections, subjects, staff and 24 students.
  - Handler files: `students-handlers.ts` (also lookups and admissions), `academics-handlers.ts`, `attendance-handlers.ts`, `exams-handlers.ts`, `fees-handlers.ts` (also payments and income/expense), `hr-handlers.ts` and `communications-handlers.ts` (also `/dashboard/widgets`).
  - They are registered in `handlers.ts` after `portalHandlers`. `/notifications` stays with the portal mocks.
  - `src/mocks/module-handlers.test.ts` checks that 55 admin endpoints answer 200 for the superadmin, that permissions are enforced, and that a collection moves balances.

## 8. Remaining requests (not done)

1. **Coordinator:** the Alembic revision for §1.
2. **Student CSV import** does not send `student_admission` or credential links. Bulk sends should probably be an explicit action, since import creates many logins at once.
3. **Finance guard for posted salary expenses:** finance users can still edit or delete a payroll-posted expense. Reverting the payslip tolerates an already deleted expense. A `source`/`source_ref` column on `expenses` (a schema change) would let finance lock those rows.
4. **Absence notifications for back-filled days** are intentionally not sent. If the school wants them, add a setting (for example `student_attendance.notify_backfilled`).
5. **Online admission applicants:** the `student_admission` event goes to the created student and guardians. The public "application received" email is still the admissions module's fixed email.
6. **HR frontend:** the leave form could list the excluded holiday dates, which are now returned in `WorkingDays.holidays`. The payslip page could link to the posted expense (`expense_id`).
7. **Carried over from phase 2 and not addressed:**
   - Razorpay `fetch_order` reconciliation;
   - Stripe `client_reference_id` check;
   - attachments on composed emails;
   - class-teacher scoping for marking and marks entry;
   - the timetable-based period picker;
   - multi-class students;
   - shared `validation` and `status` i18n keys requested by several agents;
   - the optional `attendance_device` and `attendance_setting` permission keys.
8. **Finance reports and parts of payments** (intents re-check, offline approve/reject, carry-forward apply, assignment preview) have only partial MSW coverage. Pages render, but those actions fall through to the network in mock mode.

## 9. Checks

- Backend:
  - `uv run ruff check`: pass.
  - `uv run ruff format --check`: pass (298 files).
  - `uv run mypy app/core`: pass.
  - Full `uv run pytest` (`TEST_DATABASE_URL=.../test_m_wiring`): **482 passed**. This includes 16 new tests in `tests/modules/wiring/`. Existing tests were updated for the new behaviour: the students credentials email, the fees reminder (enables SMS in Notification Settings), the exams base64 check (now the binary check), HR `holidays_applied`, and the dashboard placeholder key.
- Frontend:
  - `npm run lint`: pass.
  - `npm run typecheck`: pass.
  - `npm run test`: **102 passed** (19 files, including the new `src/mocks/module-handlers.test.ts`).
  - `npm run build`: pass.
