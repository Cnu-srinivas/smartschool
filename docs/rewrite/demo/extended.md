# Demo data: extended seeders

The extended seeders run after the core ones in `uv run python -m app.seeds.demo --reset --yes`. Code: `apps/backend/app/seeds/demo/extended/` (one file per area, `SEEDERS` in `__init__.py`). Test: `apps/backend/tests/seeds/test_demo_extended.py`.

They only read the `DemoContext` that core fills. They go through each module's public service functions, so business rules, audit rows and invariants hold. All data is deterministic (`ctx.rng`, dates relative to `ctx.today`). Nothing is emailed or texted: the runner forces console email/SMS and the inline queue.

Every demo login uses the password printed by the runner (see `docs/rewrite/DEMO_DATA.md`). In core's data, `demo.student` is in **Class 5-A**, and `demo.parent` has two children (Class 5-A and Class 9-A).

Run order: system settings, custom fields, multi-class, calendar, transport, hostel, library, inventory, homework, lesson plan, downloads, online exams, teacher ratings, chat, front office, certificates, alumni, student CV, CMS.

The full demo (core + extended) took **52 s** on a scratch database. The extended part takes about 15 s.

## Per area

### Transport (`transport.py`)
**Seeded**
- 4 vehicles with driver details:
  - two buses carry PDF documents;
  - the bus on Route 2 has an **expired insurance document** (title "Insurance policy - EXPIRED …", plus a note on the vehicle).
- 3 routes with 10 pickup points (GPS coordinates), ordered stops with pickup/drop times and distances, and 4 route–vehicle links.
- Fee master for every month of the year, due on the 10th; every third month has a ₹10/day fine capped at ₹200. Each pickup point has its own monthly fee.
- 25 assignments, including `demo.student.transport` (`ctx.refs["student.transport"]`). They are billed straight away, so 275 transport lines appear on fees invoices ("Transport fees").

**Edge cases**
- One student's pickup point was **changed mid-year**, giving history: a closed `changed` row and a new open one.
- The 5-seat van on Route 3 is **at full capacity**.

**Where to see it**
- Admin: `/admin/transport/vehicles`, `/admin/transport/routes`, `/admin/transport/route-pickup-points`, `/admin/transport/route-vehicles`, `/admin/transport/fees`, `/admin/transport/student-fees`, `/admin/reports/transport`.
- Fees: the student's fees page.
- Portal: `/portal/transport` as `demo.student.transport`.

### Hostel (`hostel.py`)
**Seeded**
- A boys' and a girls' hostel, each with a warden.
- 3 room types and 7 rooms with beds and a cost per bed.
- 3 fee terms (term 2 and 3 have a ₹500 late fine).
- About 15 allocations by gender, including the transport student. Fee lines are generated through fees.

**Edge cases**
- Room **B-101 is full**.
- One allocation was **vacated** three weeks ago (history).

**Where to see it**
- Admin: `/admin/hostel`, `/admin/hostel/room-types`, `/admin/hostel/rooms`, `/admin/reports/hostel`.
- Portal: `/portal/hostel` as `demo.student.transport`.

### Library (`library.py`)
**Seeded**
- 80 titles (40 classics and 40 NCERT textbooks), 180 copies. Three titles' copies have **no barcode**.
- Policies: students 3 books / 14 days / ₹2 per day (cap ₹100); staff 6 books / 30 days.
- 60 student members (including `demo.student`) and every staff member as a member (including `demo.teacher`).

**Edge cases (loans)**
- 20 returned on time.
- 3 returned late with a fine: one **paid**, one **waived**, one unpaid.
- 17 currently issued.
- 5 overdue; **`demo.student` has one overdue loan** (11 days late) and one current loan.
- 1 **lost** copy.
- One title has **all its copies issued**.

**Where to see it**
- Admin: `/admin/library/books`, `/admin/library/issue-return`, `/admin/library/members/students`, `/admin/library/members/staff`, `/admin/reports/library` (as `demo.librarian`).
- Portal: `/portal/library` as `demo.student`.

### Inventory (`inventory.py`)
**Seeded**
- 5 categories, 3 stores, 4 suppliers, 15 items.
- 37 stock-in entries over the last 3 months.
- 12 issues to staff, students and departments, including an overdue cricket bat.

**Edge cases**
- 4 items are **below their reorder level**: chalk, Bunsen burner, projector lamp and hand wash.
- One issue is **partly returned** (2 of 3 keyboards back).
- One issue is **cancelled**.

**Where to see it**
- Admin: `/admin/inventory/items`, `/admin/inventory/stock`, `/admin/inventory/issues`, `/admin/reports/inventory`.

### Homework (`homework.py`)
**Seeded**
- 32 homework items for Class 5-A and 9-A: 4 subjects × 4 slots each, with the teacher taken from the timetable.
  - Slot 1: past due and graded.
  - Slot 2: past due, evaluation pending; late submissions allowed.
  - Slot 3: due in 2 days.
  - Slot 4: due in 9 days.
- Submissions: about 156 on time, 36 late and 32 missing. 80 have been graded and 80 are awaiting evaluation.
- 30 daily assignments written by students through the portal; 20 of them have a teacher remark.

**`demo.student` has a mix**
- Graded on-time work.
- Late or missing work on the pending slot (alternating by subject).
- Open due-soon work.

**Note:** backdated submissions are written as `HomeworkSubmission` rows plus an audit entry, because the portal service always stamps `now()`. Submissions made "today" go through `portal_service.submit`.

**Where to see it**
- Admin: `/admin/homework`, `/admin/homework/daily-assignments`, `/admin/reports/homework`.
- Portal: `/portal/homework` as `demo.student` or `demo.parent`.

### Lesson plan (`lesson_plan.py`)
**Seeded**
- 30 lessons and 90 topics for 5 subjects of Class 5-A and 9-A.
- 93 plan entries on real timetable periods, covering the last two weeks and next week.
- 23 topics marked complete, so the syllabus shows partial percentages.
- 7 comments, from `demo.teacher`, `demo.student` and `demo.parent`.

**Where to see it**
- Admin: `/admin/lesson-plan`, `/admin/lesson-plan/syllabus-status`, `/admin/reports/lesson-plan`.
- Portal: `/portal/lesson-plan`.

### Download center (`downloads.py`)
**Seeded**
- 5 content types.
- 8 uploaded files, generated in memory: PDFs, TXT, CSV and a PNG.
- 1 external link (NCERT).
- 7 shares, covering every audience: all students + parents, all students, Class 9-A, Class 5-A, only `demo.student`, and the Teacher role.
- 5 video tutorials (YouTube/Vimeo) linked to class-sections.

**Edge cases**
- One share is **expired** (the mid-term timetable).
- One **public link** on the sports-day circular. Its token is random and shown only once, so it is not in these docs: it is in `ctx.refs["downloads.public_link_url"]` for that run. Create a new one from the share's menu.

**Where to see it**
- Admin: `/admin/downloads/content`, `/admin/downloads/shared`, `/admin/downloads/videos`.
- Portal: `/portal/downloads`.

### Online exams (`online_exams.py`)
**Seeded**
- A question bank of 40 questions (Mathematics, Science, English): single choice, multiple choice, true/false and descriptive.
- Three exams, all for `demo.student`'s class (5-A).

**The three exams**
1. **"Unit Test 1 - Mathematics (online)"**: completed, results published, held a week ago.
   - `demo.student` got everything right (pass); one classmate failed; two classmates **tie**.
   - Descriptive answers are marked.
   - The attempts were taken through the portal service "now" and then moved back a week, together with the exam window (a model write on the attempt timestamps).
2. **"Weekly Science quiz (open now)"**: open from yesterday for 3 more days, with negative marking.
   - **`demo.student` can take it now.**
   - Two classmates have submitted, and their descriptive answers are **awaiting evaluation**.
3. **"Half-yearly English (online)"**: opens in 10 days; 2 attempts allowed, shuffled.

**Where to see it**
- Admin: `/admin/online-exams`, `/admin/online-exams/questions`, `/admin/reports/online-exams`.
- Portal: `/portal/online-exams` as `demo.student`.

### Teacher ratings (`people_extras.py`)
**Seeded**
- 18 ratings from `demo.student`, `demo.parent` and four classmates.
- 15 approved, 1 **hidden** (the 2-star comment), 2 pending.

**Where to see it**
- Admin: `/admin/hr/teacher-ratings`.
- Portal: `/portal/teachers`.

### Multi-class (`people_extras.py`)
- Core already gives `demo.student.multiclass` Class 10-A, so nothing is added. The seeder checks first and adds a section only if none exists.
- Where to see it: `/admin/students/multi-class`.

### Chat (`chat.py`)
**Seeded**
- Chat is enabled for staff↔parent and staff↔student, and portal users can start conversations.
- Conversations:
  - `demo.teacher` ↔ `demo.parent`: 6 messages; **2 unread for the parent**;
  - `demo.admin` ↔ `demo.teacher`;
  - `demo.teacher` ↔ `demo.student`;
  - `demo.teacher2` ↔ `demo.teacher`;
  - a "Staff room" group.
- The history is spread over the last 3 days.

**Where to see it**
- Admin: `/admin/chat` as `demo.teacher` or `demo.admin`.
- Portal: `/portal/chat` as `demo.parent`.

### Front office (`front_office.py`)
**Seeded**
- Setup lookups: visitor purposes, complaint types, sources and references.
- 10 enquiries with 11 follow-ups.
- 6 visitors, 5 phone calls, 4 postal records (dispatch and receive), 5 complaints.

**Edge cases**
- Enquiries in every status:
  - active, with a follow-up **due today** or **overdue**;
  - passive;
  - **won**: 2 converted to online-admission applications;
  - lost;
  - dead.
- Visitors still checked in today, and others checked out.
- Complaints that are open, in progress, resolved and closed.

**Where to see it**
- Admin: `/admin/front-office/enquiries`, `/admin/front-office/visitors`, `/admin/front-office/phone-calls`, `/admin/front-office/postal-dispatch`, `/admin/front-office/postal-receive`, `/admin/front-office/complaints`, `/admin/front-office/setup` (as `demo.receptionist`).

### Calendar (`calendar.py`)
**Seeded**
- Holiday types: the defaults plus Examination and Staff only.
- 12 annual-calendar entries: festivals, Diwali/winter vacations, sports day and exam weeks.
  - Holiday and vacation entries create **attendance holidays through the module's own sync**.
  - Dates core had already marked as holidays are skipped, so nothing is entered twice.
- A Class 10-only study-leave day.
- Events for staff, the public, students, Class 5-A, Class 9-A and the Teacher role.
- Private events and to-dos (some done, some overdue) for `demo.teacher` and `demo.admin`.

**Where to see it**
- Admin: `/admin/academics/annual-calendar`, `/admin/calendar`.
- Portal: `/portal/calendar`.

### Certificates and ID cards (`certificates.py`)
**Seeded**
- Templates: Transfer (TC), Bonafide (BON) and Character (CHR).
- 6 certificates issued with gap-free serials: bonafide for `demo.student` and two others, character for two Class 10 students, and one TC.
- ID card templates for students (with barcode) and staff.

**PDF rendering**
- Without Pango (local macOS), issuing returns 503. The seeder then retries with a stub renderer for that call only.
- The service still writes every issue row, serial and audit entry. Reprints render normally where Pango is available (the Docker image).

**Where to see it**
- Admin: `/admin/certificates`, `/admin/certificates/generate`, `/admin/id-cards/students`, `/admin/id-cards/staff`.

### Alumni (`alumni.py`)
**Seeded**
- Profiles for 9 of the 12 alumni (`ctx.alumni_student_ids`); 3 are left without details.
- A past homecoming event with a photo.
- An upcoming career talk.

**Where to see it**
- Admin: `/admin/alumni`, `/admin/alumni/events`, `/admin/reports/alumni`.

### Student CV (`student_cv.py`)
**Seeded**
- CV settings: every section shown; portal edit and download on.
- CVs for 3 Class 9/10 students.
- `demo.student` (Class 5) is not included. If a demo student is in Class 9/10, their CV is saved through the portal instead.

**Where to see it**
- Admin: `/admin/students/cv`.
- Portal: `/portal/cv`.

### Front CMS (`cms.py`)
**Seeded**
- The website is enabled (module toggle and site switch), with:
  - colours and a favicon;
  - contact details and social links.
- 12 generated PNG media files.
- Pages:
  - the Home and Contact system pages, with real content;
  - About us, Admissions and Facilities;
  - a **draft** fee page.
- News: 3 published, 1 **scheduled** (+5 days), 1 **expired**, 1 draft.
- 4 events: past, ongoing and upcoming.
- Gallery: 2 published albums and 1 draft album.
- Banners: 2 live, 1 expired, 1 scheduled.
- Menus:
  - header menu with a nested "Facilities" under About;
  - footer menu with external links.
- 3 contact messages, one already read. These are written as rows plus the same audit entry, because the public form needs Redis rate limiting and e-mails the school.

**Where to see it**
- Admin: `/admin/cms/pages`, `/admin/cms/news`, `/admin/cms/events`, `/admin/cms/gallery`, `/admin/cms/banners`, `/admin/cms/menus`, `/admin/cms/media`, `/admin/settings/front-cms`.
- Public site: `/`.

### System settings (`system_settings.py`)
**Seeded**
- Email settings are saved **disabled**, with Mailpit values (`localhost:1025`, no password), so the console/env configuration stays in force. SMS is untouched.
- Print header/footer for fee receipts, payslips, marksheets and general documents.
- Languages: English (default) and Arabic, plus **Hindi**. Arabic and Hindi have a few overrides (`common.app_name`, `nav.groups.*`).
- Currencies: the base currency plus USD/EUR (or two others when the base is one of those), activated with demo exchange rates.
- File-type rules are left at their defaults. User login logs come from real sign-ins only.

**Where to see it**
- Admin: `/admin/settings/email`, `/admin/settings/print-templates`, `/admin/settings/languages`, `/admin/settings/currencies`, `/admin/settings/files`.

### Custom fields, system fields and profile updates (`custom_fields.py`)
**Seeded**
- Student custom fields:
  - "Aadhaar No" (text with a 12-digit pattern, shown in the table);
  - "Bus Pass" (checkbox);
  - "T-shirt Size" (select, shown on the portal).
- Staff custom field: "PAN Number".
- Values on 14 students (including the transport student, who has a bus pass) and 6 staff.
- System fields: caste, local ID and bank details are hidden.
- Profile-update settings: student and parent editing on, with approval.

**Requests**
- `demo.parent` submitted a guardian-occupation change, which is **approved**.
- `demo.student` submitted a mobile and T-shirt change, which is **pending**.

**Where to see it**
- Admin: `/admin/settings/custom-fields`, `/admin/settings/system-fields`, `/admin/settings/student-profile`.
- Portal: `/portal/profile`.

### Dashboard
Nothing is seeded: the widgets read the data above.

## Context keys added (`ctx.refs`)

| Key | Value |
|---|---|
| `transport.full_vehicle_id` | The van at full capacity |
| `transport.expired_doc_vehicle_id` | The bus with the expired insurance document |
| `transport.route_ids` | The 3 route ids |
| `transport.changed_student` | The student whose pickup point changed mid-year |
| `hostel.full_room_id` | Room B-101 |
| `library.all_issued_book_id` | The title with every copy issued |
| `downloads.public_link_url` | This run's public share link |
| `online_exams.open_exam_id`, `online_exams.completed_exam_id` | The open and the completed exam |
| `_ext.*` | Private caches |

## Writes made outside the services (and why)

| Where | What is written | Why |
|---|---|---|
| Homework | Backdated `HomeworkSubmission` rows | The portal service always stamps `now()` |
| Online exams | Attempt timestamps shifted back with the exam window | Attempts are only accepted inside the window |
| Chat | Message `created_at` and conversation `last_message_at` | Spreads the history over several days |
| CMS | Contact messages | The public form needs Redis rate limiting and sends email |
| Certificates | Stub PDF renderer, only when Pango is missing | Issuing otherwise returns 503 locally |

A few students get portal logins through `students.accounts.ensure_student_login` when they need one: online-exam takers, raters and daily-assignment writers. The password is random and never shown or sent.
