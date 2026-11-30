# Module report: attendance + exams

Owner: attendance-exams agent. Backend packages `app/modules/attendance`, `app/modules/exams`; frontend `src/features/attendance`, `src/features/exams`.

Legacy references: `docs/21` (attendance), `docs/22` (offline exams), `docs/12` §3–4, `docs/63` §4–5, `docs/fixes/04-academics.md`.

## Contents

1. Tables
2. Endpoints
3. Attendance rules
4. Exam computation rules
5. Frontend
6. Ported, changed and not ported
7. Missing / follow-ups
8. Requests for foundation
9. Checks run

---

## 1. Tables

All tables have `id` BIGINT identity and `created_at`/`updated_at`. Foreign keys are `ON DELETE RESTRICT` unless noted. Enums are VARCHAR plus a CHECK constraint.

### Attendance

| Table | Purpose | Key constraints |
|---|---|---|
| `attendance_types` | Configurable types: `code`, `name`, `short_code`, `counts_as_present`, `present_weight` (0 < w ≤ 1), `is_holiday`, `is_system`, `is_active`, `sort_order` | unique `lower(code)`; CHECK on the weight range |
| `attendance_holidays` | Non-working days, school-wide (`class_section_id` NULL) or for one section | unique `(date, class_section_id)` NULLS NOT DISTINCT |
| `attendance_class_section_settings` | Per class-section `cutoff_time` (auto-absent) and `late_after` (biometric) | unique `class_section_id` |
| `student_attendances` | One record per enrollment/date/period: type, remark, in/out time, `source` (manual, auto_absent, biometric, leave), `leave_request_id`, `marked_by_user_id`, `class_section_id` at marking time, `period_id`, `subject_id`, `period_label` | **unique `(enrollment_id, date, period_id)` NULLS NOT DISTINCT**; index `(class_section_id, date)` |
| `student_leave_requests` | Leave: `enrollment_id`, `from_date`/`to_date`, `reason`, `document_file_id`, `status` (pending, approved, rejected, cancelled), applicant, reviewer, `reviewed_at`, `review_note` | CHECK `from_date <= to_date` |
| `attendance_devices` | Biometric/RFID device registry: `name`, `serial_number`, `location`, `secret_salt`, `is_active`, `last_seen_at`, soft delete | unique `lower(serial_number)` where not deleted |
| `attendance_device_punches` | Raw punch log: `device_id`, `punch_id`, `user_code`, `punched_at`, `direction`, `status`, `enrollment_id`, `attendance_id`, `payload` JSONB | **unique `(device_id, punch_id)`** |

Global attendance settings live in `school_settings.extra["student_attendance"]`, the documented namespace for module settings: `edit_window_days` (default 7; null means unlimited), `weekly_off_days` (default `[6]`, Sunday), `auto_absent_enabled` (default true). The mode is read from `school_settings.attendance_mode`.

### Exams

| Table | Purpose | Key constraints |
|---|---|---|
| `grading_scales` | Named scale, soft delete | unique `lower(name)` where not deleted |
| `grading_bands` | `min_percent`, `max_percent` (both inclusive, Numeric(5,2)), `grade`, `grade_point`, `remark`. Owned by the scale: FK **CASCADE**, replaced as a whole | CHECK `0 ≤ min ≤ max ≤ 100`; unique `(scale, min_percent)` |
| `mark_divisions` | Divisions by overall % (both bounds inclusive; overlaps refused in the service) | CHECK bounds; unique `lower(name)` |
| `exam_groups` | `exam_type` (marks, grade_only, gpa, average), `grading_scale_id`, `rank_method` (competition, dense), `absent_policy` (fail, exclude), `consolidated_pass_percent`, soft delete | unique `lower(name)` |
| `exams` | Per group and academic year: `overall_pass_percent`, `use_exam_roll_no`, `is_published`, `published_at`/`_by`, `ranks_generated_at`, soft delete | unique `(group, year, lower(name))` |
| `exam_group_links` | Linked exams and their `weightage` for the consolidated result | unique `(group, exam)`; CHECK `0 < w ≤ 100` |
| `exam_subjects` | Schedule row per exam, class-section and subject: date, start time, duration, room, `max_marks`, `pass_marks`, `credit_hours` | unique `(exam, class_section, subject)`; CHECK `max > 0`, `0 ≤ pass ≤ max` |
| `exam_students` | Assigned enrollments: `exam_roll_no`, `teacher_remark`, `rank` (snapshot from "generate ranks") | unique `(exam, enrollment)` |
| `exam_marks` | `status` (present, absent, exempt), `marks`, `note`, `entered_by` | **unique `(exam_student, exam_subject)`**; CHECK that marks are set (≥ 0) exactly when the status is present |
| `exam_print_templates` | Admit card and marksheet designs: headings, footer, three signature labels, `show_*` toggles, `is_default` | at most one default per kind (partial unique index) |

No results are stored except the rank snapshot.

## 2. Endpoints

All paths are under `/api/v1`. The permission keys come from `core/permissions.py`.

### Attendance

| Method and path | Permission | Notes |
|---|---|---|
| GET/PATCH `/attendance/settings` | any attendance key / `student_attendance:edit` | edit window, weekly off days, auto-absent switch |
| GET `/attendance/class-sections`, `/attendance/subjects`, `/attendance/class-sections/{id}/students` | any attendance key | pickers (the students list is keyed by enrollment id) |
| GET `/attendance/class-section-settings`; PUT `/{cs_id}` | `student_attendance:view` / `:edit` | cut-off and late-after times |
| GET/POST/PATCH/DELETE `/attendance/types[/{id}]` | view: any attendance key; write: `student_attendance:edit` | system types cannot be deleted or deactivated |
| GET/POST/DELETE `/attendance/holidays[/{id}]` | `student_attendance:view` / `:edit` | |
| GET `/attendance/sheet?class_section_id&date[&period_id]` | `student_attendance:view` | roster, marks, `on_leave`, `can_mark`, `lock_reason` |
| PUT `/attendance/sheet` | `student_attendance:add` or `:edit` | idempotent upsert, detailed in §3 |
| GET `/attendance/by-date` (`format=csv`) | `attendance_by_date:view` | read-only sheet |
| GET `/attendance/reports/monthly-register` (`year`, `month`, `format`) | `attendance_report:view` | |
| GET `/attendance/reports/student-summary` (`date_from`, `date_to`, `attendance_type_id`, `format`) | `student_attendance_type_report:view` | |
| GET `/attendance/reports/daily-summary` (`date`, `format`) | `daily_attendance_report:view` | |
| GET `/attendance/reports/period-summary` (`format`) | `student_period_attendance_report:view` | |
| GET/POST/PATCH/DELETE `/attendance/leave-requests[/{id}]`, POST `/{id}/approve`, `/{id}/reject` | `student_leave` V/A/E/D; approve and reject need edit | |
| POST `/attendance/devices/punches` | **device HMAC**, no user session | see §3 |
| GET `/attendance/devices` | `student_attendance:edit` or `biometric_attendance_log:view` | |
| POST/PATCH/DELETE `/attendance/devices[/{id}]`, POST `/{id}/rotate-secret` | `student_attendance:edit` | the secret is returned only on create and rotate |
| GET `/attendance/biometric-log` | `biometric_attendance_log:view` | |
| GET `/portal/students/{sid}/attendance?year&month` | portal user + ownership | features `attendance` + module `student_attendance` |
| GET/POST `/portal/students/{sid}/leave-requests`, POST `/{leave_id}/cancel` | portal user + ownership | feature `apply_leave`; no past start dates; only pending requests can be cancelled |

### Exams

| Method and path | Permission |
|---|---|
| GET `/exam-lookups/class-sections`, `/exam-lookups/subjects` | any exam key |
| `/grading-scales` CRUD (PATCH replaces the bands) | `marks_grade` VAED |
| `/mark-divisions` CRUD | `marks_division` VAED |
| `/exam-groups` CRUD | `exam_group` VAED |
| GET/PUT `/exam-groups/{id}/links` (per academic year) | `link_exam` V/E |
| GET `/exam-groups/{id}/consolidated-results?class_section_id` | `exam_result:view` |
| `/exams` CRUD (list is per academic year; GET by id accepts any exam key) | `exam` VAED |
| POST `/exams/{id}/publish`, `/unpublish` | `exam_publish:edit` |
| GET/POST/PATCH/DELETE `/exams/{id}/subjects[/{sid}]` | `exam_subject` V/E |
| GET `/exam-schedule?class_section_id&exam_id` | `exam_schedule:view` |
| GET/POST `/exams/{id}/students`; PATCH/DELETE `/{esid}` | `exam_student` V/E |
| GET/PUT `/exams/{id}/subjects/{sid}/marks` | `exam_marks` V/E |
| GET `/exams/{id}/subjects/{sid}/marks/template` (CSV) | `marks_import:view` |
| POST `/exams/{id}/subjects/{sid}/marks/import?dry_run` (multipart CSV) | `marks_import:add` |
| GET `/exams/{id}/results?class_section_id&format` | `exam_result:view` |
| GET `/exams/{id}/marks-report` | `exam_marks_report:view` |
| POST `/exams/{id}/ranks` `{class_section_id}` | `generate_rank:edit` |
| GET `/exams/{id}/rank-report` | `rank_report:view` |
| GET `/exams/{id}/marksheets.pdf?class_section_id[&exam_student_id&template_id&encoding]` | `print_marksheet:view` |
| GET `/exams/{id}/admit-cards.pdf` (same parameters) | `print_admit_card:view` |
| `/exam-print-templates` CRUD | `design_admit_card` or `design_marksheet` by kind (checked in the service) |
| GET `/portal/students/{sid}/exam-results`, `/{exam_id}`, `/{exam_id}/marksheet.pdf`, `/portal/students/{sid}/exam-schedule` | portal user + ownership; feature `examinations`; published exams only |

`encoding=base64` on the PDF endpoints returns JSON `{filename, content_type, data}`. This is needed because the shared API client cannot receive binary bodies; see §8.

## 3. Attendance rules

### Mode

- `attendance_mode=daily`: `period_id` must be omitted (`422 period_not_allowed`).
- `attendance_mode=period`: `period_id` is required (`422 period_required`).

**Period contract.** `period_id` is the academics module's timetable period id. It is stored without an FK, so deleting a period never deletes attendance history (legacy quirk #4). The client may also send `subject_id` (FK to `subjects`) and a free `period_label`. The period screen currently asks for a period number and a subject. Once academics exposes the day's timetable periods, the frontend can pass those ids unchanged.

### Marking lock

Marking is refused with a 409 whose `code` is the reason. The reasons are checked in this order:

1. `future_date`
2. `outside_academic_year`: the date must fall inside the requested academic year.
3. `holiday`: a school-wide or section holiday.
4. `weekly_off`
5. `edit_window_closed`: `today − date > edit_window_days`. Super admins bypass this check only.

"Today" is computed in `school_settings.timezone`.

### Upsert

`PUT /attendance/sheet` is idempotent and uses `INSERT … ON CONFLICT (enrollment, date, period) DO UPDATE`:

- Only rows that are new or changed are written; unchanged rows are counted as `unchanged`.
- Creating a record needs `:add`. Changing a saved record needs `:edit`. Auto-absent records count as "new", so `:add` is enough to correct them.
- `mark_all_type_id` fills every roster row that has no explicit record.
- Holiday types and inactive types are rejected.
- In and out times are cleared for types that do not count as present.
- Each save writes one audit row, `save_sheet` on entity `attendance_sheet`.
- A domain event `attendance.sheet_saved` carries the absent enrollment ids, limited to rows written in this save. Re-saving an unchanged sheet does not emit them again.

### Roster

The roster is the enrollments of the academic year and class-section with `status=active`, where the student is not deleted, `is_active`, and `enrolled_on` is null or on or before the date.

### Percentages

The same rule is used in every report:

- `working_days` = marked records whose type is not a holiday type.
- `present_days` = sum of `present_weight` over records whose type counts as present. Half day counts 0.5; legacy counted it as a full day.
- `percentage = present_days / working_days × 100`, rounded half-up to 2 decimals. It is null when there are no working days.
- Unmarked days are not counted.

### Auto-absent

The job is `app/modules/attendance/jobs.py::auto_mark_absent`, an ARQ cron at minutes 0, 15, 30 and 45. It uses the current academic year and does nothing when any of these holds:

- the mode is period;
- the switch is off;
- today is a weekly off day;
- today is outside the current year.

For every class-section whose `cutoff_time` is set and where local time ≥ the cut-off, and which has no holiday today, it inserts `absent` records with `source=auto_absent` for roster students who have no record. It uses `ON CONFLICT DO NOTHING`, so it is idempotent. Nothing is hard-coded.

### Leave

- Staff create, edit (pending only), approve, reject and delete requests. Students and parents apply and cancel through the portal, subject to ownership and the `apply_leave` feature.
- Validation:
  - `from ≤ to`;
  - at most 90 days;
  - inside the enrollment's academic year;
  - no overlap with another pending or approved request (409 `overlapping_leave`);
  - a portal document must have been uploaded by the same user.
- Approval writes `leave` records (`source=leave`, `leave_request_id`) for every working day in the range. A day already marked with a present-counting type is left alone.
- Rejecting an approved leave (revoke) or deleting it removes exactly those records.
- The sheet shows `on_leave` for students with approved leave on that day.

### Biometric ingestion

`POST /attendance/devices/punches` takes these headers:

- `X-Device-Serial`
- `X-Timestamp`: unix seconds, accepted within ±300 s.
- `X-Signature`: `hex(HMAC_SHA256(device_secret, "<ts>." + raw_body))`.

Body:

```json
{"punches": [{"punch_id": "8841", "user_code": "<admission_no>", "punched_at": "2026-09-29T07:58:10+05:30", "direction": "in"}]}
```

A naive `punched_at` is read in the school timezone. Batches hold at most 500 punches.

**Device secret.** The secret is not stored. It is derived as `HMAC(SECRET_KEY, "attendance-device:<id>:<salt>")` and shown once. Rotating the secret changes the salt.

**Authentication failures.** A bad signature, unknown serial or inactive device returns `401 invalid_signature`. A timestamp out of range returns `401 stale_request`.

**Idempotency.** Punches are idempotent on `(device, punch_id)`. A replay returns the original status with `duplicate: true`.

**Outcomes:**

| Situation | Status | Effect |
|---|---|---|
| First punch of a working day | `applied` | Creates a daily record: `present`, or `late` after the section's `late_after` time, with `in_time`. |
| Existing auto-absent record | `applied` | The record is replaced; the punch proves presence. |
| Later biometric punch | `updated` or `ignored` | Extends `in_time`/`out_time`. |
| Existing manual or leave record | `updated` or `ignored` | The type is never changed; only an empty in/out time is filled. |
| No student with that admission number | `unknown_user` | Logged only. |
| No active enrollment in the year that contains the date | `not_enrolled` | Logged only. |
| Holiday or weekly off | `non_working_day` | Logged only. |

Staff punches are out of scope (HR owns staff attendance) and are logged as `unknown_user`.

## 4. Exam computation rules

These rules are implemented once, in `app/modules/exams/computation.py`, which contains only pure functions. Every screen, CSV, PDF and portal view uses them.

### Rounding and grade lookup

- Every percentage and GPA is rounded half-up to 2 decimals.
- The rounded value is the one that is displayed, compared with pass percentages and looked up in the scale.
- The band lookup is `min_percent ≤ pct ≤ max_percent`.
- Bands are validated: no overlap, no gap (each band starts exactly 0.01 above the previous maximum), coverage of 0–100 and unique grades. GPA groups also need a grade point on every band.
- Example: with bands `0–32.99` and `33–100`, 32.99 falls in the first band, 33.00 in the second, and 32.995 rounds to 33.00.

### Per subject

| Status | Treatment |
|---|---|
| present | Counted. `% = marks / max × 100`. Passed iff `marks ≥ pass_marks`, inclusive. |
| exempt | Not counted in totals, credits or pass rules. |
| absent, policy `fail` (default) | Counted as 0 marks and the subject fails. |
| absent, policy `exclude` | Treated like exempt. |
| no entry | Status `missing`, and the result is `incomplete`. |

Marks are validated server-side: `0 ≤ marks ≤ max_marks`, at most 2 decimals, marks only when present. A save is all-or-nothing and returns `422 invalid_marks` with a per-row list in `details.rows`.

### Overall

- `total_obtained` and `total_max` are summed over counted subjects.
- `percentage = total_obtained / total_max × 100`.
- The grade is looked up from the percentage.
- For GPA exams, `gpa = Σ(grade_point × credit_hours) / Σ credit_hours` over counted subjects with credit hours > 0. It is null if there are none.

### Status by exam type

- **marks** and **grade_only**: the maths is identical; grade_only screens show grades instead of numbers. The result is pass iff every counted subject passed AND (`overall_pass_percent` is unset OR the percentage is at least that value).
- **gpa**: the same pass rule as marks. Students are ranked by GPA; legacy ranked GPA exams by percentage.
- **average**: pass iff the percentage is at least `overall_pass_percent`, which is required for this type. Subject pass marks are reported but do not decide the result.
- **incomplete**: any subject is missing, or no subject is counted.

The hard-coded "> 40 %" rule and the marksheet-only "absent ⇒ fail" rule from legacy are **not** ported; absence is handled only by the absent policy.

### Ranks

- Ranks are computed live on every results view. "Generate ranks" stores a snapshot in `exam_students.rank`, which the rank report and the portal use.
- Only complete results are ranked.
- Passed students are ranked before failed ones. Within each group, students are ordered by the key (GPA or percentage) descending.
- Ties share a rank. Competition ranking gives 1, 1, 3 (the default); dense ranking gives 1, 1, 2. The method is configured per group.
- The failed group continues the numbering after the passed group.

### Consolidation (linked exams)

- At least 2 exams of the group and year are linked, with weightages summing to exactly 100.
- `percentage = Σ(exam_pct × w) / 100`, and the same formula gives the GPA. Legacy averaged GPAs and ignored the weightages.
- The grade is looked up from the scale.
- The result is incomplete if any linked result is missing or incomplete.
- For non-average groups, the result is pass iff every linked exam passed AND (`consolidated_pass_percent` is unset OR it is met).
- For average groups, only the percentage rule applies. If no consolidated pass percent is set, it falls back to "all linked exams passed".
- A per-subject weighted percentage is given for subjects counted in every linked exam.

### Divisions

A division is the one whose inclusive range contains the rounded percentage.

### Lock and publish

- Publishing locks marks, subjects, students and the pass percent (`409 exam_published`). Changing a group's rules while it has published exams is also refused. Changing band values of a scale used by published exams is refused too.
- Publishing is idempotent: a repeat call does not send a second notification.
- The first publish emits the log event `domain_event event_name=exams.results_published` with `exam_id` and `student_ids`. This is the notification hook for the communications module; nothing is sent from the exams module.
- Unpublishing re-opens editing.

### PDFs

- PDFs are rendered with WeasyPrint through `app.core.pdf.render_pdf` from `exams/templates/pdf/exams/{marksheet,admit_card}.html`.
- They carry the school name, address, phone, email and logo; the logo is read from storage and inlined as a data URI.
- Design template options apply.
- The portal marksheet contains only the requesting student's page, and only for a published exam.

## 5. Frontend

| Route | Component |
|---|---|
| `/admin/attendance`, `/admin/attendance/period` | Marking grid. Class-section and date pickers; a period number, subject and label in period mode. |
| `/admin/attendance/by-date`, `/admin/attendance/period/by-date` | Read-only sheet with per-type counts and CSV export. |
| `/admin/attendance/leave` | Leave approval list: status and section filters, approve, reject or revoke with a note, delete, add on behalf of a student. |
| `/admin/attendance/devices` | Device registry. Create shows the secret once, with a copy button and the signing hint; rotate, activate/deactivate and delete are available. |
| `/admin/attendance/settings` | Settings: general (edit window, weekly off days, auto-absent), attendance types, holidays, per-section cut-off and late-after times. |
| `/admin/reports/attendance` | Tabs gated per report permission: monthly register, student summary, daily summary, period summary, biometric log. Each has server CSV export. |
| `/admin/exams/groups` | Exam groups CRUD. The exam-type help text explains each computation. |
| `/admin/exams/groups/[groupId]` | Exams list (create, edit, delete, publish), linked-exam weightage editor, consolidated results. |
| `/admin/exams/groups/[groupId]/exams/[examId]` | Tabs: schedule editor, students (assign all, exam roll number, remark), marks entry, results. Each tab is permission-gated. |
| `/admin/exams/schedule`, `/admin/exams/results` | Schedule view; results with ranks, rank generation, CSV and per-student or per-section marksheet PDFs. |
| `/admin/exams/grades` | Grading-scale editor with live band validation (overlap, gap, coverage). |
| `/admin/exams/marks-divisions` | Divisions CRUD. |
| `/admin/exams/admit-cards`, `/admin/exams/marksheets` (+ `/print`) | Design templates and PDF printing, either all students or one. |
| `/admin/reports/exams` | Marks report and rank report. |

**Marking grid.** Letters or digits pick a type and move focus to the next row; the arrow keys move between rows. The grid has mark all and mark unmarked, a remark per student, a dirty count and highlight, and a `beforeunload` warning. It saves only the changed rows. Locked days show a banner.

**Marks entry.** A spreadsheet-style grid per subject paper:

- status select, marks and note per student;
- Enter and the arrow keys move between rows;
- per-cell client validation that mirrors the server, with server row errors mapped back;
- an all-or-nothing bulk save that sends only changed rows;
- CSV template download and import with a dry-run preview before confirming;
- read-only when the exam is published.

`src/features/attendance/components/option-select.tsx` is shared by both features.

Tests:

- `features/attendance/grid-state.test.ts` and `components/attendance-grid.test.tsx`: keyboard marking, lock, save payload through MSW.
- `features/exams/validation.test.ts`: marks cell rules, save plan, server errors, band validation.

The i18n namespaces are `attendance` and `exams`. Every page has loading, empty and error states and toasts, and uses `<Can>` / `RequirePermission` gating.

The following navigation items were flipped to `ready`:

- `student_attendance`, `attendance_by_date`, `period_attendance`, `period_attendance_by_date`, `student_leave`;
- `exam_groups`, `exam_schedule`, `exam_results`, `admit_card_design`, `admit_card_print`, `marksheet_design`, `marksheet_print`, `grades`, `marks_divisions`;
- `report_attendance`, `report_examinations`.

## 6. Ported, changed and not ported

**Ported:**

- Attendance types, daily and period marking, attendance by date, holidays.
- Per-section cut-off, auto-absent, biometric push and its log.
- Student leave: apply, approve, reject.
- Attendance reports: register, type report, daily, period.
- Exam groups, exams, schedule, assigning students, marks entry and CSV import, teacher remarks.
- Grades, divisions, linked exams with weightages, rank, publish.
- Admit card and marksheet design and printing (PDF).
- Rank and marks reports, portal results.

**Deliberately changed (legacy bugs not ported):**

- **Grades and divisions:** bands use natural `min`/`max` semantics and are validated (legacy had the fields inverted, divisions never matched, and overlaps and gaps were allowed).
- **Results:** all computation happens in one service instead of disagreeing views. There is no hard-coded 40 % rule; the absent rule is a single configurable policy; average, GPA and marks rules are explicit.
- **Ranks:** ties handled with competition or dense ranking. GPA exams rank by GPA. CGPA applies the weightages. Division by zero is guarded.
- **Auto-absent:** uses each section's configured cut-off in the school timezone and respects holidays and weekly off days (legacy hard-coded `>= 11:00` and ignored holidays).
- **Uniqueness in the database:** attendance per enrollment/date/period and marks per student/subject (legacy enforced both in PHP only).
- **Validation:** marks are validated server-side; `pass ≤ max` is enforced; lowering max below the entered marks is refused.
- **Biometric:** secrets are per device and requests are HMAC-signed with replay protection. Punches are idempotent and saving works (legacy never saved student punches).
- **Leave:** approved leave is written into attendance; approval is RBAC-checked.
- **Notifications:**
  - Publishing emits its event once. Legacy notified from an empty exam and re-sent on every save.
  - Attendance saves emit absentees only for rows that changed. Legacy re-sent absence SMS on every save.
- **Deletes:** deleting a timetable period can no longer delete attendance (no FK), and exams, papers and students that have marks cannot be deleted.
- **Half day:** a configurable weight (0.5) instead of counting as a full present day.

**Not ported:**

- QR attendance (a paid add-on whose source is absent).
- `late_with_excuse` as a seeded type; it can be created as a custom type.
- Student attendance schedules (entry windows per type); only `late_after` is kept.
- The public-website result lookup (a privacy risk).
- Emailing the marksheet (communications will subscribe to events).
- The "legacy generation" exam controllers.
- Background images and custom fields on templates.
- Online exams (a later phase).

## 7. Missing / follow-ups

- **Notifications.** Absence, leave and result-published notifications are emitted only as log `domain_event`s (`attendance.sheet_saved`, `attendance.auto_absent`, `attendance.leave_applied`, `attendance.leave_reviewed`, `exams.results_published`). The communications module should subscribe or provide a hook.
- **Class-teacher restriction.** Limiting teachers to their own class-sections for marking, leave approval and marks entry is not implemented; RBAC only. It needs the academics class-teacher and timetable data.
- **Period picker.** The period screen does not list the day's timetable periods. It should read them from the academics timetable once that API is available.
- **Portal pages.** Only the backend exists; the frontend portal pages are phase 3.
- **HR staff attendance report.** The `report_attendance` page contains only the student reports. HR can add a tab for `staff_attendance_report`.
- **Not run in a browser.** The frontend was not run against a live backend. The dev database has no module tables until the coordinator creates the migrations. `next build` was not run either.
- **PDF rendering locally.** Pango is not installed on this machine, so the PDF tests render the Jinja HTML and stub WeasyPrint. The Docker image has Pango.

## 8. Requests for foundation

1. **Alembic revision** for all 17 tables in §1. It must keep the `NULLS NOT DISTINCT` uniques on `student_attendances` and `attendance_holidays`, and the partial unique indexes.
2. **Seeds:** call `app.modules.attendance.service.ensure_default_types(db)` from `app.seeds`. It is idempotent and is also called lazily on first use. It creates present, late, absent, half_day (0.5), leave and holiday.
3. **Binary downloads in the API client:** add `api.blob(path, {query})` (or `responseType: "blob"`) to `src/lib/api-client.ts`. The PDF endpoints then work without the `encoding=base64` workaround, which can remain as an option.
4. **`app/core/audit._jsonable`** should serialise `datetime.time`. I work around this in `update_section_setting`.
5. **Permission catalog (optional but cleaner):** a dedicated `attendance_device` resource (VAED) for the device registry, which currently uses `student_attendance:edit`, and an `attendance_setting` resource (VE) for attendance settings and cut-offs.
6. **Shared messages:** nothing was added to shared namespaces. The `status` namespace could add `pass`, `fail` and `incomplete` (I use my own `exams.result_*` labels).
7. **MSW handlers** for `/attendance/*` and `/exams/*` are not in `src/mocks`, so mock mode shows these pages empty. My tests use `server.use(...)`.
8. **Settings UI:** expose `school_settings.extra.student_attendance` in the general settings page if desired. My own settings page already edits it through `PATCH /attendance/settings`.

## 9. Checks run

- Backend:
  - `uv run ruff check`: passed.
  - `uv run ruff format --check`: passed.
  - `uv run pytest tests/modules/attendance tests/modules/exams`: 91 passed. This includes 44 pure computation tests covering each exam type, weightages, ties (competition and dense), absent and exempt handling, and the grade boundaries 32.99 / 32.994 / 32.995 / 33.00.
  - Full `uv run pytest`: **452 passed**.
- Frontend:
  - `npm run lint`: clean.
  - `npm run typecheck`: clean.
  - `npm run test`: 82 passed; 22 of them are this module's.
