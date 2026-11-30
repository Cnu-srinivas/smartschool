# Student records extras, custom/system fields, student information reports, teacher ratings (phase 4)

Backend packages: `app/modules/custom_fields`, `app/modules/multi_class`, `app/modules/student_reports`, `app/modules/teacher_ratings`. Frontend features: `src/features/custom-fields`, `multi-class`, `student-reports`, `teacher-ratings`. Mocks: `src/mocks/records-handlers.ts`. Legacy references: docs/20 §6, §8, §11; docs/62 §2.13, §3.4–3.5; docs/63 §2; docs/40 and docs/50 (teacher ratings).

Nav items flipped to `ready`: `multi_class_students`, `custom_fields`, `system_fields`, `student_profile_update`, `report_student_information`, `teacher_ratings`. A portal item `teachers` (`/portal/teachers`, feature `teachers_rating`) was added.

## 1. Tables

No Alembic revision was added; the coordinator must generate one.

| Table | Module | Notes |
|---|---|---|
| `custom_field_definitions` | custom_fields | `entity` (student/staff), `key` (slug, immutable), `label`, `field_type` (text, textarea, number, date, select, multiselect, checkbox, url, email, phone), `options` JSONB, `is_required`, `validation` JSONB (`min_length`, `max_length`, `min_value`, `max_value`, `pattern`), `help_text`, `visible_on_table`, `visible_on_portal`, `sort_order`, `is_active`. UNIQUE `(entity, key)`. |
| `custom_field_system_fields` | custom_fields | Overrides only: `(entity, field_key)` unique, `is_enabled`, `is_required`, CHECK required ⇒ enabled. A missing row means shown and optional. |
| `custom_field_profile_settings` | custom_fields | Singleton: `student_enabled`, `parent_enabled`, `requires_approval`, `student_fields` / `parent_fields` (JSONB lists of editable-field keys; `custom:<key>` for custom fields). |
| `custom_field_profile_requests` | custom_fields | Portal change requests: `student_id`, `requested_by_user_id`, `requester_type`, `status` (pending/approved/rejected/cancelled), `changes` JSONB `{key: {from, to}}`, review fields. Partial UNIQUE index: one pending request per student. |
| `multi_class_enrollments` | multi_class | `(student_id, academic_year_id, class_section_id)` unique, `note`, `created_by_user_id`. Index `(academic_year_id, class_section_id)`. |
| `teacher_ratings` | teacher_ratings | `staff_id`, `academic_year_id`, `rater_user_id`, `rater_type` (student/parent), `student_id` (context), `rating` (CHECK 1–5), `comment`, `status` (pending/approved/hidden), moderation fields. UNIQUE `(rater_user_id, staff_id, academic_year_id)`. |

Every FK is `ON DELETE RESTRICT`. Values of custom fields stay in the existing `students.custom_fields` / `staff.custom_fields` JSONB columns.

## 2. Endpoints (under `/api/v1`)

Every mutation is audited; lists return `Page[T]`.

### Custom fields / System Fields / profile update

| Method and path | Access | Notes |
|---|---|---|
| `GET/POST /custom-fields`, `GET/PATCH/DELETE /custom-fields/{id}` | `custom_field` VAED | Filters `entity`, `is_active`, `q`; items carry `usage_count`. Key auto-slugged from the label; 409 `key_taken`. PATCH cannot change entity/key/type (422). Removing a select option still used → 409 `option_in_use`. DELETE with stored values → 409 `in_use`. |
| `PUT /custom-fields/order` | `custom_field:edit` | Reorder. |
| `GET /custom-fields/active?entity=` | `custom_field:view` or the entity's form perms (`student:view/add/edit` or `staff:view/add/edit`) | Active definitions for the forms. |
| `GET /system-fields/{entity}` | `system_field:view` or the entity's form perms | Registry merged with overrides (`key`, `group`, `is_enabled`, `is_required`, `can_require`). |
| `PUT /system-fields/{entity}` | `system_field:edit` | Unknown key, required on a non-requirable field, or required while hidden → 422. |
| `GET/PUT /student-profile-update/settings` | `student_profile_update` V/E | Includes `available_fields` (built-in editable fields, `available=false` when hidden by System Fields, plus `custom:<key>`). Unknown keys → 422. |
| `GET /student-profile-update/requests`, `GET .../{id}` | `student_profile_update:view` | Filter `status`, `student_id`. |
| `POST .../requests/{id}/approve`, `.../reject` | `student_profile_update:edit` | Row locked; non-pending → 409 `not_pending`. Approve re-validates and applies through the students service. |
| `GET /portal/students/{sid}/profile-update` | portal + ownership | Editable fields with current values, `can_edit`, pending/last request, custom fields flagged `visible_on_portal`. |
| `PATCH /portal/students/{sid}/profile` | portal + ownership | `{fields: {key: value}}`. Panel off → 403 `profile_edit_disabled`; key not allowed → 422 `field_not_editable`; nothing changed → 422 `no_changes`; pending exists → 409 `pending_request_exists`. Returns `{status: applied|pending, request}`. |
| `POST /portal/students/{sid}/profile-update/requests/{id}/cancel` | portal + ownership | Pending only. |

### Multi-class

| Method and path | Access | Notes |
|---|---|---|
| `GET /multi-class-students` | `multi_class_student:view` | Year-scoped. `class_section_id` (primary or extra), `only_multi_class` (default true; false = every enrolled student, used as a picker), `q`. |
| `GET /multi-class-students/{student_id}` | view | Primary enrollment + extras. |
| `PUT /multi-class-students/{student_id}` | edit | Replace the extras for the year; returns `added`/`removed`. |
| `POST /multi-class-enrollments` | add | 422 `not_enrolled` (no enrollment in the year), 422 `primary_class_section`, 409 `already_assigned`. |
| `DELETE /multi-class-enrollments/{id}` | delete | Never touches the enrollment. |

All return 403 `module_disabled` when the `multi_class` module is off.

### Student information reports (`/reports/students/...`, all GET, `?format=csv` for a CSV of up to 5000 rows)

| Path | Permission | Filters |
|---|---|---|
| `/students` | `student_report:view` | class/section/class-section, category, house, gender, status, `is_rte`, `q`. Adds columns for custom fields with `visible_on_table` (`custom_columns`). |
| `/guardians` | `guardian_report:view` | same |
| `/history` | `student_history:view` | same + `admission_year`; every enrollment across years. |
| `/login-credentials` | `student_login_credential_report:view` | Student and parent username, active, last login, must-change flag. **Never passwords.** |
| `/class-subjects` | `class_subject_report:view` | `class_id`, `class_section_id`: subjects (group or timetable), timetable teachers, periods/week. |
| `/admissions` | `admission_report:view` | student filters + `date_from`/`date_to` on the admission date. |
| `/siblings` | `sibling_report:view` | Families with 2+ students, optional class filter. |
| `/profiles` | `student_profile:view` | Printable profiles; built-in fields follow System Fields, all active custom fields. |
| `/gender-ratio` | `student_gender_ratio_report:view` | Per class-section counts + totals, boys:girls. |
| `/teacher-ratio` | `student_teacher_ratio_report:view` | Students vs distinct class teachers + timetable staff. |
| `/online-admissions` | `online_admission_report:view` | class-section, status, submission date range; `status_counts`. |

### Teacher ratings

| Method and path | Access | Notes |
|---|---|---|
| `GET /teacher-ratings` | `teacher_rating:view` | Year-scoped; `staff_id`, `status`, `q`. |
| `GET /teacher-ratings/summary` | view | Per teacher: average of approved ratings (2 dp, half-up), counts, distribution. |
| `POST /teacher-ratings/{id}/approve`, `/hide` | `teacher_rating:edit` | |
| `DELETE /teacher-ratings/{id}` | `teacher_rating:delete` | |
| `GET /portal/students/{sid}/teachers` | portal + ownership + `teachers_rating` feature | Class teachers and timetable teachers of the student's class-sections (primary + multi-class), with my rating. |
| `POST /portal/students/{sid}/teacher-ratings` | same | `{staff_id, rating 1–5, comment}`; 422 `not_your_teacher`, 409 `already_rated`. |

## 3. Business rules

- **Custom-field validation hook** (`custom_fields/hooks.py`), called by the students and hr services. Defined keys are validated and normalised per type (bounded lengths, numeric ranges, ISO dates, options, http(s) URLs, emails, phone pattern). Regex patterns are at most 200 characters, must compile, are refused when they contain nested quantifiers, and are matched with `fullmatch`. Keys without a definition are kept as stored (legacy/migrated data). Inactive definitions cannot be changed by the client and their values are carried over ("deactivating keeps data").
- **Required.** On the admin create endpoints (`POST /students`, `POST /staff`), required custom fields and System Fields marked required must be set. On update, a required value is only enforced when the request clears it. Online-admission approval and CSV imports skip these checks (they call `admit` / build rows directly).
- **System Fields** only hide or require optional built-in fields in the forms (and in the editable list and printable profile). Hidden fields keep their data.
- **Profile self-service.** Values are validated with the same schemas as the admin form (`StudentUpdate`, `GuardianUpdate`, custom definitions, required/system checks) before a request is stored. Email uniqueness and the guardian-name rule are pre-checked so a combined student + family change is applied all-or-nothing. Guardian fields change the shared family record. Writes go through `students.service.update_student` / `update_guardian` (audited there).
- **Multi-class.** The primary placement stays the single enrollment (fees, attendance records, exams, promotion use it). `students.service.list_class_section_members(class_section_id, academic_year_id, include_multi_class=True)` returns `(primary enrollment, student)` pairs: primary members by roll/name, then multi-class members. It is used by the attendance sheet (read + save) and exam student assignment; `exams.service.student_rows` also includes multi-class members for a class-section, so they appear in marks entry and results. Daily attendance stays one record per student per day: the sheet of either class shows and edits the same record. The auto-absent job and attendance reports stay primary-only. Promotion does not copy extra classes.
- **Teacher ratings.** The rater is the logged-in user, the student context must be theirs, and the teacher must teach the student in the year. New ratings are `pending`; only `approved` ones count.
- **Reports** are read-only and paged. CSV cells starting with `= + - @` are prefixed with `'`.

## 4. Ported vs changed vs legacy

| Legacy | Rewrite |
|---|---|
| Custom field edit/delete/reorder without RBAC; values in an EAV table, multi-values comma-joined | Every endpoint has a permission; values are typed JSON in the record; deleting a used definition is refused. |
| System Fields as 71 `sch_settings` columns | A registry plus override rows. |
| `student_profile_edit` plus one field list, enforced only in the view (no approval) | Separate student and parent panels, optional approval queue, server-side ownership and validation. |
| Multi-class save deleted other enrollments with their fees and attendance | Separate link rows; removal never touches enrollments. |
| Login credential report showed plain-text passwords | Username, status, last login and must-change only. |
| Report filters concatenated into SQL; 6 of 70 actions checked a privilege | Bound parameters; each report has its own key. |
| Ratings took `user_id`/`role` from POST; any staff id | The rater is the session user; teacher must teach the student; one per year. |

## 5. Edits in other modules (all additive)

- `students/service.py`: import of `custom_fields.hooks`; `admit()` cleans `custom_fields`; `create_student()` calls `check_create`; `update_student()` cleans `custom_fields` and calls `check_update`; new public `list_class_section_members()` and `multi_class_enrollment_ids()`.
- `hr/staff_service.py`: same hooks in `create_staff()` / `update_staff()`. `hr/schemas.py`: `CustomValue` also accepts `list[str]` (multiselect).
- `attendance/service.py`: `read_sheet()` and `save_sheet()` build the roster with `students_service.list_class_section_members(..., on=date)`.
- `exams/service.py`: `assign_students()` uses `list_class_section_members`; `student_rows()` includes multi-class members of the class-section; removed an unused import.
- `admissions/service.py`: new public `report_admissions()`.
- Frontend: `students/components/student-fields.tsx` (System Fields show/required), `student-create-page.tsx` and `student-details-page.tsx` (custom-field inputs and labelled display), `hr/components/staff-form-page.tsx` (the free-form key/value editor is replaced by the definition-driven inputs, plus System Fields), `hr/components/staff-profile-page.tsx` and `hr/schemas.ts` (labels, list values), `portal/components/profile-page.tsx` (self-service editor in place of the read-only hint).
- Shared: `config/navigation.ts` (6 statuses), `config/portal-navigation.ts` (new `teachers` item), `messages/en.json` (namespaces `customFields`, `multiClass`, `studentReports`, `teacherRatings`, plus `portal.nav.teachers`), `mocks/handlers.ts` (one import and one spread).

## 6. Checks

- Backend: `ruff check` and `ruff format --check` are clean. 40 tests in my four packages pass, and the students, hr, attendance and exams suites pass with the edits.
- Frontend: `typecheck` is clean. `lint` is clean for my files; the remaining errors are in the homework and transport agents' files. My 13 Vitest tests pass, and so do the students, hr and portal suites. A full run under parallel load showed timeouts in the certificates, cms and student-cv tests, which belong to other agents.

## 7. Remaining gaps

- Custom fields are not columns of the admin student and staff list pages; `visible_on_table` is used by the student report.
- The online admission form does not collect custom fields.
- The portal does not upload photos for profile changes.
- No notification is sent when a request is approved or rejected, because there is no event key for it.
- Printable profiles use browser print, not a PDF.
- The attendance reports and the auto-absent job do not include multi-class students.
- Exam students stay keyed by the primary enrollment, so a multi-class student appears in every class-section of the exam they belong to.

## 8. Requests

1. An Alembic revision for the 6 tables in §1.
2. A shared `validation` message for the custom-field key slug. `MSG_INVALID_KEY` is used as a readable fallback.
3. Optionally, a `profile_update_status` notification event.
4. No new dependencies or permission keys.
