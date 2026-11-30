# Students, admissions and academics (module report)

Owner: students agent. Backend packages: `app/modules/students`, `app/modules/admissions`, `app/modules/academics`. Frontend features: `src/features/students`, `src/features/admissions`, `src/features/academics`. Legacy reference: docs/20, docs/21 (academics parts), docs/fixes/04-academics.md.

## 1. Tables (new, owned by these modules)

| Table | Module | Purpose |
|---|---|---|
| `student_categories` | students | Legacy `categories`. Name unique (case-insensitive, among non-deleted rows). Soft delete. |
| `student_houses` | students | Legacy `school_houses`. Soft delete. |
| `disable_reasons` | students | Legacy `disable_reason`. Soft delete. |
| `student_documents` | students | Legacy `student_doc`. Holds `file_id → files`; files are served only through signed URLs. Soft delete. |
| `student_timeline_entries` | students | Legacy `student_timeline`. `is_visible_to_student` replaces `status='yes'`. Optional `file_id`. Soft delete. |
| `student_module_settings` | students | Singleton row for the admission-number generator: `auto_admission_no`, `admission_no_prefix`, `admission_no_digits`, `admission_no_next`. |
| `subject_groups` | academics | Per academic year. Name unique per year. Soft delete. |
| `subject_group_subjects` | academics | Group ↔ subject. Unique `(group, subject)`. |
| `subject_group_class_sections` | academics | Group ↔ class-section. Unique `(class_section_id, academic_year_id)`: one group per class-section per year, as in legacy. |
| `class_teachers` | academics | Staff ↔ class-section per year. Unique `(year, class_section, staff)`. |
| `timetable_entries` | academics | Replaces legacy `subject_timetable`. `(year, class_section, day_of_week 0=Mon..6, start_time, end_time, subject, staff?, room?)`. CHECK `start < end`, CHECK day in 0..6. Indexed for class/day and staff/day lookups. |
| `online_admissions` | admissions | Application: reference number (unique), status `submitted/approved/rejected`, year, class-section, applicant and guardian fields, `photo_file_id`, review data, `student_id` (unique) once approved. Soft delete. |
| `online_admission_documents` | admissions | Uploaded documents of an application. |
| `online_admission_settings` | admissions | Singleton row: `is_open`, `academic_year_id`, instructions, terms, `fields` (JSON: field → hidden/optional/required), `class_section_ids` (JSON; empty means all), `max_documents`. |

Every FK is `ON DELETE RESTRICT`. All tables have `id` identity plus `created_at` and `updated_at`. No Alembic revision was added: the coordinator must generate one.

## 2. Endpoints

All paths are under `/api/v1`. Every mutation is audited, and every list returns `Page[T]` with `?page=&size=&sort=&q=`.

### Academics

| Method and path | Permission | Notes |
|---|---|---|
| `GET/POST /classes`, `GET/PATCH/DELETE /classes/{id}` | `class` V/A/E/D | Body includes `section_ids`, which is synced into `class_sections`. Removing a section that has records, or deleting a class that has records, gives 409 `in_use`. |
| `GET/POST /sections`, `GET/PATCH/DELETE /sections/{id}` | `section` VAED | A delete removes the section's unused class-section links; if a link is used, the delete is refused with 409. |
| `GET /class-sections` | any **staff** user (`require_staff_user`) | Lookup for pickers in every module. Filters: `class_id`, `is_active`, `q`. |
| `GET /academics/staff-options` | any of `class_teacher:view/add`, `class_timetable:view/edit`, `teacher_timetable:view` | Staff picker. It avoids depending on `staff:view`. |
| `GET/POST /subjects`, `GET/PATCH/DELETE /subjects/{id}` | `subject` VAED | Name and code are unique. Filters: `type`, `is_active`. |
| `GET/POST /subject-groups`, `GET/PATCH/DELETE /subject-groups/{id}` | `subject_group` VAED | Year-scoped (`X-Academic-Year`). Conflict `class_section_has_group`. |
| `GET/POST /class-teachers`, `DELETE /class-teachers/{id}` | `class_teacher` V/A/D | Year-scoped. Filters: `class_section_id`, `staff_id`. |
| `GET /timetables/class/{cs}`, `GET /timetables/class/{cs}/subjects` | `class_timetable:view` | Subjects are the class-section's group subjects, or every active subject if it has no group. |
| `PUT /timetables/class/{cs}` | `class_timetable:edit` | Replaces the whole week. Existing ids are updated in place. A conflict gives 409 `timetable_conflict` with `details.conflicts[] = {type: class_overlap / teacher_double_booked / room_double_booked, index, message}`. |
| `GET /timetables/teacher/{staff_id}`, `GET /timetables/teacher/me` | `teacher_timetable:view` | |

### Students

| Method and path | Permission | Notes |
|---|---|---|
| `GET /students` | `student:view`, or `disable_student:view` (disabled list only) | Filters: `status` (`active`/`disabled`/`all`), `class_id`, `section_id`, `class_section_id`, `category_id`, `house_id`, `gender`, `guardian_id`, `q` (admission no., name, phone, email, national id, roll no., guardian name/phone). Enrollment columns come from the selected academic year. |
| `POST /students` | `student:add` | Creates the profile, the family (`guardian` object or existing `guardian_id` for a sibling) and the enrollment in the selected year (`class_section_id`, `roll_no`), plus optional logins. Returns `{student, credentials[]}`. |
| `GET/PATCH/DELETE /students/{id}` | `student` V/E/D | Delete is a soft delete. It also deactivates the student's login, and the parent login when the family has no other children. |
| `GET/PUT /students/settings` | view: `student:view`/`student:add`/`general_setting:view`; update: `general_setting:edit` | Admission-number generator. |
| `GET /students/import/template` | `student_import:view` | CSV template. |
| `POST /students/import/validate`, `POST /students/import` | `student_import:add` | Multipart: `file`, `class_section_id`, `all_or_nothing`, `create_logins`. Returns a report with row and column errors, plus credentials. |
| `POST /students/bulk/delete` | `student:delete` | |
| `POST /students/bulk/disable` | `disable_student:edit` | |
| `POST /students/{id}/disable`, `POST /students/{id}/enable` | `disable_student:edit` | Disable takes an optional `disable_reason_id` and `note`. |
| `POST/DELETE /students/{id}/photo` | `student:edit` | Image validated through `files.save_upload`. |
| `PUT /students/{id}/guardian`, `POST /students/{id}/guardian/separate`, `GET /students/{id}/siblings` | `student:edit` / `student:view` | Sibling linking via a shared family record. |
| `GET /guardians`, `GET /guardians/{id}` | `student:view` | Family search (sibling picker). |
| `PATCH /guardians/{id}` | `student:edit` | |
| `POST /students/{id}/logins`, `POST /students/{id}/logins/reset-password` | `student:edit` | Passwords are shown once, and are emailed only if `send_email` is set. |
| `GET /students/{id}/enrollments` | `student:view` | Enrollment history. |
| `GET/POST /students/{id}/documents`, `DELETE /students/{id}/documents/{doc}` | `student` V/E | |
| `GET/POST /students/{id}/timeline`, `PATCH/DELETE /students/{id}/timeline/{entry}` | `student_timeline` VAED | Create is multipart, with an optional file. |
| `POST /enrollments`, `PATCH /enrollments/{id}`, `DELETE /enrollments/{id}` | `student:edit` / `student:delete` | Delete works only when nothing references the enrollment. |
| `POST /enrollments/promote/preview` | `promote_student:view` | |
| `POST /enrollments/promote` | `promote_student:edit` | |
| `GET/POST /student-categories`, `/student-houses`, `/disable-reasons` (and `/{id}` GET/PATCH/DELETE) | own key VAED | Categories and houses can also be listed with `student:view/add/edit`; disable reasons with `disable_student:view/edit`. Deleting an item that students use gives 409. |

### Online admission

| Method and path | Access | Notes |
|---|---|---|
| `GET /public/admissions/form` | public | Returns the form configuration, open classes, categories and year. 404 if the module is disabled. |
| `POST /public/admissions` | public, rate-limited | Multipart: `data` (JSON), `photo?`, `documents[]`. Rate limits are 30 attempts and 5 stored applications per IP per hour. It has a honeypot `website` field. Returns `reference_no`. The applicant or guardian gets an email with the reference number. |
| `POST /public/admissions/status` | public, rate-limited (20 per 15 minutes per IP) | Needs `reference_no` and `date_of_birth`. The same 404 is returned for an unknown reference and for a wrong date of birth. |
| `GET /admissions`, `GET /admissions/{id}` | `online_admission:view` | Filters: `status`, `class_section_id`, `academic_year_id`, `q`. Documents are returned with signed URLs. |
| `PATCH /admissions/{id}` | `online_admission:edit` | Corrections, only while the application is `submitted`. |
| `POST /admissions/{id}/approve` | `online_admission:edit` | One transaction: student, family (or sibling `guardian_id`), enrollment, logins, and the photo and documents copied to the student. The application row is locked `FOR UPDATE`. |
| `POST /admissions/{id}/reject` | `online_admission:edit` | Takes a reason. |
| `DELETE /admissions/{id}` | `online_admission:delete` | Soft delete. Approved applications are kept (409). |
| `GET/PUT /admissions/settings` | `online_admission` V/E | |

## 3. Business rules

- **Deletes never cascade.** Classes, sections, subjects and lookups are soft-deleted. Before that, `academics.guards.ensure_unreferenced` probes the database: it hard-deletes the row inside a SAVEPOINT and always rolls it back. Any RESTRICT FK, including ones that other modules add later (exams, attendance, fees), therefore blocks the delete with 409 `in_use`. Link rows (class-sections, group links, class teachers, timetable periods) use `hard_delete_or_conflict`.
- **Admission numbers.** When `auto_admission_no` is on and no number is given, the next number is `prefix + zero-padded counter`. It is allocated under `SELECT … FOR UPDATE` on the settings row, and numbers already taken are skipped. When auto numbering is off, the number is required. Numbers are unique across all students, including soft-deleted ones.
- **Family.** `student_guardians` is the only parent link. Siblings share one guardian record, so a parent login (`users.guardian_id`) sees every child. Linking a student to another family retires the old family if it is left orphaned: its login is deactivated, and the record is soft-deleted when it had no login. "Separate" copies the family details into a new record.
- **Logins.** Accounts are created only through `users.service.create_user`. Passwords are random, 12 characters or more, with letters and digits, Argon2-hashed, and `must_change_password=True`. They are returned once, and emailed through the `send_email` job (template `student_login_credentials`) only on request. Usernames are the slug of the admission number for students and `p<admission_no>` for parents, with a suffix `-2`, `-3` and so on when taken.
- **Enrollments.** There is one enrollment per student per year (DB unique). Roll numbers are unique per (year, class-section), enforced by a DB partial index and checked in the service. An enrollment can only be deleted while nothing references it.
- **Promotion.** Preview first. The actions are `promote` (a new enrollment in the target class-section), `repeat` (a new enrollment in the same class-section, next year) and `leave` (the source enrollment becomes `left` with `left_on`). A source enrollment becomes `promoted` and is never deleted. Everything is validated before any write; any problem gives 409 `promotion_conflict` with a per-student list, and nothing is applied. Re-sending the same request reports `unchanged` (idempotent). Fees, transport and discounts are not copied, as in legacy.
- **CSV import.** Columns are matched by header name, and unknown or duplicated headers are rejected. The file limits are 2 MB, UTF-8, and 1000 rows. Each row gets the same validation as the form. Duplicate admission numbers, roll numbers and emails are detected inside the file and against the database. Categories and houses are given by name, and a sibling is linked through `sibling_admission_no`. With `all_or_nothing` (the default), nothing is imported when there is any error; otherwise the valid rows are imported. The import is one transaction.
- **Timetable.** End must be after start. Overlapping periods in the same class-section, a teacher teaching two classes at the same time, and a room used by two classes at the same time are all refused. A subject must belong to the class-section's subject group when it has one. Removing a subject from a group is refused while the timetable uses it.
- **Online admission.** The public endpoints need the `online_admission` module enabled and `is_open`. Uploads go through `files.save_upload` (extension + sniffed type + size) and are stored before the application row. Reference numbers are 10 random characters from an unambiguous alphabet.

## 4. Ported vs deliberately changed

| Legacy behaviour (docs/20, docs/21, fixes/04) | Rewrite |
|---|---|
| Plain-text student/parent passwords, re-mailed from `users.password` | Argon2 hashes. Shown once, reset instead of re-sent, forced change at first login. |
| Parent linkage stored twice (`students.parent_id` + `users.childs`) | One `student_guardians` link. Siblings share the family. |
| Deleting a class or session cascaded enrollments and removed "orphan" students (ACA-07) | Refused with 409 while anything references it. Soft delete otherwise. |
| Deleting a student hard-deleted fees, attendance and exams through FK cascades | Soft delete. History is kept and logins are deactivated. |
| Auto admission number taken from the *last inserted row*, with no locking | A counter under a row lock that skips numbers already taken. |
| CSV import: positional columns, silently skipped rows, stale `$insert_id` duplicates, ids for category and house | Header-name mapping, a full row and column report, all-or-nothing, names for lookups, duplicate detection. |
| Promotion without an RBAC check, upserting over existing rows | `promote_student:view` to preview and `:edit` to apply, one transaction, idempotent, no overwrite. |
| Multi-class save deleted other enrollments | **Not ported** (see §5). |
| Timetable: no clash detection, periods deleted with their attendance (ACA-14) | Clash detection. Updates in place. Removing a referenced period is refused. |
| Online admission: 6-digit reference, `submitadmission` trusted the posted id, credentials never sent (ACA-31) | Random 10-character reference. The status check needs reference + DOB. Approval runs in one locked transaction and credentials are shown and optionally emailed. |
| Online admission payment | Out of scope for this phase (no payment). |
| Many endpoints without server-side RBAC | Every endpoint declares its permission. |
| Portal document download without ownership checks | Documents are served only by signed URLs issued to permitted staff. |

## 5. Missing / not done

- **Multi-class students** (`/admin/students/multi-class`, `multi_class_student`): the shared `enrollments` table has `UNIQUE(student_id, academic_year_id)`, so a student cannot hold two enrollments in one year. Supporting it needs a foundation change: either drop or extend that constraint, or add an `enrollment_class_sections` table. The nav item stays `planned`.
- Custom-field **definitions** belong to the settings module (`custom_field`), which is not built. `students.custom_fields` accepts a validated free-form dict (at most 50 keys, scalars or lists of strings). The UI shows the values on the profile but offers no editor.
- Student CV, annual calendar and holiday types are later phases and remain `planned`.
- The student and parent portal views (timeline visible-to-student, documents, timetable) belong to phase 3. The data is already exposed so they can be built.
- Disabling a student does not deactivate their login; deleting does. This is a policy decision for the owner.
- Printable timetables and ID-card barcodes are not implemented.

## 6. Frontend

- Routes: `/admin/students`, `/admin/students/new`, `/admin/students/[id]`, `/admin/students/import`, `/admin/students/disabled`, `/admin/students/bulk-delete`, `/admin/students/categories`, `/admin/students/houses`, `/admin/students/disable-reasons`, `/admin/admissions`, `/admin/admissions/[id]`, `/admin/settings/online-admission`, and `/admin/academics/{classes,sections,subjects,subject-groups,class-teachers,timetable,teacher-timetable,promote}`.
- Public routes: `/apply` and `/apply/status`, with their own layout outside `(admin)`. They call the API with `anonymous: true`.
- The student details page has these tabs: profile (edit sheet), family (edit, link to a sibling, separate, list of siblings), enrollments (add, edit, delete), documents, timeline (permission-gated) and logins (create and reset, with a credentials dialog that shows each password once and can download them as CSV).
- There is an import wizard (upload → validation report → confirm), a promotion wizard (scope → preview → per-student action and roll number → apply, with the conflict list shown inline) and a timetable grid editor (per-day periods, client-side overlap highlighting, server conflicts shown on the offending rows).
- 18 nav items were flipped to `ready`.
- i18n namespaces: `students`, `academics`, `admissions`.
- Vitest: `features/academics/schemas.test.ts`, `features/students/schemas.test.ts` and `features/admissions/components/public-forms.test.tsx`.

## 7. Requests for the foundation

1. **FKs on `students`**: `category_id → student_categories.id`, `house_id → student_houses.id` and `disable_reason_id → disable_reasons.id`, all `ON DELETE RESTRICT`. The tables now exist. The service already guards deletes.
2. **Alembic revision** for the 14 new tables listed in §1.
3. **Multi-class**: decide the model (see §5) if `multi_class_student` is wanted.
4. **Shared `validation` messages**: `invalid_phone`, `invalid_number`, `invalid_admission_no`, `date_in_past`, `guardian_name_required`. Until they exist, the student schemas use readable English fallbacks (`MSG` in `features/students/schemas.ts`).
5. **MSW handlers** for these endpoints are not added to the shared `src/mocks/handlers.ts`. The tests use `server.use(...)`. Mock mode (`NEXT_PUBLIC_API_MOCKING`) therefore shows errors on these pages.
6. **Optional**: add `staff_id` to `MeRead`, so the teacher-timetable page can default without calling `/timetables/teacher/me`.
7. **Optional**: add a `students` section to the generated `config/README.md` table once the statuses are regenerated.
8. **No new dependencies and no new permission keys.** `GET /class-sections` uses `require_staff_user()` rather than a catalog key, because every module's pickers need it. If you prefer a key, add something like `class_section_lookup:view`, or grant it through `class:view`.
