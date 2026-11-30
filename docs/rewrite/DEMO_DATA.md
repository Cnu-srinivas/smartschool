# Demo data

`uv run python -m app.seeds.demo` (in `apps/backend`) fills the **dev** database with a realistic, deterministic demo school: *Green Valley Public School*. It refuses to run with `APP_ENV=production` and when demo data already exists; `--reset --yes` wipes the whole database (drop schema + `alembic upgrade head`), re-runs the base seeds and seeds again. `--today YYYY-MM-DD` moves every date (attendance window, due dates, payroll months) relative to that day; `--core-only` skips the extended seeders.

Email and SMS are never delivered: the runner forces the console senders and the inline job queue, and ignores admin-saved providers. Messages appear in Communicate > Email/SMS Log only.

Every demo login uses the password **`Demo@12345`** (dev only). The superadmin from `.env` (`FIRST_SUPERADMIN_*`) also exists.

## Logins

| Username | Role | Name | What it demonstrates |
|---|---|---|---|
| `demo.admin` | Admin | Vikram Malhotra | School administrator: every admin screen except roles/backups |
| `demo.principal` | Admin | Sunita Rao | Principal (Admin role): dashboards, approvals, reports |
| `demo.teacher` | Teacher | Priya Sharma | Class teacher of Class 5-A; teaches English, Social Studies and Art; marks attendance and exam marks, applied for leave (self-service) |
| `demo.teacher2` | Teacher | Arjun Mehta | Subject teacher only (Mathematics, Classes 5-8); class teacher of Class 6-A |
| `demo.accountant` | Accountant | Neha Joshi | Fees collection, offline payment approval, income/expense, payroll |
| `demo.librarian` | Librarian | Rohan Das | Library module (books, issue/return) |
| `demo.receptionist` | Receptionist | Kavita Nair | Front office and online admission review |
| `demo.limited` | Exam Coordinator | Sanjay Iyer | Custom role 'Exam Coordinator' with only examination permissions (RBAC: other menus hidden, other APIs 403) |
| `demo.newhire` | Teacher | Aisha Khan | New teacher who must change the password at first sign-in |
| `demo.disabled` | Teacher | Manoj Pillai | Disabled staff member: sign-in is refused (account_disabled) |
| `demo.nisha` | Teacher | Nisha Agarwal | Class teacher of Class 9-A (Mathematics 9-10) |
| `demo.student` | student | Aarav Gupta | Regular student in Class 5-A (timetable, attendance, results, fees) |
| `demo.student.fees` | student | Rohit Yadav | Has overdue and partially paid fees with a late fine |
| `demo.student.weak` | student | Tanvi Chauhan | Fails two subjects in Term 1 and has ~60% attendance |
| `demo.student.multiclass` | student | Ishaan Kaul | Class 9-B student who also attends Class 10-A (multi-class) |
| `demo.student.transport` | student | Meera Pillay | Uses school transport and hostel (extended seeders) |
| `demo.student.disabled` | student | Nikhil D'Silva | Disabled student (with a reason): sign-in is refused |
| `demo.parent` | parent | Rakesh Gupta | Parent of two children (Class 5-A and Class 9-A): child switcher |
| `demo.parent2` | parent | Alok Saxena | Parent of one child (Class 2-A) |

## What is seeded

| Seeder | Counts | Time |
|---|---|---|
| `seed_school` | academic_years: 2, modules_enabled: 30 | 0.1s |
| `seed_academics` | classes: 10, sections: 2, class_sections: 15, subjects: 11, subject_groups: 10 | 0.3s |
| `seed_staff` | departments: 6, designations: 11, custom_roles: 1, staff: 27, staff_logins: 11 | 0.9s |
| `seed_teaching` | class_teachers: 15, timetables: 6, periods: 208 | 0.2s |
| `seed_students` | students: 183, current_students: 166, families: 161, sibling_families: 18, alumni: 12, left: 4, repeaters: 2, portal_logins: 8, promotion_batches: 15 | 2.1s |
| `seed_admissions` | applications_submitted: 3, applications_approved: 2, applications_rejected: 2 | 0.2s |
| `seed_attendance` | holidays: 3, school_days: 30, sheets: 450, records: 4963, leave_pending: 3, leave_approved: 1, leave_rejected: 1 | 11.6s |
| `seed_exams` | grading_scales: 2, exam_groups: 2, exams: 3, papers: 71, marks: 534, published: 2, templates: 2 | 4.0s |
| `seed_fees` | fee_types: 6, fee_groups: 5, fee_structures: 35, discounts: 3, invoices: 580, carried_forward: 6, payments: 348, reversed: 1, offline_submissions: 3, income_expense_heads: 9, income_expense_entries: 21 | 8.8s |
| `seed_hr` | leave_types: 4, staff_leave_approved: 3, staff_leave_pending: 2, staff_leave_rejected: 1, staff_attendance_days: 30, staff_attendance_records: 754, salary_structures: 26, payslips_paid: 26, payslips_draft: 16 | 1.5s |
| `seed_communications` | notices: 7, direct_in_app: 4, messages_sent: 8, messages_scheduled: 1 | 0.5s |
| `seed_system_settings` | email_settings: 1, print_templates: 4, languages_enabled: 3, translation_overrides: 7, currencies_active: 3 | 0.7s |
| `seed_custom_fields` | custom_fields: 4, students_with_values: 14, staff_with_values: 6, system_field_toggles: 4, profile_requests_approved: 1, profile_requests_pending: 1 | 0.5s |
| `seed_multi_class` | extra_sections: 0, already_had: 1 | 0.0s |
| `seed_calendar` | holiday_types_added: 2, annual_entries: 12, annual_skipped_existing: 1, attendance_holidays_added: 16, events: 9, todos: 7 | 0.3s |
| `seed_transport` | vehicles: 4, routes: 3, pickup_points: 10, stops: 10, assignments: 25, vehicle_documents: 3, route_vehicles: 4, fee_months: 12, assignment_changes: 1, fee_lines: 275, generate_created: 0 | 1.7s |
| `seed_hostel` | hostels: 2, room_types: 3, rooms: 7, allocations: 15, vacated: 1, fee_periods: 3, fee_lines: 44, generate_created: 0 | 0.6s |
| `seed_library` | books: 80, copies: 180, student_members: 60, staff_members: 22, returned_on_time: 20, returned_late: 3, issued: 17, overdue: 5, lost: 1, fines_paid: 1, fines_waived: 1 | 9.2s |
| `seed_inventory` | categories: 5, stores: 3, suppliers: 4, items: 15, stock_entries: 37, low_stock_items: 4, issues: 12, partially_returned: 1, cancelled: 1, returned: 1 | 1.3s |
| `seed_homework` | homework: 32, submitted_on_time: 156, submitted_late: 36, missing: 32, graded: 80, pending_eval: 80, daily_assignments: 30, daily_with_remark: 20 | 3.0s |
| `seed_lesson_plan` | lessons: 30, topics: 90, entries: 93, completed_topics: 20, comments: 7 | 1.9s |
| `seed_downloads` | content_types: 5, contents: 9, shares: 7, expired_shares: 1, public_links: 1, videos: 5 | 0.3s |
| `seed_online_exams` | questions: 40, completed_exam_attempts: 9, open_exam_pending_evaluation: 2, exams: 3 | 2.1s |
| `seed_teacher_ratings` | ratings: 18, approved: 15, hidden: 1, pending: 2 | 0.5s |
| `seed_chat` | conversations: 5, messages: 16, unread_for_recipients: 4 | 0.4s |
| `seed_front_office` | lookups: 18, enquiries: 10, follow_ups: 11, converted: 2, visitors: 6, calls: 5, postal: 4, complaints: 5 | 1.7s |
| `seed_certificates` | certificate_templates: 3, certificates_issued: 6, id_card_templates: 2 | 0.9s |
| `seed_alumni` | alumni_profiles: 9, alumni_events: 2, event_photos: 1 | 0.4s |
| `seed_student_cv` | cv_settings: 1, cvs: 3 | 0.1s |
| `seed_cms` | media: 12, pages: 6, news: 6, events: 4, albums: 3, banners: 4, menu_items: 12, contact_messages: 3 | 1.5s |

Last run: today = 2026-10-21, total 60s.

## Edge cases and where to see them

| Case | Where | Login |
|---|---|---|
| Forced password change at first sign-in | Sign in | `demo.newhire` |
| Disabled staff account: sign-in refused (account_disabled) | Sign in | `demo.disabled` |
| Disabled student with a reason: sign-in refused | Sign in; Students > Disabled students | `demo.student.disabled / demo.admin` |
| Custom role with only examination permissions (other menus hidden, APIs 403) | Sidebar, Examinations | `demo.limited` |
| Parent with two children in different classes (child switcher) | Portal header child switcher | `demo.parent` |
| Sibling families (2-3 children share one family record) | Students > student profile > Siblings | `demo.admin` |
| Promotion history: two enrollments per promoted student | Students > profile > Enrollment history | `demo.admin` |
| Repeaters (same class two years running) | Students > profile; Promote Students | `demo.admin` |
| Students who left last year and last year's Class 10 alumni | Alumni; Students search | `demo.admin` |
| Late joiner (enrolled 10 days ago: not on earlier attendance sheets) | Attendance > Class 2-B | `demo.admin` |
| Multi-class student (Class 9-B, also attends Class 10-A) | Multi Class; Attendance > Class 10-A | `demo.admin / demo.student.multiclass` |
| Clash-free timetables (the service rejects teacher/room double booking) | Academics > Class Timetable / Teacher Timetable | `demo.teacher` |
| Online admissions in every state (submitted, approved -> student, rejected with reason) | Front Office > Online Admission | `demo.receptionist` |
| Attendance window: school holidays block the sheet; weekends are weekly off; dates older than 7 days are locked for teachers | Attendance > Student Attendance | `demo.teacher` |
| Student with ~60% attendance and two failed subjects | Attendance report; Exam result | `demo.student.weak / demo.teacher` |
| Student leave: pending, approved (shows as Leave on the sheet), rejected; applied from the portal | Attendance > Approve Leave; Portal > Apply Leave | `demo.teacher / demo.parent` |
| Term 1 published with absent/exempt marks and a rank tie; Term 2 unpublished with partial marks; weighted consolidated result | Examinations > Exam Result / Marksheet | `demo.teacher / demo.limited` |
| Overdue fees with a late fine, partial payments, several payment methods | Fees > Collect Fees | `demo.accountant / demo.student.fees` |
| Reversed payment (with reason) excluded from totals | Fees > Search Payments | `demo.accountant` |
| Offline bank-slip payments: pending, approved, rejected | Payments > Offline | `demo.accountant` |
| Opening balance carried forward from last year | Fees > Collect Fees (opening balance) | `demo.accountant` |
| Discounts: sibling 10%, staff ward fixed, merit | Fees > Discounts; Collect Fees | `demo.accountant` |
| Staff leave: pending, approved, rejected; one applied by the teacher (self-service) | HR > Approve Leave; My Leaves | `demo.principal / demo.teacher` |
| Payroll: last month paid (posted as expense), this month draft | HR > Payroll; Expenses | `demo.accountant` |
| GPA class test (10-point scale, dense ranks) published for Class 9-A | Examinations > Exam Result | `demo.nisha` |
| Admission numbers: explicit for seeded students, automatic for new admissions | Students > Student Admission; Settings | `demo.admin` |
| Notices: staff-only, students and parents, expired, scheduled for the future | Communicate > Notice Board; Portal notices | `demo.admin / demo.parent` |

## Extended modules

Library, transport, hostel, front office, homework and the other later-phase modules are seeded by `app/seeds/demo/extended/`; see [demo/extended.md](demo/extended.md).

## Notes

- The data is generated from `random.Random(20261020)`; two runs on an empty database with the same `--today` produce the same rows.
- Names, addresses, phone numbers and emails are invented (emails use the reserved `.example` domain).
- Tests: `TEST_DATABASE_URL=.../test_demo_core uv run pytest tests/seeds/test_demo_core.py` (about 30 s).
- `--today` must not be in the future: attendance, payments and payroll services use the wall clock and refuse future dates.
- `uv run` waits for uv's project lock while another `uv run` (a long pytest, `uvicorn --reload`) holds it; if the command seems to hang before printing anything, run `.venv/bin/python -m app.seeds.demo ...` instead.
- Not seeded: online payment intents (an intent needs an enabled gateway, which needs real provider credentials) and draft online admissions (the module has no draft state).
- Bulk counter payments use `fees.collection.record_payment` (what `collect` wraps), so only the five most recent payments send a 'payment received' message.
- Promotion stamps `enrolled_on` with the wall-clock date; the seeder aligns `enrolled_on`/`left_on` with the academic-year boundaries afterwards (direct column update, no business rule involved).
