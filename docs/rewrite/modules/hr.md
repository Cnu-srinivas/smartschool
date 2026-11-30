# Module report: `hr` (Human Resource and Payroll)

Backend: `apps/backend/app/modules/hr/`. Tests: `apps/backend/tests/modules/hr/` (56 tests).
Frontend: `apps/frontend/src/features/hr/`, routes under `src/app/(admin)/admin/hr/` and `src/app/(admin)/admin/reports/hr/`, namespace `hr` in `src/messages/en.json`.
Functional references: `docs/40-module-human-resource.md` and `docs/31-module-income-expense-payroll.md` §2.

## Package layout

| File | Contents |
|---|---|
| `models.py` | HR tables (listed below) |
| `schemas.py` | Pydantic request and response models |
| `repository.py` | Queries only |
| `calc.py` | Pure functions: working days and the payslip formula (unit-tested) |
| `common.py` | HR settings (`school_settings.extra["hr"]`), staff and role lookups, profile-access rule, CSV-safe cells, notification helper |
| `staff_service.py` | Departments, designations, staff CRUD, disable/enable, login account, photo, documents, timeline, CSV import, ID card |
| `attendance_service.py` | Attendance types, daily grid and upsert, monthly register and CSV |
| `leave_service.py` | Leave types, allocations, requests, approval, balances, working days, notifications |
| `payroll_service.py` | Salary structure, preview, generation, payslip lifecycle, PDF, payroll report |
| `reports_service.py` | Staff report |
| `routes_staff.py`, `routes_leave.py`, `routes_payroll.py` | Endpoints, combined in `router.py` (auto-discovered) |
| `templates/email/hr_leave_submitted.*`, `hr_leave_decided.*` | Leave notification emails |
| `templates/pdf/hr/payslip.html` | Payslip PDF template (extends `base.html`) |

## Tables (new, owned by `hr`)

No Alembic revision was written (coordinator only). Tests build the schema with `create_all`.

| Table | Purpose | Key constraints |
|---|---|---|
| `staff_documents` | Staff document: title + `files` row | FK staff, files (RESTRICT); soft delete |
| `staff_timeline_entries` | Timeline entry: title, date, description, optional file, `visible_to_staff` | soft delete |
| `staff_status_changes` | Disable/enable history (action, effective date, reason, actor) | enum `disabled`/`enabled` |
| `staff_attendance_types` | Present/Late/Absent/Half day/Holiday/On leave, plus custom types | unique `code`, unique lower(name); defaults created on first use |
| `staff_attendance` | One row per staff per day (type, in/out time, remark, marked_by) | **unique (staff_id, attendance_date)** |
| `staff_leave_types` | Leave types; `is_paid=false` means leave without pay (LWP) | unique lower(name) where not deleted; soft delete |
| `staff_leave_allocations` | Days per academic year × leave type, for **one staff member or a role default** | CHECK exactly one of staff_id/role_id; partial unique per (year, type, staff) and (year, type, role); `days >= 0` |
| `staff_leave_requests` | Leave request with server-computed working `days`, status, decision note, actor, attachment | CHECK `end_date >= start_date`, `days > 0`; enum `pending/approved/rejected/cancelled` |
| `salary_components` | Salary structure lines per staff: name, `earning`/`deduction`, `fixed`/`percent_of_basic`, value | `value >= 0` |
| `payslips` | Monthly payslip with staff snapshot and all computed amounts, status, finalize/payment fields | **unique (staff_id, year, month)**; `month` 1–12; enums `draft/finalized/paid`, payment method `cash/cheque/bank_transfer/online` |
| `payslip_lines` | Earning/deduction lines copied from the structure at generation time | FK payslip **ON DELETE CASCADE** (the only cascade: lines belong to a payslip, and only draft payslips can be deleted) |

The leave tables carry a `staff_` prefix so they can't collide with the attendance agent's student leave tables.

## Endpoints (`/api/v1`)

Every route declares its permission with keys from `permissions.py` only. Every mutation writes an audit row (`audit.record`).

### Staff directory

| Method and path | Permission | Notes |
|---|---|---|
| `GET /hr/settings` | any staff user | `weekend_days` (0 = Monday … 6 = Sunday), `payroll_tax_percent`, `employee_id_prefix`, `leave_notification_email` |
| `PUT /hr/settings` | `general_setting:edit` | Stored in `school_settings.extra["hr"]`; at least one working day is required |
| `GET/POST /departments`, `PATCH/DELETE /departments/{id}` | `department:*` | List includes `staff_count`. Delete is a soft delete, **refused with 409 `in_use`** while staff reference the department |
| `GET/POST /designations`, `PATCH/DELETE /designations/{id}` | `designation:*` | Same rules as departments |
| `GET /staff` | `staff:view` | Active staff; `?q=` (name, staff ID, email, phone), `department_id`, `designation_id`, `role_id` (via the login role), `contract_type`; sorting on `employee_id`, `first_name`, `full_name`, `date_of_joining`, `created_at`, `id` |
| `GET /staff/disabled` | `disable_staff:view` | Includes `disabled_on` and `disable_reason` |
| `GET /staff/me` | any staff user | Own profile |
| `POST /staff` | `staff:add` | All profile fields plus `custom_fields` and `social_links`. `employee_id` is auto-generated from the prefix when omitted. Staff ID and email are unique (409) |
| `GET /staff/{id}` | `staff:view`, plus `staff_profile_other:view` for someone else's profile | Includes `account` (login, role) and `last_status_change` |
| `PATCH /staff/{id}` | `staff:edit` | A super admin's staff record can only be edited by a super admin |
| `DELETE /staff/{id}` | `staff:delete` | Soft delete. Only for **disabled** staff, never your own record, and 409 `has_account` while a login exists |
| `POST /staff/{id}/disable` | `disable_staff:edit` | Body `{reason, effective_date}` (both required). Also deactivates the login through `users.service.update_user`, which revokes sessions and protects the last super admin. Refused for your own record |
| `POST /staff/{id}/enable` | `disable_staff:edit` | The login stays inactive; re-enable it explicitly |
| `POST /staff/{id}/login-account` | `user_account:add` | `{username, password, role_id, email?, must_change_password}` → `users.service.create_user`: password policy, uniqueness, one account per staff member, **no role escalation, super admin role only by a super admin** |
| `PATCH /staff/{id}/login-account` | `user_account:edit` | `{role_id?, is_active?}` → `users.service.update_user` (same escalation rules) |
| `POST /staff/{id}/photo`, `GET /staff/{id}/photo-url` | `staff:edit` / `staff:view` | Image validated by `files.service.save_upload`; the URL is signed |
| `GET/POST /staff/{id}/documents`, `GET …/documents/{doc}/url`, `DELETE …/documents/{doc}` | `staff:view` (+ profile rule) / `staff:edit` | Multipart upload `title` + `file`; downloads use signed URLs |
| `GET /staff/{id}/timeline` | `staff_timeline:view`; without it, only your own entries flagged `visible_to_staff` | |
| `POST /staff/{id}/timeline` (multipart, optional file), `PATCH/DELETE …/timeline/{entry}` | `staff_timeline:add/edit/delete` | |
| `GET …/timeline/{entry}/file-url` | same visibility rule as the list | |
| `GET /staff/import/template`, `POST /staff/import` (multipart `file`, `dry_run`) | `staff:add` | CSV import, all-or-nothing, with a per-row validation report (see below) |
| `GET /staff/{id}/id-card` | `staff:view` or `generate_staff_id_card:view` | ID card data: staff, designation, department, signed photo and logo URLs, school details. PDF comes in a later phase |
| `GET /hr/reports/staff` | `staff_report:view` | Filters: `status=active\|disabled\|all`, `joined_from`/`joined_to`, department, designation, role. Includes effective leave allocations. `?format=csv` |

### Staff attendance

| Method and path | Permission | Notes |
|---|---|---|
| `GET /staff-attendance-types` | `staff_attendance:view` or `staff_attendance_report:view` | The 6 legacy default types are created idempotently on first use |
| `POST /staff-attendance-types`, `PATCH /staff-attendance-types/{id}` | `staff_attendance:edit` | No delete: deactivate instead |
| `GET /staff-attendance?date=&department_id=&role_id=` | `staff_attendance:view` | Grid of active staff with existing marks, `on_leave` (approved leave that day), `is_weekend` and `already_marked` |
| `PUT /staff-attendance` | `staff_attendance:add`; changing already-saved rows also needs `staff_attendance:edit` | `{date, entries: [{staff_id, attendance_type_id, in_time?, out_time?, remark?}]}`. Upsert on (staff, date); no future dates; disabled staff and inactive types refused |
| `GET /staff-attendance/report?year&month&department_id&role_id&staff_id` | `staff_attendance_report:view` | Month × day codes plus per-type counts. `?format=csv` |

### Leave

| Method and path | Permission | Notes |
|---|---|---|
| `GET /leave-types` | any of `leave_type:view`, `staff_leave_request:view`, `staff_leave_approval:view` | `?active_only=` |
| `POST /leave-types`, `PATCH/DELETE /leave-types/{id}` | `leave_type:add/edit/delete` | Delete is refused (409 `in_use`) when allocations or requests exist |
| `GET /leave-allocations?staff_id=\|role_id=`, `PUT /leave-allocations` | `leave_type:view` / `leave_type:edit` | For the request's academic year (`?academic_year_id` or `X-Academic-Year`). `PUT` replaces all rows of one staff member **or** one role |
| `GET /leave-balances/mine` | `staff_leave_request:view` | |
| `GET /leave-balances?staff_id=` | `staff_leave_approval:view` | Per type: `allocated`, `used` (approved), `pending`, `available`, `source` (staff/role/none) |
| `GET /leave-requests/working-days?start_date&end_date` | `staff_leave_request:view` or `staff_leave_approval:view` | Server computation used by the form |
| `GET/POST /leave-requests/mine`, `POST /leave-requests/mine/{id}/cancel` | `staff_leave_request:view` / `:add` | Self-service for the signed-in staff member (422 `no_staff_record` if the account has no staff record). Cancel only works on your own pending requests |
| `GET /leave-requests` | `staff_leave_approval:view` | Approval queue: `status`, `staff_id`, `leave_type_id`, `academic_year_id`, `date_from`/`date_to`, `q` (staff) |
| `POST /leave-requests` | `staff_leave_approval:edit` | On behalf of a staff member; always starts as `pending` |
| `GET /leave-requests/{id}` | `staff_leave_approval:view` | |
| `POST /leave-requests/{id}/approve`, `/reject` | `staff_leave_approval:edit` | `{note}`. Approval re-checks overlap and balance. Reject also revokes an approved request |
| `DELETE /leave-requests/{id}` | `staff_leave_approval:delete` | Refused for approved requests (reject them first) |

### Payroll

| Method and path | Permission | Notes |
|---|---|---|
| `GET/PUT /staff/{id}/salary-structure` | `staff_payroll:view` / `:edit` | `{basic_salary?, components: [{name, kind, calc_type, value}]}` replaces all lines; percentages ≤ 100; unique names |
| `POST /payroll/preview` | `staff_payroll:view` | `{year, month, staff_ids?, department_id?}` → computed payslips (nothing saved) with existing payslip id/status, warnings and totals |
| `POST /payroll/generate` | `staff_payroll:add` | `{year, month, staff_ids, regenerate_drafts}` → `{created, regenerated, skipped[{staff_id, reason}]}`. Idempotent (see below). The body has no amount fields; extra fields give 422 |
| `GET /payslips` | `staff_payroll:view` | Filters: `year`, `month`, `status`, `department_id`, `staff_id`, `q` |
| `GET /payslips/{id}` | `staff_payroll:view` | With lines |
| `GET /payslips/mine`, `GET /payslips/mine/{id}` | any staff user | Own finalized and paid payslips only; drafts are hidden |
| `POST /payslips/{id}/finalize`, `POST /payslips/bulk-finalize` | `staff_payroll:edit` | draft → finalized |
| `POST /payslips/{id}/pay` | `staff_payroll:edit` | finalized → paid; `{payment_method, paid_on (not in the future), reference?, note?}` |
| `POST /payslips/{id}/revert` | `staff_payroll:delete` | paid → finalized (payment cleared) or finalized → draft |
| `DELETE /payslips/{id}` | `staff_payroll:delete` | Drafts only |
| `GET /payslips/{id}/pdf` | `staff_payroll:view` | WeasyPrint via `app.core.pdf`. Returns 503 `service_unavailable` when Pango is missing |
| `GET /payslips/{id}/pdf-link` → `GET /payslips/{id}/pdf/signed?expires&signature` | `staff_payroll:view` / signature | 5-minute HMAC-signed link so the browser can open the PDF in a tab |
| `GET /hr/reports/payroll?year&month&department_id&status` | `payroll_report:view` | Rows, totals per department, grand totals. Finalized and paid payslips by default. `?format=csv` |

## Business rules

### Leave

- **Days are working days.** The server counts the days in `[start, end]`, excluding the weekend days from HR settings (default Saturday and Sunday). **There is no holidays table yet** (the annual calendar module comes in a later phase), so holidays are not excluded; responses say `holidays_applied: false`. `calc.working_days` already accepts a `holidays` list, so wiring one in later is a one-line change.
- **Validation:** `end >= start`, at most one year, at least one working day (`no_working_days`), inside the request's academic year (`outside_academic_year`), and no overlap with another pending or approved request of the same staff member (409 `leave_overlap`).
- **Allocation:** a staff-specific row for the year overrides the default of the staff member's login role. No row means 0 days.
- **Balance:** `available = allocated − approved days` in the year. **Pending requests do not consume balance.** Balance is checked at approval (409 `insufficient_balance`), and also at submission as an early warning (422). Unpaid leave types need no allocation and skip the balance check.
- **Approval and payroll:** approving or revoking leave in a month whose payslip is finalized or paid is refused (409 `payroll_locked`) until that payslip is reverted.
- **Notifications:** after commit, the generic `send_email` job is enqueued:
  - on submission, `hr_leave_submitted` goes to `leave_notification_email` from HR settings, if set;
  - on approval or rejection, `hr_leave_decided` goes to the staff member's email, if set.
  
  Failures are logged and never fail the request.

### Payroll

The formula is in `calc.compute_payslip`. Every amount is a `Decimal`, and each computed amount is rounded to 2 dp, half up.

| Amount | Rule |
|---|---|
| `basic` | `staff.basic_salary` |
| Line amount | The fixed value, or `basic × value / 100` |
| `gross` | basic + Σ earnings |
| `working_days` | Working days in the month (weekends excluded) |
| `lwp_days` | Working days of **approved unpaid** leave that fall inside the month (clipped to the month) |
| `lwp_deduction` | gross / working_days × lwp_days, capped at gross (0 when the month has no working days) |
| `tax` | (gross − lwp_deduction) × `payroll_tax_percent` / 100, never negative |
| `total_deductions` | Σ deduction lines + lwp_deduction + tax |
| `net` | gross − total_deductions |

- A negative net is shown as a warning in the preview and **skipped at generation** (`negative_net`).
- **Idempotent generation:**
  - payslips are unique on (staff, year, month);
  - an existing payslip is skipped (`exists_draft`, `exists_finalized`, `exists_paid`);
  - drafts are recalculated only when `regenerate_drafts=true`;
  - finalized and paid payslips are never touched;
  - an insert that races a concurrent run is caught per staff member (SAVEPOINT) and reported as skipped.
- Disabled or unknown staff are skipped with a reason.
- Payslips snapshot the staff name, staff ID, department and designation, so later profile edits don't change issued payslips.
- **Lifecycle:** `draft → finalized → paid`, with `revert` stepping back one state. Only drafts can be deleted.
- **Paying does not create an expense row.** `pay` emits a structured domain log line, `payroll.payslip_paid` (payslip_id, staff_id, period, amount, paid_on, payment_method). See "Requests" for the finance integration.

### Staff

- Staff ID: if omitted, the next number after the highest `PREFIX####` is used. It is always unique (409).
- Staff email is unique among non-deleted staff (case-insensitive, stored lowercase).
- Super admin protection: editing, disabling, deleting, or changing the photo or documents of a staff record whose login is a super admin needs a super admin. You can't disable or delete your own record.
- Profile privacy: someone else's full profile (salary, bank details, documents) needs `staff_profile_other:view` (legacy B10).

### CSV import

- The file must be `.csv`, UTF-8 (BOM allowed), at most 2 MB and 2000 rows. `first_name` is the only required column.
- Each row is validated:
  - dates are ISO;
  - gender and contract type must be known values;
  - salary is a non-negative amount with at most 2 decimals;
  - department and designation are matched by name (case-insensitive);
  - email format is checked;
  - duplicate staff IDs and emails are caught within the file and against the database.
- Unknown columns are reported and ignored.
- **All-or-nothing:** if any row has errors, nothing is created. `dry_run=true` only validates. Staff IDs missing from the file are auto-generated.

## Ported vs deliberately changed

| Legacy behaviour (docs/40, docs/31) | Rewrite |
|---|---|
| B1: anyone can change any password | No password endpoint in HR. Logins go through `users.service` (admin reset lives in Users) |
| B2: create/import unchecked, any role incl. Super Admin | `staff:add`, and role assignment through `users.service` with escalation checks |
| B3: department/designation/leave-type delete cascades to staff | Soft delete, refused (409 `in_use`) while referenced; FKs are RESTRICT |
| B4, B5, B7: SQL injection | ORM queries only; sort keys whitelisted |
| B6: `getEmployeeByRole` leaks hashes | Staff read schemas never include user data beyond username/role |
| B8, B9: missing RBAC / view-for-write | Every endpoint has an explicit key and action; saving attendance needs add/edit, disabling needs `disable_staff:edit` |
| B10: `staff_profile_other` cosmetic | Enforced on `GET /staff/{id}` and documents |
| Q1: approve date never set | `decided_at` and `decided_by_id` are always set on a decision |
| Q5: no `to >= from`, no overlap, calendar days, edits counted twice | DB CHECK + validation, overlap check, working days, own request excluded from the balance |
| Pending leave consumed balance | Only approved leave consumes balance |
| Q6: report "both" excluded disabled staff | `status=all` really means all |
| Q14: ~365 queries per profile | One query per month register |
| Payroll totals from the browser; leave deduction always 0 | Server-computed only; LWP deducted from approved unpaid leave; client totals rejected (422 on extra fields) |
| No unique payslip per month; payslip + allowances not atomic | Unique constraint; one transaction per call |
| Unguarded edit/pay/status endpoints | Permissioned state machine with audit |
| Payroll report counted unpaid payslips as outflow | Report shows finalized and paid payslips by default, filterable by status |
| Disabling without a date (non-superadmin) | Reason and effective date are always required; history kept in `staff_status_changes` |
| Delete of active staff via URL | Only disabled staff without a login |
| Tax typed as a free amount | Configurable tax % in HR settings |

**Not ported:**
- the legacy `user_permissions` per-user screen (dead);
- `Teacher.php` CRUD (dead table);
- the "Super Admin visibility" setting (`superadmin_visible`), because super admins are protected by rules instead;
- per-user currency conversion of salaries (a single base currency is assumed).

## Frontend

| Route | Component | Gate |
|---|---|---|
| `/admin/hr/staff` | Directory with department/designation/role/contract filters, search, CSV export of the page | `staff:view` |
| `/admin/hr/staff/new`, `/admin/hr/staff/[id]/edit` | Full profile form (sections, custom fields) | `staff:add` / `staff:edit` |
| `/admin/hr/staff/[id]` | Profile with tabs: profile, documents, timeline, attendance, leave, payroll (salary structure editor + payslips). Actions: photo, edit, create login, disable (reason + date), enable, delete | per action |
| `/admin/hr/staff/import` | Template download, validate (dry run), import, error report | `staff:add` |
| `/admin/hr/staff/disabled` | Disabled list with reason and date, enable | `disable_staff:view` |
| `/admin/hr/departments`, `/admin/hr/designations` | CRUD with staff counts | `department:view` / `designation:view` |
| `/admin/hr/attendance` | Daily grid (department filter, mark-all, in/out/remark, on-leave flag), monthly register + CSV, types | `staff_attendance:view` |
| `/admin/hr/leave-types` | Types (paid/unpaid) and allocations (role default or staff member, per selected academic year) | `leave_type:view` |
| `/admin/hr/leave-requests` | Approval queue (status filter, approve/reject/revoke with note, delete, add on behalf) | `staff_leave_approval:view` |
| `/admin/hr/my-leave` | Balances, my requests, apply (server working-days preview), cancel | `staff_leave_request:view` |
| `/admin/hr/payroll` | Wizard: select month/department → preview (server-computed, selectable rows) → generate → finalize → mark paid; payslip list tab; HR settings tab (`general_setting:edit`) | `staff_payroll:view` |
| `/admin/hr/payroll/payslips/[id]` | Payslip view, PDF, finalize, mark paid | `staff_payroll:view` |
| `/admin/reports/hr` | Staff report and payroll report (by department, totals), CSV | `staff_report:view` or `payroll_report:view` |

- Every view has loading, empty and error states, and toasts on mutations. Money is shown with `<Money>`. All strings are in the `hr` namespace, and the layout uses logical CSS.
- PDFs and files open through short-lived signed URLs, because the API client has no blob download.
- All navigation items above are flipped to `ready` except `teacher_ratings`.
- Vitest covers:
  - `payroll-preview-table.test.tsx`: server amounts and totals are displayed as-is, and the selectable rules;
  - `leave-components.test.tsx`: required fields, end before start, server working days, submitted values.

## Missing / later

- **Teacher ratings** (`teacher_rating`) are not implemented; the portal side comes in a later phase. The nav item stays `planned`.
- **Holidays** are not excluded from leave or payroll working days (no holidays table exists yet).
- **Half-day leave** is not supported (`days` is `Numeric(5,1)` so it can be added).
- **Attendance-based deductions** (absent days) are not applied; only approved unpaid leave is deducted.
- **Staff ID card PDF** comes later; the data endpoint exists.
- **Staff credential email** on account creation is not sent; the admin sets the password, with must-change-password on by default.
- **Staff day-wise attendance report** with an entry-mode filter, and biometric/QR attendance, are not implemented.
- **Staff self-view** of their own payslips (`/payslips/mine`) has an endpoint but no page yet (portal-style page for staff).

## Requests for foundation

1. **Alembic revision** for the 11 tables above: `staff_documents`, `staff_timeline_entries`, `staff_status_changes`, `staff_attendance_types`, `staff_attendance`, `staff_leave_types`, `staff_leave_allocations`, `staff_leave_requests`, `salary_components`, `payslips`, `payslip_lines`.
2. **Finance integration on pay.** When `finance` is stable, `payroll_service.pay` should call `finance.service.create_entry` on the expense ledger. It needs:
   - a configurable "Salaries" expense head (for example `extra["hr"]["salary_expense_head_id"]`);
   - an idempotency link, such as `payslips.expense_id` or a `source_ref` on expenses.
   
   Until then, the `payroll.payslip_paid` log line is the hook.
3. **Frontend API client:** an `api.download()` / blob helper, so PDFs and CSVs can be fetched with the bearer token instead of signed links or text parsing.
4. **Shared `validation` messages** (optional): `invalid_code` (allowed characters), `invalid_username` and `max_100`. The HR forms currently rely on server-side 422 messages for these.
5. **`MeRead.staff_id`** would avoid the extra `GET /staff/me` the profile page makes to detect "my own record".
6. **Holidays:** once the annual calendar module exists, expose a `holidays_between(start, end)` service so HR excludes holidays from working days.
7. **`CORS_ORIGINS` parsing:** `CORS_ORIGINS='["http://localhost:3104"]'` (the JSON form) parses to a single literal string in `config.CsvList`; only the comma-separated form works. Either accept JSON lists or document the CSV form.
8. **Optional:** a `staff_import` permission (legacy had none; import currently uses `staff:add`), and a `payslip` / `staff_salary` sensitive-field policy for roles that have `staff:view` but should not see bank details (currently gated by `staff_profile_other:view`).
