# 21 — Academics & Attendance

> Scope: academic structure (sessions, classes, sections, subjects, subject groups, class teachers, legacy batch/teacher-subject screens), class timetables and teacher timetables, and every student-attendance path: daily attendance, period (subject) attendance, attendance time schedules, biometric push API, the auto-absent cron, QR attendance (add-on), student leave requests and approval, and attendance reports.
> Promotion to the next session is in [20-module-students-admissions.md](20-module-students-admissions.md#7-promotion--session-transfer-adminstdtransferphp). Staff attendance is in [40-module-human-resource.md](40-module-human-resource.md).
>
> Paths are relative to `application/`. Line numbers refer to the shipped code. Behaviour inferred but not traced end-to-end is marked **(unverified)**.

---

## 1. Academic structure — data model

```
sessions (id, session "2025-26", is_active)
sch_settings.session_id  ── the single "current session" for the whole install

classes (id, class)                      sections (id, section)
   └── class_sections (id, class_id, section_id)        ← a class-section pair
          └── class_section_times (class_section_id, time)          ← cut-off for auto-absent cron
          └── student_attendence_schedules (class_section_id, attendence_type_id,
                                            entry_time_from, entry_time_to, total_institute_hour)

subjects (id, name, code, type theory|practical)
subject_groups (id, name, description, session_id)
   ├── subject_group_subjects (id, subject_group_id, subject_id, session_id)
   └── subject_group_class_sections (subject_group_id, class_section_id, session_id)

class_teacher (class_id, section_id, staff_id, session_id)
subject_timetable (id, session_id, class_id, section_id, subject_group_id,
                   subject_group_subject_id, staff_id, day, time_from, time_to,
                   start_time, end_time, room_no)
```

`classes`, `sections`, `subjects` are **not** session-scoped; subject groups, class teachers and timetables **are** (they use the current session at save time).

---

## 2. Menus, URLs and permissions (Academics)

| Menu | URL | Controller::method | Permission code |
|---|---|---|---|
| Class Timetable | `admin/timetable/classreport` (view), `admin/timetable/create` (edit) | `admin/Timetable.php` `classreport`, `create`, `getBydategroupclasssection`, `savegroup`, `printclasstimetable` | `class_timetable` |
| Teachers Timetable | `admin/timetable/mytimetable` | `Timetable::mytimetable`, `getteachertimetable`, `printteachertimetable` | `teachers_time_table` |
| Assign Class Teacher | `admin/teacher/assign_class_teacher` | `admin/Teacher.php::assign_class_teacher`, `update_class_teacher`, `classteacherdelete` | `assign_class_teacher` |
| Promote Students | `admin/stdtransfer` | `admin/Stdtransfer.php` | `promote_student` |
| Subject Group | `admin/subjectgroup` | `admin/Subjectgroup.php` | `subject_group` |
| Subjects | `admin/subject` | `admin/Subject.php` | `subject` |
| Class | `classes` | `controllers/Classes.php` | `class` |
| Sections | `sections` | `controllers/Sections.php` | `section` |
| System Settings → Session Setting | `sessions` | `controllers/Sessions.php` | `session_setting` |

Legacy / unreachable code (no menu entry; permission codes absent from `permission_category`, so only Super Admin passes the checks):

| Controller | Why it is legacy |
|---|---|
| `admin/Timetable::index` | checks `class_time_table` (`controllers/admin/Timetable.php:19`), a code that does not exist in the seed data. |
| `admin/Batchsubject.php` | checks `batch`; its model writes `class_batches` / `class_batch_subjects`, tables that are **not** in `controllers/install/database.sql`. (The same `Batchsubject_model` is still used by the exam module for `exam_group_class_batch_exam_subjects` look-ups.) |
| `admin/Teacher.php` `create/edit/delete/view/getSubjectTeachers` | checks `assign_subject` (not seeded); old teacher-subject assignment superseded by timetables. |

---

## 3. Sessions (`controllers/Sessions.php`)

* CRUD on `sessions` (`session` text required).
* The **current session** is `sch_settings.session_id` (`models/Setting_model.php:172-175`), changed in General Settings. Nearly every query filters on it (`$this->current_session`).
* `delete($id)` (`:43-51`) → `Session_model::remove` deletes the row; FKs on `student_session`, `exam_group_class_batch_exams`, `onlineexam`, etc. **cascade**, removing every enrolment, fee assignment and exam of that session. The list view only *visually* disables delete for the active session (`views/session/sessionList.php:92-96`); the URL still works.

---

## 4. Classes and sections

* `Classes::index` (`controllers/Classes.php:15-52`): class name unique (`Class_model::class_exists`, `models/Class_model.php:126-143`), at least one section required; `classsection_model->add` creates `classes` + `class_sections`.
* `Classes::delete` (`:54-73`): deletes the class and its `class_sections`, then **bulk-deletes every student left without any `student_session` row** (`Student_model::getUndefinedStudent` + `bulkdelete`). Treat as destructive.
* Sections (`controllers/Sections.php`) are a global list; `getByClass` / `getClassTeacherSection` (AJAX) feed every class→section dropdown. When the "class teacher restriction" setting (`sch_settings.class_teacher`) is on, teacher users see only their own class-sections.

## 5. Subjects and subject groups

* `admin/Subject.php`: name unique (`_check_name_exists`), code unique when entered (`_check_code_exists`), type from `Customlib::subjectType()` → `theory` / `practical` (`libraries/Customlib.php:125-131`).
* `admin/Subjectgroup.php::index` (`:15-72`): name, class, ≥1 subject, ≥1 section. **Rule:** a class-section can belong to only **one subject group per session** (`Subjectgroup_model::check_section_exists` / `check_section_data_exists`, `models/Subjectgroup_model.php:347-378`).
* Subject groups are the pivot for timetables, homework, lesson plans, syllabus and period attendance (`subject_group_subject_id`).

## 6. Class teachers (`Teacher::assign_class_teacher`, `controllers/admin/Teacher.php:338-416`)

Several teachers (staff with role id 2) can be assigned per class-section (`class_teacher`). Class-teacher status is used by:

* attendance restriction (`get_daywiseattendanceclass`),
* leave approval rights (`Apply_leave_model::canApproveLeave`, §12),
* exam marks entry rights (`Subjecttimetable_model::canAddExamMarks`, see [22](22-module-examinations.md)),
* recipients of the `student_apply_leave` notification.

## 7. Timetable (`admin/Timetable.php`)

* **Create/edit** (`create`, `:146-192`): pick class, section, subject group; per weekday a grid of rows (subject, teacher, time from/to, room). Saved by AJAX `savegroup` (`:297-406`) → `Subjecttimetable_model::add($delete, $insert, $update)` (`models/Subjecttimetable_model.php:16-50`).
* Validation: every row needs subject, staff, times and room. **No clash detection** — the same teacher or room can be double-booked, and `time_to > time_from` is not checked.
* Rows removed in the grid are **deleted**; because `student_subject_attendances.subject_timetable_id` has `ON DELETE CASCADE` (`controllers/install/database.sql:8520-8522`), deleting a period also deletes all period-attendance records taken for it.
* `classreport` shows the weekly grid; `mytimetable` / `getteachertimetable` show a teacher's week; `printclasstimetable` / `printteachertimetable` produce printable views.
* Timetables feed: period attendance (§9), teacher leave-approval and marks-entry checks, and the student/parent portal timetable (`controllers/user/Timetable.php`).

---

## 8. Daily student attendance (`admin/Stuattendence.php`)

Menus (Attendance): **Student Attendance** `admin/stuattendence` (perm `student_attendance`), **Attendance By Date** `admin/stuattendence/attendencereport` (perm `attendance_by_date`), **Approve Leave** `admin/approve_leave`. Which pair of menus is visible depends on System Settings → Attendance Type: `sch_settings.attendence_type` 0 = day-wise, 1 = period-wise; saving the setting toggles the four sub-menus (`controllers/Schsettings.php:796-810`).

### 8.1 Attendance types

Seed (`controllers/install/database.sql:158-164`) and config (`config/mailsms.php` → `$config['attendence']`):

| id | Type | Key in config | Active by default | Counted as "present" in reports |
|---|---|---|---|---|
| 1 | Present | `present` | yes | yes |
| 2 | Late With Excuse | `late_with_excuse` | **no** | yes |
| 3 | Late | `late` | yes | yes |
| 4 | Absent | `absent` | yes | no (absent) |
| 5 | Holiday | `holiday` | yes | excluded |
| 6 | Half Day | `half_day` | yes | yes (full day) |
| 8 | Half Day Second Shift | `half_day_second_shift` | — | not counted |

Id 8 is referenced in `config/mailsms.php` but has **no seed row** in the install SQL (may be added by an updater — **unverified**). Columns `for_qr_attendance` and `for_schedule` mark which types the QR add-on and time schedules may assign.

### 8.2 Taking attendance (`index`, `:21-133`)

1. Select class, section, date. The list comes from `Stuattendence_model::searchAttendenceClassSection`.
2. Per student: type, remark, in-time, out-time (in/out are nulled for Absent and Holiday).
3. `addorUpdate` (`models/Stuattendence_model.php:17-45`) upserts on `(student_session_id, date)` — enforced in PHP only; the table has no unique index (`controllers/install/database.sql:6447-6450`).
4. Notifications (`:114-120`):
   * `student_absent_attendence` for every student marked Absent — sent **on every save**, so correcting and re-saving a day re-sends absence SMS/emails.
   * `student_present_attendence` for Present/Late/Half-day only when the page was the first submission for that day (`is_first_time_attendance`).

"Attendance By Date" (`attendencereport`, `:135-208`) is a second editing screen restricted for class teachers to their classes (`teacher_model->get_daywiseattendanceclass`); it writes via `Stuattendence_model::add` without notifications.

### 8.3 Attendance time schedules (`savestudentsetting`, `saveclasstime`)

* `savestudentsetting` (`:286+`) stores per class-section and attendance type an entry window (`entry_time_from`–`entry_time_to`) and `total_institute_hour` in `student_attendence_schedules`. These drive biometric/QR auto-typing.
* `saveclasstime` (`:226-284`) stores a single cut-off `time` per class-section in `class_section_times` for the auto-absent cron (§10).

## 9. Period (subject-wise) attendance (`admin/Subjectattendence.php`)

Visible when attendance type = period. `index` (`:46-133`): class, section, date, and a `subject_timetable_id` (the period of that weekday). Records go to `student_subject_attendances` (`studentsubjectattendence_model->addorUpdate`). Absent/present notifications as in §8.2, with period time and subject name added to the template. `reportbydate` is the date-wise view.

Note: neither `index` nor `reportbydate` performs a server-side RBAC check (only the menu is gated).

---

## 10. Auto-absent cron (`Cron::student_attendance`, `controllers/Cron.php:50-74`)

Intended behaviour: after each class-section's cut-off time (`class_section_times.time`), insert `attendence_type_id = 4` (Absent) for every enrolled student with no attendance row for today.

Observed problems:

```php
// models/Class_section_time_model.php:48 (excerpt)
... JOIN class_sections ON class_sections.id = class_section_times.class_section_id
    and time >= TIME('11:00:00') ...
```

* The cut-off comparison is **hard-coded** to `time >= '11:00:00'`; the `$time` argument is ignored. Sections whose cut-off is before 11:00 are never auto-marked; sections with a cut-off at/after 11:00 are marked whenever the cron runs, even before their cut-off.
* No holiday / weekend check, no `students.is_active` filter, and no notification is sent.
* Key check is `if ($key != "" && $this->cron_key != $key)` (`:52`), i.e. an **empty key passes**. Because `config/routes.php` maps `cron/(:any)` to `cron/index/$1`, the method is normally reached as `cron/student_attendance/<key>`; the empty-key bypass is masked by routing rather than by the code **(unverified on all web-server configs)**.

## 11. Biometric push API (`controllers/Biometric.php`)

* Endpoint `POST /biometric` with a JSON body `{serial_number, user_id, t}` (device push). Enabled when `sch_settings.biometric = 1`; accepted only if `serial_number` is in the comma-separated `sch_settings.biometric_device` list. No other authentication (extends `MY_Controller`, not `Admin_Controller`).
* `Student_model::biometric_attendance($user_id)` (`models/Student_model.php:2104-2112`) looks up staff by `employee_id` or students by `admission_no` (UNION query).
* Student branch → `Stuattendence_model::onlineattendence` (`models/Stuattendence_model.php:73-119`): first punch of the day inserts a row whose type comes from the matching `student_attendence_schedules` window (server time, not the device time `t`) and sends `student_present_attendence`; a second punch sets `out_time` and may re-classify the type by `student_schedule_hours`; later punches return "already submitted".

**Bug (observed):** the UNION query returns only `id, employee_id, name, surname, contact_no, email, table_type` (column names from the staff half). The controller then passes `$record_data->class_section_id` (student) and `$record_data->staff_role` (staff), neither of which is selected (`controllers/Biometric.php:51,62`). For students the schedule lookup therefore receives `NULL` and the API answers "Attendance setting not configured" instead of saving. Raw device payloads are kept in `biometric_device_data`; the log is viewable at `attendencereports/biometric_attlog` (perm `biometric_attendance_log`).

## 12. QR code attendance

QR attendance is a separately licensed **add-on** (`addons` seed row "Smart School QR Code Attendance", short code `ssqra`, `controllers/install/database.sql:55`); its controllers are not in this source tree. The core prepares for it: every admission/edit generates `uploads/student_id_card/qrcode/<student_id>.png` encoding the **admission number** (`libraries/Customlib.php:2061-2084`), and `attendence_type.for_qr_attendance` marks eligible types. Behaviour of the add-on itself is **not documented here (source absent)**.

## 13. Student leave (`admin/Approve_leave.php`, `controllers/user/Apply_leave.php`)

| Actor | Action | Code | Table |
|---|---|---|---|
| Student / parent | Apply for leave with dates, reason, optional document | `user/Apply_leave` → `Apply_leave_model::add` | `student_applyleave` (`status` 0 pending) |
| Staff | Add leave on behalf of a student, list/filter, view details | `Approve_leave::index`, `add` (`:89-163`), `get_details` | same |
| Staff | Approve / disapprove / reset | `Approve_leave::status` (`:175-203`) | `status`, `approve_by` |
| Staff | Delete | `remove_leave` | |

Rules:

* A teacher (role id 2) with the class-teacher restriction on may approve only if they are class teacher **or** teach any period in that class-section (`models/Apply_leave_model.php:169-182`). Other roles are not restricted; `status()` itself has no RBAC check.
* Approval does **not** write attendance — the leave is informational; attendance must still be marked (e.g. as Absent or with a remark).
* Notification `student_apply_leave` goes to the **class teachers'** email/phone when the event's staff recipient flag is on (`libraries/Mailsmsconf.php:278-305`), with the uploaded document attached.

---

## 14. Attendance reports

Reports → Attendance (`attendencereports/attendance`, `controllers/Attendencereports.php`):

| Report | Method | Notes |
|---|---|---|
| Attendance Report (class, month) | `classattendencereport` (`:116-228`) | month grid per student, counts per type |
| Student Attendance Type Report | `attendancereport` (`:247-352`) | filter by type and date range; uses holiday check `checkholidatbydate` |
| Daily Attendance Report | `daily_attendance_report` (`:354-415`) | per class-section: present = types 1+2+3+6, absent = 4, % = present / (present+absent); male/female split (`models/Stuattendence_model.php:268-285`) |
| Day-wise / Staff day-wise | `daywiseattendancereport`, `staffdaywiseattendancereport` | |
| Monthly (period) | `reportbymonthstudent`, `reportbymonth` | period attendance summaries |
| Biometric Attendance Log | `biometric_attlog` | raw device data |

`sch_settings.low_attendance_limit` highlights students below the threshold on dashboards/reports **(unverified where exactly)**. Student profile and portal attendance percentages are computed in `Student::countAttendance` / `user/User::countAttendance`.

---

## 15. Notifications summary

| Event | Trigger | Channels / recipients |
|---|---|---|
| `student_absent_attendence` | daily save, period save | mail/SMS/push to student and/or guardian (`libraries/Mailsmsconf.php:626-690`) |
| `student_present_attendence` | first daily save, first period save, biometric first punch | same, includes in-time |
| `student_apply_leave` | student applies leave | class teachers (staff recipient) |

## 16. Quirks and risks (summary)

| # | Observation | Where |
|---|---|---|
| 1 | Auto-absent cron ignores the configured cut-off (hard-coded 11:00), ignores holidays, and its key check lets an empty key through. | `models/Class_section_time_model.php:48`, `controllers/Cron.php:52` |
| 2 | Biometric API never saves student attendance (missing `class_section_id` in the lookup). | `controllers/Biometric.php:62`, `models/Student_model.php:2106` |
| 3 | Absent notifications repeat on every re-save of the same day. | `controllers/admin/Stuattendence.php:114-116` |
| 4 | Removing a timetable period deletes its period attendance history (FK cascade). | `models/Subjecttimetable_model.php:20-23` |
| 5 | No timetable clash checks (teacher/room/time). | `controllers/admin/Timetable.php:297-406` |
| 6 | Deleting a session or class cascades enrolments (and class delete removes orphan students). | §3, §4 |
| 7 | Leave approval does not affect attendance; `status()` lacks RBAC. | `controllers/admin/Approve_leave.php:175` |
| 8 | Uniqueness of attendance per student/day is only enforced in PHP (no DB unique key). | `controllers/install/database.sql:6447-6450` |
| 9 | Half Day counts as a full present day in the daily report; type 8 is ignored. | `models/Stuattendence_model.php:270` |
