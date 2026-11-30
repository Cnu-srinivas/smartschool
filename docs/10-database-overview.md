# 10 - Database overview

This page covers the database behind Smart School (QDOCS, CodeIgniter 3.1.13). It is based on:

- `application/controllers/install/database.sql`. This is the schema the web installer loads. Its header says "Smart School DB version 7.1.0, Tables added: 191".
- The models in `application/models/*.php` (153 files) and the controllers that call them.
- `application/migrations/` and `backup/database_backup/`. Both are **empty** in this copy. `config/migration.php` sets `migration_enabled = FALSE`. The install SQL is the only schema definition in the repository.

Related pages:

- [11-database-tables.md](11-database-tables.md) is a reference for every table.
- [12-database-data-flows.md](12-database-data-flows.md) shows how records move between tables.

---

## 1. Engine, charset and installation

| Item | Value | Where |
|---|---|---|
| RDBMS | MySQL 8 style dump (e.g. `int` without display width, `utf8mb3` names). MariaDB also works. | `database.sql` |
| Engine | `InnoDB` for all 191 tables | `ENGINE=InnoDB` on every `CREATE TABLE` |
| Table charset | `utf8mb3` (3-byte UTF-8) for all 191 tables. 9 columns also declare `COLLATE utf8mb3_general_ci`. Emoji and other 4-byte characters **cannot** be stored. | `DEFAULT CHARSET=utf8mb3` |
| Dump session | `SET SQL_MODE = "NO_AUTO_VALUE_ON_ZERO"`, `SET NAMES utf8mb4`, `time_zone = +00:00`, wrapped in `START TRANSACTION` | top of `database.sql` |
| CI connection | `dbdriver = mysqli`, `char_set = utf8`, `dbcollat = utf8_general_ci` | `application/config/database.php` (credentials not reproduced here) |
| Keys | Each table has an `id int` PK with AUTO_INCREMENT. Only `migrations` has no `id`. PKs, 257 secondary `ADD KEY`s and 232 foreign keys are added **after** the data, in `ALTER TABLE` blocks (indexes start near line 5348, AUTO_INCREMENT near 6752, constraints near 7890). | `database.sql` |
| Unique keys | Only three: `leave_types.type`, `staff.employee_id`, and a FULLTEXT key on `custom_fields.field_values`. Other uniqueness rules, such as one `student_session` per student per session, are enforced **only in PHP**. | index section |
| Foreign keys | 232 constraints. 222 are `ON DELETE CASCADE`, 5 are `ON DELETE SET NULL` (`student_session.vehroute_id / route_pickup_point_id / hostel_room_id`, `sidebar_menus.permission_group_id`, `sidebar_sub_menus.permission_group_id`), and 5 use the default (restrict), for example `annual_calendar.session_id` and the `share_content_for.*` links. | constraints section |

**How installation works.** `application/controllers/install/Start.php` runs the whole file with `mysqli_multi_query()`. It then inserts the first `staff` row (employee_id `9000`, name "Super Admin", with the password hashed by `Enc_lib::passHashEnc`, which is PHP `password_hash`) and a `staff_roles` row that links that staff to role id 7 (Super Admin). Finally it sets `$config['installed']`.

> **Cascades are dangerous.** Nearly every FK cascades. Deleting a `sessions` row wipes that session's `student_session`, fee masters, subject groups, timetable, exams and more. Deleting a `students` row removes its `student_session` rows and, through them, all fees, attendance and exam results. Deleting a `classes` or `sections` row cascades to `student_session`. Take a backup before any manual `DELETE`. The app writes backups to `backup/database_backup/` (`controllers/admin/Admin.php` and `controllers/Cron.php`).

---

## 2. Naming conventions and quirks

- **Table names** are `snake_case`. They are mostly plural (`students`, `classes`, `books`), but many are singular (`staff`, `item`, `hostel`, `lesson`, `topic`, `income`, `department`).
- **Link tables** are named after the two sides: `class_sections`, `subject_group_subjects`, `subject_group_class_sections`, `fee_groups_feetype`, `staff_roles`, `roles_permissions`, `vehicle_routes`, `route_pickup_point`.
- **Long compound names** come from the exam module. The prefix `exam_group_class_batch_exam*` is left over from older "class batch" terminology.
- **FK columns** are `<referenced_table_singular>_id` (`student_id`, `class_id`, `staff_id`), with exceptions:
  - `staff.department` and `staff.designation` hold ids without an `_id` suffix.
  - `exams.sesion_id` is misspelled.
  - `item_issue.issue_to` and `issue_by` point to staff.
  - `homework.created_by` and `evaluated_by` point to staff.
  - `annual_calendar.holiday_type` points to `holiday_type.id`.
- **Misspellings are part of the schema.** Do not "fix" them without changing all the PHP that uses them: `attendence` (`attendence_type`, `student_attendences`, `student_attendence_schedules`, `staff_attendence_schedules`, `exam_group_exam_results.attendence`), `libarary_members`, `student_fees_deposite`, `student_refrence`, `addons.unistall_by`, `subject_syllabus.lacture_video`.
- **Ghost tables.** Some models still reference tables that are **not** in the 7.1.0 schema. That code is dead or legacy, and it fails if called. Examples:
  - `exam_results` (`Examresult_model::add_exam_result`, `Examstudent_model`, `Mark_model`)
  - `student_sibling` (`Student_model::add_student_sibling`)
  - `teacher_subjects`, `timetables`, `class_batches`, `class_batch_subjects`, `fee_class_section_group`, `feecategory`
  - `teachers`, `accountants`, `librarians`, `lang_pharses`, `role_permissions`, `user_permissions`, `module_permissions`, `question_options`, `question_answers`, `staff_documents`, `student_subject_groups`, `student_vehicle_months`

  Some other names belong to add-ons that create their own tables, such as `online_course_payment`.
- **Legacy tables that are still created** but replaced by newer designs:
  - `feemasters` and `student_fees`, replaced by the fee-group tables
  - `exams` and `exam_schedules`, replaced by the `exam_group_*` tables
  - `contents` and `content_for`, replaced by `upload_contents` and `share_*`
  - `staff_payroll`
  - `fee_receipt_no`

## 3. Common columns

| Column | Found in | Notes |
|---|---|---|
| `id` | 190 tables | `int NOT NULL AUTO_INCREMENT` PK |
| `created_at` | 181 tables | 177 are `timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP`. A few are `date` or `datetime` (`email_template.created_at` is a `date`). |
| `updated_at` | ~179 tables | 167 are `timestamp ... ON UPDATE CURRENT_TIMESTAMP`. Seed rows often carry `'0000-00-00'`. Code rarely writes this column. |
| `is_active` | 86 tables | **Type differs by table:** `varchar` `'yes'`/`'no'` (a few `'enabled'/'disabled'`) in 56 tables (`students`, `classes`, `sections`, `sessions`, `subjects`, `staff_designation`, `transport_route`...), `int` 0/1 in 27 (`staff`, `exam_groups`, `onlineexam`...), and `varchar(1)` in 3. `offline_fees_payments.is_active` holds status 0=pending, 1=approved, 2=rejected. Always check the table before filtering, e.g. `students.is_active = 'yes'` versus `staff.is_active = 1`. |
| `is_deleted` | `income`, `income_head`, `expenses`, `expense_head`, `languages` | soft-delete flag stored as `varchar` `'yes'`/`'no'` |
| `is_system` | `fee_groups`, `feetype`, `student_fees_master`, `roles`, `permission_group.system`, `permission_student.system` | marks rows that the application creates or owns (for example the carry-forward "Balance Master" fee group) |
| `session_id` | 25 tables (see section 4) | FK to `sessions.id`. The legacy column is spelled `sesion_id` in `exams`. |
| `student_session_id` | 15 tables | FK to `student_session.id`. This is how per-year student data is keyed. |
| `created_by`, `generated_by`, `approved_by`, `evaluated_by`, `received_by` | many | all point to `staff.id` |
| Money | `float(10,2)` almost everywhere. Only `fee_groups_feetype.amount` is `decimal(10,2)`. | Rounding errors with floats are possible, so compare with tolerance. |
| Files | `varchar` file names such as `image`, `document`, `docs`, `attachment` | These hold file names only. The files are in `uploads/...`, with paths built in PHP (for example `uploads/student_documents/<student_id>/`). |

## 4. Academic sessions: most data is session-scoped

`sessions` holds the academic years. The installer seeds 14 of them, from `2016-17` to `2029-30`, all with `is_active='no'`.

**`sessions.is_active` does not select the current session.** The current session is `sch_settings.session_id`, which is 20 (`2024-25`) in the seed. `Setting_model::getCurrentSession()` returns it (`application/models/Setting_model.php` line ~172). `Setting_model::getSetting()` joins `sessions` on it. A logged-in user can switch to another session for their own login. The switch is stored in the CI session under `session_array` and overrides the value (`Setting_model.php` lines 41-52). Most models copy the result into `$this->current_session` in their constructor and add `WHERE ... session_id = $this->current_session` to their queries.

**Tables with a direct `session_id`:** `student_session`, `class_teacher`, `subject_groups`, `subject_group_subjects`, `subject_group_class_sections`, `subject_timetable`, `lesson`, `topic`, `subject_syllabus`, `homework`, `fee_session_groups`, `fee_groups_feetype`, `fees_discounts`, `transport_feemaster`, `route_pickup_point`, `exam_group_class_batch_exams`, `onlineexam`, `onlineexam_questions`, `alumni_events`, `annual_calendar`, `sch_settings`, and the legacy tables `exams`, `exam_schedules`, `feemasters` and `feetype.session_id` (unused).

**Tables scoped through `student_session_id`:** `student_fees_master`, `student_transport_fees`, `student_fees_discounts`, `offline_fees_payments`, `student_attendences`, `student_subject_attendances`, `student_applyleave`, `homework_evaluation`, `daily_assignment`, `exam_group_students`, `exam_group_class_batch_exam_students`, `onlineexam_students`, `visitors_book`, and the legacy `student_fees`.

### `student_session`: one row per student per session

```
students (id)  1 ──< student_session (student_id, session_id, class_id, section_id,
                                      route_pickup_point_id, vehroute_id, hostel_room_id,
                                      fees_discount, is_leave, is_alumni, default_login, is_active)
```

- `students` holds data that stays the same from year to year: name, admission number, parents and address.
- `student_session` holds the **enrolment** for a year: class, section, transport pickup point, hostel room, and the flags `is_leave`/`is_alumni`.
- Promotion adds a new `student_session` row for the next session. The history remains (see [12](12-database-data-flows.md#6-promotion-to-the-next-session)).
- **Multi-class:** with the "Multi Class" module, a student can have several `student_session` rows in the same session, one per class and section. `Studentsession_model::add()` keeps that set in sync. `default_login` marks the row the student panel uses.
- `Student_model::add_student_session()` upserts on `(session_id, student_id)`. The schema has **no unique key** on this pair.

## 5. Settings: `sch_settings`

`sch_settings` is a **single-row** table (id 1) with about 190 columns. `Setting_model::getSetting()` (`application/models/Setting_model.php` ~line 94) reads it on almost every request and joins `sessions`, `languages` and `currencies`. Column groups:

| Group | Columns | Meaning |
|---|---|---|
| Identity | `name`, `email`, `phone`, `address`, `dise_code`, `image`, `admin_logo`, `admin_small_logo`, `app_logo`, `admin_login_page_background`, `user_login_page_background`, `theme` | school profile and branding (seed values are placeholders) |
| Install and URL | `base_url`, `folder_path`, `saas_key` | set during install/SaaS. `saas_key` is a licence-type secret and must not be exposed. |
| Localisation | `lang_id` (FK to `languages`, default 4 = English), `languages` (JSON array of enabled language ids, e.g. `["4"]`), `is_rtl`, `timezone`, `date_format`, `time_format`, `start_week`, `currency` (FK to `currencies.id`, default 150 = USD), `currency_symbol`, `currency_place`, `currency_format` | |
| Academic year | `session_id` (current session), `start_month` (fees/attendance month order, default 4 = April) | |
| Attendance | `attendence_type` (0 = day-wise into `student_attendences`, 1 = period-wise into `student_subject_attendances`), `low_attendance_limit`, `biometric`, `biometric_device`, `scan_code_type` (`qrcode`/`barcode`) | radio buttons in `views/setting/attendancetype.php` |
| Fees | `fee_due_days`, `is_duplicate_fees_invoice`, `collect_back_date_fees`, `single_page_print`, `is_offline_fee_payment`, `offline_bank_payment_instruction`, `fees_discount`, `lock_grace_period`, `is_student_feature_lock` (student-panel feature lock for fee defaulters, with `lock_grace_period`) | |
| Auto numbering | `adm_auto_insert`, `adm_prefix`, `adm_start_from`, `adm_no_digit`, `adm_update_status` and the matching `staffid_*` columns | Admission and employee number generation. `adm_update_status` flips to 1 after the first auto number is used (`Student_model::add`, `Onlinestudent_model::update`). |
| Online admission | `online_admission`, `online_admission_payment`, `online_admission_amount`, `online_admission_instruction`, `online_admission_conditions`, `online_admission_application_form` | |
| Student form field toggles | about 45 `int` flags: `is_blood_group`, `is_student_house`, `roll_no`, `category`, `religion`, `cast`, `mobile_no`, `student_email`, `admission_date`, `lastname`, `middlename`, `student_photo`, `student_height/weight`, `measurement_date`, `father_*`, `mother_*`, `guardian_*`, `current_address`, `permanent_address`, `route_list`, `hostel_id`, `bank_*`, `ifsc_code`, `national_identification_no`, `local_identification_no`, `rte`, `previous_school_details`, `student_note`, `upload_documents`, `student_barcode` | show or hide fields on the admission and profile forms |
| Staff form field toggles | about 28 `staff_*` flags (`staff_designation`, `staff_department`, `staff_epf_no`, `staff_basic_salary`, ... `staff_barcode`) | |
| Portal and login | `student_panel_login`, `parent_panel_login`, `student_login`, `parent_login` (JSON of allowed login fields), `student_profile_edit`, `student_timeline`, `my_question`, `superadmin_restriction`, `maintenance_mode`, `exam_result`, `download_admit_card`, `student_resume_download` | |
| Reminders and notifications | `calendar_event_reminder`, `event_reminder`, `staff_notification_email`, `cron_secret_key` (a secret for `controllers/Cron.php`; never publish it) | |
| Mobile apps | `mobile_api_url`, `app_primary_color_code`, `app_secondary_color_code`, `admin_mobile_api_url`, `admin_app_*` | |
| WhatsApp widgets | `front_side_whatsapp*`, `admin_panel_whatsapp*`, `student_panel_whatsapp*` (enable, mobile, from, to) | |
| Misc | `class_teacher` (restrict teachers to their classes), `is_active` | |

Other configuration tables: `email_config`, `sms_config` and `payment_settings` (these hold SMTP, SMS and gateway **secrets in plain text**), `front_cms_settings`, `notification_setting`, `print_headerfooter`, `filetypes`, `captcha`, `student_edit_fields`, `online_admission_fields`, `student_dashboard_settings`, `resume_*_settings`, `custom_fields`, `permission_group` (module on/off) and `permission_student` (student/parent panel modules).

Some settings live in PHP config files, not in the database. Examples: exam grading types (`config/app-config.php`: `basic_system`, `school_grade_system`, `coll_grade_system`, `gpa`, `average_passing`), payroll statuses (`config/payroll.php`: `generated`, `paid`, `unpaid`, `not_generate`), attendance type ids (`config/mailsms.php` `$config['attendence']`: present=1, late_with_excuse=2, late=3, absent=4, holiday=5, half_day=6, half_day_second_shift=**8**, although `attendence_type` has no id 8 in the seed), and the balance-forward group and type names (`config/ci-blog.php`: `ci_balance_group = 'Balance Master'`, `ci_balance_type = 'Previous Session Balance'`).

## 6. Users, roles and permissions

- **Staff** log in with `staff.email` and `staff.password`. The password is a PHP `password_hash` value, verified with `Enc_lib::passHashDyc` in `Staff_model` ~line 754. Roles are assigned in `staff_roles` (staff_id to role_id).
- **Students and parents** log in with `users` rows (`role` = `student` or `parent`):
  - A student's `users.user_id` is `students.id`. The username is a prefix plus the student id.
  - A parent's `users.user_id` is 0, and `users.childs` is a comma-separated list of `students.id`.
  - `students.parent_id` points to the parent's `users.id`. Siblings share it.
  - **Passwords in `users` are stored and compared in plain text.** `User_model` ~line 92 does `$result[0]->password == $data['password']`, and the column is `varchar(50)`.
- **RBAC:** `permission_group` is a module, `permission_category` is a feature with `short_code`, and `roles_permissions` holds the `can_view/add/edit/delete` flags per role. `libraries/Rbac.php::hasPrivilege($short_code, 'can_view')` looks these up. The role **named** "Super Admin" always passes. `sidebar_menus` and `sidebar_sub_menus` store the same checks as text expressions in `access_permissions`, e.g. `('student', 'can_view') || ('import_student','can_view')`.
- `users_authentication` (API tokens) exists in the schema, but no web model references it. It is probably used by the separate mobile API.
- Auditing: `logs` records who changed which record, written by each model's `$this->log()`. `userlog` records every login.

## 7. Seed data in the install SQL

34 tables are seeded. No students, staff, classes or fees are seeded. The Super Admin staff row is added by the installer, not by the SQL.

| Table | Rows | What is seeded |
|---|---|---|
| `roles` | 6 | Admin (1), Teacher (2), Accountant (3), Librarian (4), Receptionist (6), Super Admin (7, `is_superadmin=1`) |
| `permission_group` | 30 | Modules, e.g. Student Information, Fees Collection, Income, Expense, Student Attendance, Examination, Academics, Download Center, Library, Inventory, Transport, Hostel, Communicate, Reports, System Settings, Front CMS, Front Office, Human Resource, Homework, Certificate, Calendar To Do List, Dashboard and Widgets, Online Examination, Chat, Multi Class, Online Admission, Alumni, Lesson Plan, Annual Calendar, Student CV |
| `permission_category` | 234 | Features per module with `short_code` and which CRUD actions apply (`enable_view/add/edit/delete`) |
| `roles_permissions` | 425 | Default grants for the non-super-admin roles |
| `permission_student` | 20 | Student/parent panel modules (fees, class_timetable, homework, download_center, attendance, examinations, notice_board, library, transport_routes, hostel_rooms, calendar, online_examination, teachers_rating, chat, multi_class, lesson_plan, syllabus_status, apply_leave, visitor_book, student_timeline) |
| `sidebar_menus` / `sidebar_sub_menus` | 25 / 162 | Admin sidebar tree with icons, language keys, URLs, the active controller and methods, and permission expressions |
| `sessions` | 14 | `2016-17` to `2029-30` |
| `sch_settings` | 1 | Placeholder school ("Your School Name"), English, USD, session 20, `start_month=4`, default field toggles |
| `languages` | 77 | Language list; English is id 4 |
| `currencies` | 179 | ISO currency codes; USD (id 150) active |
| `attendence_type` | 6 | 1 Present, 2 Late With Excuse, 3 Late, 4 Absent, 5 Holiday, 6 Half Day |
| `staff_attendance_type` | 6 | Present, Late, Absent, Half Day, Holiday, Half Day Second Shift |
| `holiday_type` | 3 | Holiday, Vacation, Activity |
| `notification_setting` | 21 | Email/SMS templates for events: student_admission, exam_result, fee_submission, student_absent_attendence, homework, fees_reminder, forgot_password, online exam publish/result, online admission, login credentials, fee_processing, student_apply_leave, email_pdf_exam_marksheet, homework_evaluation, present/absent attendance for students and staff |
| `fees_reminder` | 4 | 2 and 5 days before and after the due date (all disabled) |
| `online_admission_fields` | 41 | Field on/off list for the public admission form |
| `resume_settings_fields` / `resume_additional_fields_settings` | 35 / 5 | Student CV field toggles |
| `student_dashboard_settings` | 8 | Student/parent dashboard widgets |
| `captcha` | 5 | Forms: userlogin, login, admission, complain, contact_us (all off) |
| `email_config` | 1 | `sendmail` engine, no credentials |
| `filetypes` | 1 | Allowed upload extensions, MIME types and sizes |
| `print_headerfooter` | 5 | staff_payslip, student_receipt, online_admission_receipt, online_exam, general_purpose |
| `front_cms_settings`, `front_cms_menus` (2), `front_cms_menu_items` (4), `front_cms_pages` (4) | | Default public site: Home, Complain, 404 and Contact us pages, plus main and bottom menus |
| `certificates` (1), `id_card` (2), `staff_id_card` (2), `template_admitcards` (1), `template_marksheets` (1) | | Sample templates |
| `addons` | 10 | QDOCS add-on catalogue (CBSE Exam, 2FA, Multi Branch, Behaviour Records, Online Course, Zoom, Gmeet, QR Attendance, Quick Fees, Thermal Print) |

## 8. Core entity-relationship diagram

The diagram shows only the central entities. Solid relations are enforced foreign keys. Relations labelled "(implied)" exist only in code.

```mermaid
erDiagram
    sessions ||--o{ student_session : "session_id"
    students ||--o{ student_session : "student_id"
    classes  ||--o{ student_session : "class_id"
    sections ||--o{ student_session : "section_id"
    users    ||--o{ students : "parent_id (implied)"
    classes  ||--o{ class_sections : "class_id"
    sections ||--o{ class_sections : "section_id"
    sessions ||--o{ class_teacher : ""
    staff    ||--o{ class_teacher : "staff_id"

    sessions ||--o{ subject_groups : ""
    subject_groups ||--o{ subject_group_subjects : ""
    subjects ||--o{ subject_group_subjects : ""
    subject_groups ||--o{ subject_group_class_sections : ""
    class_sections ||--o{ subject_group_class_sections : ""
    subject_group_subjects ||--o{ subject_timetable : ""
    staff ||--o{ subject_timetable : "staff_id"

    staff ||--o{ staff_roles : ""
    roles ||--o{ staff_roles : ""
    department ||--o{ staff : "department"
    staff_designation ||--o{ staff : "designation"

    fee_groups ||--o{ fee_session_groups : ""
    sessions ||--o{ fee_session_groups : ""
    fee_session_groups ||--o{ fee_groups_feetype : ""
    feetype ||--o{ fee_groups_feetype : ""
    student_session ||--o{ student_fees_master : ""
    fee_session_groups ||--o{ student_fees_master : ""
    student_fees_master ||--o{ student_fees_deposite : ""
    fee_groups_feetype ||--o{ student_fees_deposite : ""
    student_session ||--o{ student_transport_fees : ""
    student_transport_fees ||--o{ student_fees_deposite : ""
    fees_discounts ||--o{ student_fees_discounts : ""
    student_session ||--o{ student_fees_discounts : ""

    student_session ||--o{ student_attendences : ""
    attendence_type ||--o{ student_attendences : ""

    exam_groups ||--o{ exam_group_class_batch_exams : ""
    sessions ||--o{ exam_group_class_batch_exams : ""
    exam_group_class_batch_exams ||--o{ exam_group_class_batch_exam_subjects : ""
    subjects ||--o{ exam_group_class_batch_exam_subjects : ""
    exam_group_class_batch_exams ||--o{ exam_group_class_batch_exam_students : ""
    student_session ||--o{ exam_group_class_batch_exam_students : ""
    exam_group_class_batch_exam_students ||--o{ exam_group_exam_results : ""
    exam_group_class_batch_exam_subjects ||--o{ exam_group_exam_results : ""

    students {
        int id PK
        int parent_id
        varchar admission_no
        varchar firstname
        varchar is_active "yes/no"
    }
    student_session {
        int id PK
        int session_id FK
        int student_id FK
        int class_id FK
        int section_id FK
        int route_pickup_point_id FK
        int hostel_room_id FK
        int is_alumni
    }
    student_fees_master {
        int id PK
        int student_session_id FK
        int fee_session_group_id FK
        float amount "balance-forward only"
        int is_system
    }
    fee_groups_feetype {
        int id PK
        int fee_session_group_id FK
        int feetype_id FK
        decimal amount
        date due_date
        varchar fine_type
    }
    student_fees_deposite {
        int id PK
        int student_fees_master_id FK
        int fee_groups_feetype_id FK
        int student_transport_fee_id FK
        text amount_detail "JSON of payments"
    }
    exam_group_exam_results {
        int id PK
        int exam_group_class_batch_exam_student_id FK
        int exam_group_class_batch_exam_subject_id FK
        float get_marks
        varchar attendence
    }
```

## 9. Table count by module

The grouping follows [11-database-tables.md](11-database-tables.md).

| Module | Tables |
|---|---|
| Student information | 9 |
| Student CV / resume | 6 |
| Online admission | 4 |
| Academics (sessions, classes, subjects, timetable) | 11 |
| Attendance and leave (students) | 5 |
| Homework | 4 |
| Lesson plan | 4 |
| Fees (incl. 2 legacy) | 15 |
| Online payments | 4 |
| Finance (income and expense) | 4 |
| Examinations (incl. 2 legacy) | 13 |
| Online examination | 6 |
| Human resource and payroll | 15 |
| Library | 3 |
| Inventory | 6 |
| Transport | 7 |
| Hostel | 3 |
| Communication | 11 |
| Download center and content | 9 |
| Front office | 11 |
| Front CMS | 8 |
| Calendar and events | 3 |
| Certificates and ID cards | 3 |
| Alumni | 2 |
| Chat | 3 |
| Settings, security and system | 22 |
| **Total** | **191** |
