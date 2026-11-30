# Module: Human Resource (HR)

> Smart School (QDOCS), CodeIgniter 3.1.13. The application code is in `application/`. All paths below are relative to `application/`.
> Audience: developers and functional consultants. Payroll is documented separately in [31-module-income-expense-payroll.md](31-module-income-expense-payroll.md).
> Items marked **(unverified)** are inferred from the code and have not been checked against a running instance.

---

## 1. Purpose

The HR module holds the **staff master** (the `staff` table). Every back-office user (Super Admin, Admin, Teacher, Accountant, Librarian, Receptionist and any custom role) is a staff record, and a staff record is also that person's login account (email plus password, `Site::login` → `Staff_model::checkLogin`). The module covers:

- Staff directory: search, profile, add, edit, CSV import, delete, disable and enable
- Staff documents (resume, joining letter, resignation letter, one "other" document) and the staff timeline
- Master data: departments, designations and leave types
- Leave management: per-staff leave allocation, self-service leave application, and admin approval
- Daily staff attendance (manual entry; biometric and QR entry come from `controllers/Biometric.php`)
- Staff ID card templates and bulk generation
- Teacher ratings (students rate teachers; an admin moderates the ratings)
- HR reports: the staff report and the staff attendance reports

Permissions come from **roles** (`roles`, `roles_permissions`, `permission_category`). The role is assigned per staff member in `staff_roles`, with one role per staff member in practice.

---

## 2. Key files

| Layer | Files |
|---|---|
| Controllers | `controllers/admin/Staff.php`, `Department.php`, `Designation.php`, `Leavetypes.php` (class `LeaveTypes`), `Leaverequest.php`, `Staffattendance.php`, `Staffidcard.php`, `Generatestaffidcard.php`, `Timeline.php` (staff and student timeline), `Roles.php`, `Teacher.php` (mostly legacy; see §9) |
| Reports | `controllers/Report.php::staff_report`, `controllers/Attendencereports.php::staffattendancereport`, `::staffdaywiseattendancereport` |
| Models | `Staff_model`, `Department_model`, `Designation_model`, `Leavetypes_model`, `Leaverequest_model`, `Staffattendancemodel`, `StaffAttendaceSetting_model`, `Attendencetype_model`, `Staffidcard_model`, `Generatestaffidcard_model`, `Timeline_model`, `Staffroles_model`, `Role_model`, `Rolepermission_model`, `Userpermission_model`, `Teacher_model` (ratings) |
| Libraries | `libraries/Rbac.php` (permission checks), `libraries/Mailsmsconf.php` (email/SMS dispatch), `libraries/Media_storage.php` (uploads), `libraries/Customlib.php` (barcode/QR, dates) |
| Config | `config/payroll.php` (attendance type ids, leave status keys, contract types, marital status), `config/mailsms.php` (notification event keys) |
| Views | `views/admin/staff/*` (staffsearch, staffcreate, staffedit, staffprofile, disablestaff, departmentType, designation, leavetypes, leaverequest, staffleaverequest, rating, import/), `views/admin/staffattendance/staffattendancelist.php`, `views/admin/staffidcard/*`, `views/admin/generatestaffidcard/*`, `views/admin/staff_timeline.php`, `views/reports/staff_report.php`, `views/attendencereports/staffattendancereport.php` |
| Schema | `controllers/install/database.sql` |

All of these controllers extend `Admin_Controller` (`core/MY_Controller.php:51`). That base class only enforces **login** (`$this->auth->is_logged_in()`). Each action must call `$this->rbac->hasPrivilege()` itself. `Rbac::hasPrivilege` returns `true` whenever the role **name** is `'Super Admin'` (`libraries/Rbac.php:27`).

---

## 3. Permission keys (the HR group, `perm_group_id = 18`, plus related keys)

| Key (`permission_category.short_code`) | Enabled flags | Used in |
|---|---|---|
| `staff` | V/A/E/D | Staff directory, profile, edit, delete |
| `disable_staff` | V only | Disabled-staff list, **and the disable action** |
| `staff_attendance` | V/A/E | Staff attendance entry (only `can_view` is checked) |
| `staff_payroll` | V/A/D | Payroll (see doc 31) |
| `approve_leave_request` | V/E/D | Admin leave-request list and status change |
| `apply_leave` | V/A | Self-service "Apply Leave" page |
| `leave_types` | V/A/E/D | Leave type master |
| `department` | V/A/E/D | Department master |
| `designation` | V/A/E/D | Designation master |
| `can_see_other_users_profile` | V | **Views only** (profile links and sidebar in staffsearch/staffprofile) |
| `staff_timeline` | V/A/E/D | **Views only** (staffprofile.php, staff_timeline.php) |
| `teachers_rating` | V/E/D | **Views only** (rating.php) |
| `staff_id_card` / `generate_staff_id_card` (group 20, Certificate) | V/A/E/D / V | ID card template and generation |
| `staff_attendance_report`, `staff_report` (group 14, Reports) | V | Reports (`staff_report` is checked in the menu view only) |
| `approve_leave` (group 5, Student Attendance) | V/A/E/D | **Student** leave approval (see §8) |
| `superadmin` | – | `Roles.php` (role and permission management) |

### Default grants from the install seed (`roles_permissions`, database.sql:3077)

| Role (id) | HR-related defaults |
|---|---|
| Super Admin (7) | Everything (Rbac bypass by role name) |
| Admin (1) | Every HR key above. `staff_timeline` is seeded with **view = 0** (add/delete = 1) |
| Accountant (3) | Same as Admin except `approve_leave_request` delete = 0, and no `approve_leave` or `staff_report` |
| Teacher (2) | `staff` view, `apply_leave` V/A, `approve_leave` (student) V, `staff_id_card` V/A/E/D, `generate_staff_id_card` V |
| Librarian (4) | `staff` view only. **No `apply_leave`**, so a Librarian cannot open the Apply Leave page by default |
| Receptionist (6) | `staff` view, `staff_id_card` V, `generate_staff_id_card` V. **No `apply_leave`** |

Seed roles have `roles.is_active = 0` (an int), yet `Staff_model::getStaffRole()` filters on `is_active = "yes"` (`models/Staff_model.php:463`). This only works because MySQL casts `'yes'` to `0`. If a DBA sets a role to `is_active = 1`, the role would **disappear** from the dropdowns (unverified, but it follows from MySQL's cast rules).

---

## 4. Features by role

| Capability | Super Admin | Admin / Accountant (default) | Teacher | Librarian | Receptionist | Any logged-in staff (self-service) |
|---|---|---|---|---|---|---|
| View staff directory and profiles | ✔ | ✔ | ✔ (list; profile links hidden without `can_see_other_users_profile`, but the URL still works) | ✔ | ✔ | Own profile always (`Staff::profile` skips the permission check for self, `Staff.php:132`) |
| Add, edit and import staff | ✔ | ✔ | – | – | – | – |
| Edit, disable or enable a **Super Admin** record | Only their own record (email match, `Staff.php:1014-1025`, `1302-1313`) | ✘ | ✘ | ✘ | ✘ | – |
| Delete staff | ✔ (never self, never a Super Admin, `Staff.php:1261-1269`) | ✔ | – | – | – | – |
| Disable or enable staff | ✔ (with a "disable date" modal) | ✔ (direct link, no date) | – | – | – | – |
| Department, designation and leave type masters | ✔ | ✔ | – | – | – | – |
| Mark staff attendance | ✔ | ✔ | – | – | – | – |
| Approve or reject staff leave; add leave on behalf of staff | ✔ | ✔ (Accountant: no delete) | – | – | – | – |
| Apply for leave | ✔ | ✔ | ✔ | ✘ by default | ✘ by default | Needs `apply_leave` |
| Change password | Own, plus any non-Super-Admin (UI) | Own (UI) | Own (UI) | Own (UI) | Own (UI) | See bug B1: the endpoint itself has no checks |
| Staff ID cards | ✔ | ✔ | ✔ | – | View / generate | – |
| Moderate teacher ratings | ✔ | ✔ | – | – | – | – |
| Staff timeline | ✔ | Add/delete (view = 0 in seed) | – | – | – | Sees own timeline items flagged "visible to this person" |

The "Super Admin visibility" school setting (`superadmin_visible`) hides role 7 staff from lists, attendance, leave and reports for everyone who is not a Super Admin (`Staff_model::get`, `getEmployee`, `searchFullText`, `Leaverequest_model::staff_leave_request`, `Staffattendancemodel::searchAttendenceUserType`).

---

## 5. URL reference

`admin/` controllers are routed as `admin/<controller>/<method>/<args>`. "None" in the permission column means the controller performs **no** RBAC check, so any logged-in staff member can call the URL.

### 5.1 Staff (`controllers/admin/Staff.php`)

| URL | What it does | Permission checked |
|---|---|---|
| `admin/staff` (index) | Staff directory. Search by role (`search_filter`) or free text (`search_full`), active staff only | `staff` view |
| `admin/staff/disablestafflist` | Directory of disabled staff (`is_active = 0`) | `disable_staff` view |
| `admin/staff/profile/{id}` | Profile tabs: details, payroll, leaves (allocated vs used), attendance calendar, documents, timeline, reviews | `staff` view (skipped for own id) |
| `admin/staff/ajax_attendance` (POST id, year) | Year attendance grid for the profile | **None** |
| `admin/staff/create` | Add staff form and save | **None** (`Staff.php:364`) |
| `admin/staff/edit/{id}` | Edit staff, role, leave allocation and documents | `staff` edit, plus the Super Admin rule |
| `admin/staff/delete/{id}` | Hard delete | `staff` delete, not self, not role 7 |
| `admin/staff/disablestaff/{id}` | Sets `is_active = 0` and `disable_at` (the date is required only when a Super Admin acts) | `disable_staff` **view** |
| `admin/staff/enablestaff/{id}` | Sets `is_active = 1` and clears `disable_at` | **None** (Super Admin rule only) |
| `admin/staff/change_password/{id}` (AJAX) | Sets a new password hash for **any** staff id | **None** (`Staff.php:1441`) |
| `admin/staff/import`, `admin/staff/exportformat` | CSV import and sample CSV download (`backend/import/staff_csvfile.csv`) | **None** |
| `admin/staff/download/{staff_id}/{doc}`, `admin/staff/doc_delete/{id}/{doc}` | Download or delete a staff document | **None** |
| `admin/staff/leaverequest` | Self-service "Apply Leave" page (own requests) | `apply_leave` view |
| `admin/staff/getEmployeeByRole` (POST role) | JSON list of staff by role | **None** (the output includes `staff.*`, see B6) |
| `admin/staff/rating`, `ratingapr/{id}`, `delete_rateing/{id}` | List, approve and delete teacher ratings | **None** (the view checks `teachers_rating`) |
| `admin/staff/permission/{id}` | Legacy per-user permissions (`user_permissions`) | **None**. The table does not exist in the schema (see Q8) |
| `admin/staff/staffLeaveSummary` | Leave summary | **None**. The view `admin/staff/staff_leave_summary` is missing (broken) |

### 5.2 Masters

| URL | What it does | Permission |
|---|---|---|
| `admin/department/department` | List and add/edit departments (POST `departmenttypeid` means edit) | `department` add/edit, checked **only on save**. Listing is unchecked |
| `admin/department/departmentedit/{id}` | Edit form | **None** |
| `admin/department/departmentdelete/{id}` | Delete (GET) | **None**. See B3 (cascade) |
| `admin/designation/designation`, `/designationedit/{id}`, `/designationdelete/{id}` | Same pattern as departments | `designation` add/edit on save only; edit and delete are unchecked |
| `admin/leavetypes`, `/createleavetype`, `/leaveedit/{id}`, `/leavedelete/{id}` | Leave type master | `leave_types` add/edit on save only; index, edit and delete are unchecked |

### 5.3 Leave (`controllers/admin/Leaverequest.php`)

| URL | What it does | Permission |
|---|---|---|
| `admin/leaverequest/leaverequest` | Admin list of all staff leave requests | `approve_leave_request` view |
| `admin/leaverequest/leaveStatus` (POST) | Change status (`approve`/`disapprove`/`pending`) and admin remark | `approve_leave_request` edit |
| `admin/leaverequest/addLeave` (POST) | Admin adds or edits a request for any staff member, with any status | **None** |
| `admin/leaverequest/add_staff_leave` (POST) | Logged-in staff member applies for leave (status is forced to `pending`) | **None** (the page itself needs `apply_leave` view) |
| `admin/leaverequest/countLeave/{staff_id}` | Returns an HTML `<select>` of leave types with remaining balance > 0 | **None** |
| `admin/leaverequest/leaveRecord` (POST id) | JSON details of one request | **None** |
| `admin/leaverequest/remove/{id}/{staff_id}` | Deletes a request and its attachment | **None** |
| `admin/leaverequest/downloadleaverequestdoc/{staff_id}/{id}` | Downloads the attachment | **None** |

### 5.4 Attendance, ID cards, timeline, roles

| URL | What it does | Permission |
|---|---|---|
| `admin/staffattendance` (index) | Pick a role name and date, then mark attendance for each staff member (type, in/out time, remark). "Save" performs an upsert | `staff_attendance` **view** (also used for saving) |
| `admin/staffattendance/profileattendance` | Debug-style page hard-coded to `staff_id = 8` (`Staffattendance.php:165`) | **None** |
| `admin/staffidcard` (index/create/edit) | ID card templates (background, logo, signature, field toggles) | `staff_id_card` V/A/E |
| `admin/staffidcard/delete/{id}` | Deletes a template and its images | **None** (`Staffidcard.php:285`) |
| `admin/staffidcard/view` | Preview | **None** |
| `admin/generatestaffidcard` | Choose a template and role | `generate_staff_id_card` view |
| `admin/generatestaffidcard/search`, `/generatemultiple` | List staff and render the cards (generates barcode/QR) | **None** |
| `admin/timeline/add_staff_timeline`, `editstafftimeline`, `delete_staff_timeline/{id}`, `getstaffsingletimeline`, `download_staff_timeline/{id}`, `staff_timeline/{id}` | Staff timeline CRUD (AJAX) | **None** in the controller; `staff_timeline` is checked in the views only |
| `admin/roles`, `/permission/{id}`, `/edit/{id}` | Role CRUD and the permission matrix | `superadmin` view |
| `admin/roles/delete/{id}` | Deletes a role | **None** (`Roles.php:179`) |

### 5.5 Reports

| URL | What it does | Permission |
|---|---|---|
| `report/staff_report` | Staff list filtered by joining-date period, status, role and designation. Shows allocated leave per type and custom fields | **None** in the controller (the menu checks `staff_report`) |
| `attendencereports/staffattendancereport` | Month-by-day matrix per role, with totals per attendance type (`payroll_model::count_attendance_obj`) | `staff_attendance_report` view |
| `attendencereports/staffdaywiseattendancereport` | Attendance for one day, with mode filter (manual/QR/biometric) | `attendance_report` view |
| `admin/payroll/payrollreport` | See doc 31 | `payroll_report` |

---

## 6. Controller → model → table mapping

| Controller | Model(s) | Tables |
|---|---|---|
| Staff | Staff_model, Leaverequest_model, Staffattendancemodel, Payroll_model, Timeline_model, Customfield_model, Role_model, Userpermission_model | `staff`, `staff_roles`, `staff_leave_details`, `leave_types`, `staff_attendance`, `staff_attendance_type`, `staff_payslip`, `staff_timeline`, `staff_rating`, `custom_fields`, `custom_field_values`, `department`, `staff_designation`, `roles`, `sch_settings` (staff ID auto-number) |
| Department | Department_model | `department` (`department_name`, `is_active`) |
| Designation | Designation_model | `staff_designation` (`designation`, `is_active`) |
| LeaveTypes | Leavetypes_model, Staff_model | `leave_types` (`type`, `is_active`) |
| Leaverequest | Leaverequest_model, Staff_model | `staff_leave_request`, `staff_leave_details`, `leave_types` |
| Staffattendance | Staffattendancemodel, StaffAttendaceSetting_model, Attendencetype_model | `staff_attendance`, `staff_attendance_type`, `staff_attendence_schedules` |
| Staffidcard / Generatestaffidcard | Staffidcard_model, Generatestaffidcard_model | `staff_id_card`, `staff` |
| Timeline (staff part) | Timeline_model | `staff_timeline` |
| Roles | Role_model, Rolepermission_model | `roles`, `roles_permissions`, `permission_category`, `permission_group` |
| user/Teacher::rating (student portal) | Teacher_model::rating | `staff_rating` |

### Key tables (from `database.sql`)

| Table | Important columns / notes |
|---|---|
| `staff` | `employee_id` (**UNIQUE KEY**), `email` (no DB unique constraint; uniqueness is enforced in code), `password` (hash via `Enc_lib::passHashEnc`), `department` → FK `department.id` **ON DELETE CASCADE**, `designation` → FK `staff_designation.id` **ON DELETE CASCADE** (database.sql:8395-8396), `is_active` (1/0), `disable_at`, bank fields, `basic_salary`, `contract_type`, social links, document file names (`resume`, `joining_letter`, `resignation_letter`, `other_document_name/file`), `user_id`, `lang_id`, `currency_id`, `verification_code` |
| `staff_roles` | `staff_id`, `role_id` (one row per staff member, updated in place on edit) |
| `staff_leave_details` | Allocation: `staff_id`, `leave_type_id` (FK **CASCADE** to `leave_types`), `alloted_leave` |
| `staff_leave_request` | `leave_from`, `leave_to`, `leave_days`, `status` (varchar: `approve`/`disapprove`/`pending`), `employee_remark`, `admin_remark`, `approve_date`, `applied_by` (FK to staff, **CASCADE**), `document_file`, `date` (applied date) |
| `staff_attendance` | `date`, `staff_id`, `staff_attendance_type_id`, `in_time`, `out_time`, `remark`, `biometric_attendence`, `qrcode_attendance`, `biometric_device_data`, `user_agent` |
| `staff_attendance_type` | Seed: 1 Present, 2 Late, 3 Absent, 4 Half Day, 5 Holiday, 6 Half Day Second Shift. These ids are mirrored in `config/payroll.php` `staffattendance` |
| `staff_timeline` | `staff_id`, `title`, `timeline_date`, `description`, `document`, `status` (`'yes'` = visible to the staff member) |
| `staff_rating` | `staff_id`, `user_id`, `role` (student/parent), `rate`, `comment`, `status` (1 = approved) |
| `staff_id_card` | Template text, images, colour, `enable_*` field toggles, `enable_vertical_card` |

---

## 7. Business rules and validation

### 7.1 Staff create and edit (`Staff::create` 364, `Staff::edit` 984)

- **Required fields:** name, role, gender, DOB, email. Staff custom fields flagged "validation" are also required.
- **Email:** `valid_email` plus a uniqueness check across all staff (`Staff_model::valid_email_id` / `check_email_exists`). On edit, the current record is excluded via the hidden `editid` field. The email doubles as the **login username**.
- **Staff ID (`employee_id`):**
  - If the school setting `staffid_auto_insert = 0`: the ID is entered manually. It is required and must be unique (`username_check` → `valid_employee_id`, `Staff_model.php:342`).
  - If `staffid_auto_insert = 1`: the first staff member gets `staffid_prefix . staffid_start_from`, and `staffid_update_status` is then flipped to 1 (`Staff_model::batchInsert`). Later staff get prefix + `sprintf("%0{staffid_no_digit}d", <numeric part of the last inserted staff's employee_id> + 1)` (`Staff.php:628-645`). If the ID already exists, the insert is aborted (see Q2). On edit, the ID is not editable when auto-insert is on.
  - The DB also enforces `UNIQUE(employee_id)`.
- **Password:** a random 6-character lowercase alphanumeric password is generated (`Role::get_random_password`), stored hashed, and sent via the `staff_login_credential` notification.
- **Uploads:** photo goes to `uploads/staff_images/` (checked against the image extension, MIME and size allow-lists in `filetype` settings). Four documents go to `uploads/staff_documents/{staff_id}/` (file allow-list, with MIME sniffed via `finfo`).
- **Leave allocation:** entered per leave type at creation (`leave_type[]`, `alloted_leave_{id}`) and edited on the edit form (`staff_leave_details` upsert by `altid`).
- **Barcode/QR:** `Customlib::generatestaffbarcode()` runs after create, edit and import, according to the `scan_code_type` setting.
- **Super Admin protection:** a role-7 record can be edited, disabled or enabled only by the Super Admin whose **email** matches (`Staff.php:1014-1025`, `1302-1313`, `1338-1349`). No one can delete a role-7 record or their own record (`Staff.php:1261-1269`).

### 7.2 Disable, enable and delete

- Disable sets `is_active = 0`. When a Super Admin disables someone, a date is required and stored in `disable_at`; other roles disable through a plain link with no date (`Staff.php:1284-1319`). A disabled staff member cannot log in (`Site.php:117`, `228`).
- Enable sets `is_active = 1` and `disable_at = ''`.
- The profile UI offers Delete only for **disabled** staff. The controller does not enforce this, so active staff can be deleted through the URL.
- Delete removes the staff member's custom-field values, then the `staff` row. The DB cascades to attendance, leave, payslips, ratings, timeline, class-teacher links, homework, enquiries, item issues and more (many `ON DELETE CASCADE` FKs to `staff`).

### 7.3 Leave

- Leave statuses are the keys of `config/payroll.php` `status`: `approve`, `disapprove`, `pending`.
- **Days** = `date_diff(from, to)` in calendar days + 1 (`Leaverequest::dateDifference`). Weekends and holidays are **not** excluded.
- **Balance** = `alloted_leave − SUM(leave_days WHERE status != 'disapprove')` for that staff member and leave type (`Leaverequest_model::myallotedLeaveType`, `countLeavesData`). **Pending requests consume balance.** A request is rejected when `balance < requested days`. The type dropdown (`countLeave`) lists only types with balance > 0.
- **Self-service** (`add_staff_leave`): `staff_id` = the logged-in user and status = `pending`. The attachment goes to `uploads/staff_documents/{staff_id}/`.
- **Admin on behalf** (`addLeave`): role, employee, dates, type and **status** are chosen by the admin. `applied_by` = the acting staff member.
- **Approve/reject** (`leaveStatus`): sets `status` and `admin_remark`; `approve_date = today` for any non-pending status, including `disapprove`.
- There is no validation that `to >= from` and no overlap check (see Q5).

### 7.4 Staff attendance

- The entry screen filters by **role name** (`roles.name`) and date. Each row posts an attendance type, optional in/out time and a remark. `Staffattendancemodel::addorUpdate` upserts on `(staff_id, date)`.
- If both in-time and out-time are empty, both are stored as NULL. Otherwise both are normalised to `H:i:s`.
- Role-wise attendance schedules (`staff_attendence_schedules`, set up in `Schsettings`) are displayed through `getRoleWiseAttendanceSetting`. They are used for QR/biometric auto-marking (unverified: not traced in depth).
- `is_first_time_attendance` tells the view whether any record already exists for that date (used to pre-select defaults).
- Profile and report totals count rows per `staff_attendance_type_id` using the ids in `config/payroll.php`.

### 7.5 Import (`Staff::import` 1477)

- A role is required; designation and department are optional and apply to **all** rows. The file must have a `.csv` extension and a CSV-ish MIME type.
- A row is **silently skipped** if its `employee_id` already exists or its `email` already exists. Nothing else is validated: no required fields, no email format, no date format.
- Values are converted to UTF-8 and inserted **as-is**. Dates such as `dob` and `date_of_joining` are not converted to `Y-m-d` (unverified: this depends on the CSV content).
- No leave allocations are created. Auto staff-ID numbering is **not** applied (the ID comes from the CSV).

---

## 8. Student leave approval (`controllers/admin/Approve_leave.php`)

Despite the name, `Approve_leave` handles **student** leave (`student_applyleave`, `Apply_leave_model`). It sits under the *Attendance* menu, uses permission `approve_leave` (Student Attendance group) and stores files in `uploads/student_leavedocuments/`. It is documented here only to avoid confusion with staff leave; see the student attendance documentation.

- `index` checks `approve_leave` view. `add`, `status`, `remove_leave`, `get_details` and `download` have **no** RBAC check.
- The class-teacher restriction (`canApproveLeave`: class teacher or subject teacher of the class/section) applies **only** when `role_id == 2` **and** `class_teacher == "yes"` (`Approve_leave.php:70`, `181`, `211`). A teacher without that flag bypasses the restriction.
- `status()` sets `approve_by` but not `approve_date` (`Approve_leave.php:190-198`). `add()` sets both.

---

## 9. Teacher.php (legacy, plus class-teacher assignment)

- `index`, `create`, `edit`, `view` and `delete` use `Teacher_model`, which reads and writes a `teachers` table that **does not exist** in `database.sql`. These screens are dead or broken. Teachers are now ordinary staff with role 2 (`Staff_model::getStaffbyrole(2)`).
- `create` also sends `mailsms('login_credential', …)`, which has no handler (see §10).
- The live part is `assign_class_teacher` (Academics menu, permission `assign_class_teacher`). It writes `class_teacher (class_id, section_id, staff_id, session_id)`. `update_class_teacher` and `classteacherdelete` have **no** permission checks.

---

## 10. Notifications

The HR code sends notifications through `Mailsmsconf::mailsms($event, …)`. `$event` is mapped by `config/mailsms.php`, and the switches come from `notification_setting` (mail/SMS/push, recipients, template). An event fires only if its `notification_setting` row enables mail or SMS **and** `is_staff_recipient`.

| Trigger | Event key | Channel | Notes |
|---|---|---|---|
| Staff created (`Staff::create`) | `staff_login_credential` | Email and SMS (`sendStaffLoginCredential`) | Sends username (email), plain password and employee ID |
| Staff CSV import | `login_credential` | **None**. No branch in `Mailsmsconf::mailsms` and no `notification_setting` row, so imported staff never receive credentials (`Staff.php:1594`) |
| Legacy `Teacher::create` | `login_credential` | None (same reason) |
| Staff attendance saved with type **Absent** (id 3) | `staff_absent_attendence` | Email and SMS to each absent staff member | `Mailsmsconf::send_staff_absent_attendence` |
| Staff attendance saved with type Present | `staff_present_attendence` | **Never fires**. `$present_staff_list` is never built (`Staffattendance.php:103`) |
| Staff applies for leave (`add_staff_leave`) | Direct `mailer->send_mail` | Email to the school setting `staff_notification_email`, with the attachment | Not template-driven; not sent for `addLeave` |
| Leave approved or rejected | – | **None** | No notification to the applicant |
| Disable, enable, delete, password change | – | None | |

Push notifications are not used by the HR flows (they apply to student/parent app keys only).

---

## 11. Reports

| Report | Source | Notes |
|---|---|---|
| Staff Report | `Report::staff_report` → `Staff_model::staff_report` | Filters: joining-date period (`search_type`), status (active/disabled/"both"), role, designation. Shows custom fields and allocated leave per type (`GROUP_CONCAT(leave_type_id@alloted_leave)`). See B4 and Q6 |
| Staff Attendance Report (monthly) | `Attendencereports::staffattendancereport` | Role (by **name**), month and year → day grid plus per-type counts (`payroll_model::count_attendance_obj`). The computed `$year` from session and start month is unused; the selected year is used instead |
| Staff Day-wise Attendance | `Attendencereports::staffdaywiseattendancereport` | One date, with filter by entry mode (1 manual, 2 QR, 3 biometric) |
| Profile attendance tab | `Staff::profile` / `ajax_attendance` | Always builds the **current calendar year** on first load, with one SQL query per day (≈365 queries) |
| Leave balances | Profile "Leaves" tab | Allocated vs "approve_leave", which actually includes pending requests (`status != 'disapprove'`) |
| Payroll report | see doc 31 | |

---

## 12. Quirks, bugs and risks

Severity: **H** = security or data loss, **M** = functional bug, **L** = cosmetic or maintainability.

### Security and authorization

| # | Sev | Finding | Location |
|---|---|---|---|
| B1 | H | `change_password($id)` has no permission or ownership check. Any logged-in staff member can reset **any** staff password, including a Super Admin's, by POSTing `new_pass`/`confirm_pass`. The UI restriction (own profile, or a Super Admin changing others) is cosmetic | `controllers/admin/Staff.php:1441-1475` |
| B2 | H | `create()` and `import()` have no `staff` can_add check. Any logged-in user can create staff with **any role, including Super Admin (7)**, which amounts to privilege escalation | `Staff.php:364`, `Staff.php:1477` |
| B3 | H | Deleting a department, designation or leave type goes through unauthenticated-by-RBAC GET URLs **and cascades**: `staff.department` and `staff.designation` FKs are `ON DELETE CASCADE`, so deleting a department **deletes every staff member in it**, and with them their attendance, payslips and so on. Deleting a leave type deletes all its allocations and leave requests | `Department.php:75-79`, `Designation.php:78-82`, `Leavetypes.php:95-99`; `database.sql:8395-8396`, `8409`, `8418` |
| B4 | H | SQL injection: `report/staff_report` concatenates `$_POST['role']` and `$_POST['designation']` into SQL, with no permission check on the controller | `controllers/Report.php:912`, `917` |
| B5 | H | SQL injection: `myallotedLeaveType` builds a sub-select with raw `$leave_type_id`/`$id` (from POST `leave_type` and `empname`) and escaping disabled (`select(..., false)`) | `models/Leaverequest_model.php:88` |
| B6 | M | `getEmployeeByRole` (no permission check) returns `staff.*` as JSON, **including password hashes** and bank details | `Staff.php:1363-1368`, `Staff_model.php:522` |
| B7 | M | Other string-concatenated SQL: `searchAttendanceReport` (`roles.name = '$user_type'`, from POST role), `Staff_model::remove` (`IN ($id)`), `getByVerificationCode`, `get_staff_list` | `models/Staffattendancemodel.php:167`; `Staff_model.php:284`, `222`, `974` |
| B8 | M | Missing RBAC checks on state-changing endpoints: `enablestaff`, `doc_delete`, `download`, `ratingapr`, `delete_rateing`, `permission`, `Leaverequest::addLeave`/`remove`/`add_staff_leave`, `Staffidcard::delete`, all staff-timeline actions, `Roles::delete` (deleting a system role breaks logins), `Teacher::classteacherdelete` | `Staff.php:298-309`, `1332`, `1378`, `1674-1685`; `Leaverequest.php:114`, `146`, `244`; `Staffidcard.php:285`; `Timeline.php:66`, `143`, `282`; `Roles.php:179` |
| B9 | M | Inconsistent permission semantics: disabling staff requires only `disable_staff` **can_view**. Saving attendance requires only `staff_attendance` **can_view** (can_add/can_edit are never checked). Department, designation and leave type listing needs no view permission | `Staff.php:1277`, `Staffattendance.php:26` |
| B10 | L | `Staff::profile` checks only `staff` view. `can_see_other_users_profile` is enforced only by hiding links in the views, so any role with `staff` view (Teacher, Librarian, Receptionist by default) can open any profile by URL, including salary, bank details and payslips | `Staff.php:129-136`, `views/admin/staff/staffsearch.php:136` |

### Functional bugs

| # | Sev | Finding | Location |
|---|---|---|---|
| Q1 | M | Admin-added leave with status "approved" never gets `approve_date`: the code compares against `'approved'`, but the status key is `'approve'` | `Leaverequest.php:200` vs `config/payroll.php` |
| Q2 | M | When an auto-generated staff ID already exists, the error path references undefined `$admission_no` ("Admission No … already exists"), then renders the form **twice** (no return after the first render) | `Staff.php:712-722` |
| Q3 | M | `$fourth_title` is undefined when a fourth document is uploaded on create, so `other_document_name` is saved empty or raises a notice. On edit it is also undefined when a new fourth file is uploaded | `Staff.php:687-694`, `1229-1236` |
| Q4 | M | Present-attendance notifications never fire (`$present_staff_list` undefined). The present handler also expects a different payload (`['staff_id']`, `['in_time']`) | `Staffattendance.php:103-105`; `libraries/Mailsmsconf.php:540-570` |
| Q5 | M | Leave: no `to >= from` check (`%a` is absolute, so reversed dates are accepted), no overlap check, and weekends and holidays are counted. When **editing** an existing request, its own days remain in `total_applied`, so valid edits can be rejected as over balance | `Leaverequest.php:138-188`, `272-281` |
| Q6 | M | Staff report status "both" filters `is_active IN (1,2)`, so disabled staff (0) are excluded | `Report.php:897` |
| Q7 | M | Imported staff get no credentials notification (`login_credential` event unhandled). Import also stores the **role id into `staff.user_id`** and does not validate or convert dates | `Staff.php:1570`, `1594` |
| Q8 | M | `Staff::permission` / `Userpermission_model` target a non-existent `user_permissions` table, and the model contains a debug `print_r` | `Staff.php:1378`; `models/Userpermission_model.php:26-30` |
| Q9 | M | `staffLeaveSummary` loads the missing view `admin/staff/staff_leave_summary`. `Staffattendance::profileattendance` is hard-coded to staff id 8. `Timeline::staff_timeline($id = 77)` has a hard-coded default | `Staff.php:1354-1361`; `Staffattendance.php:165`; `Timeline.php:150` |
| Q10 | M | `searchAttendenceUserTypeWithMode` **overwrites** the mode condition with `roles.id != 7` when Super Admin is hidden, so the day-wise report's manual/QR/biometric filter is ignored for non-Super-Admins | `models/Staffattendancemodel.php:69-83` |
| Q11 | L | Profile "Reviews" tab test `$staff['user_type'] == 2` compares a role **name** with 2, so the tab is likely never shown (unverified in the UI) | `views/admin/staff/staffprofile.php:252`, `966` |
| Q12 | L | Auto staff-ID uses the employee ID of the **highest `staff.id`** (`lastRecord`), minus the prefix, + 1. A manually or CSV-imported ID in that row breaks the numbering | `Staff.php:632-635`, `Staff_model.php:812` |
| Q13 | L | Full-text search: the role-name clause is `LIKE '%term'` (no trailing `%`), so it only matches role names ending with the term | `Staff_model.php:628` |
| Q14 | L | `Staffattendance::index` loads **every** `staff_attendance` row (`staffattendancemodel->get()`) on each POST and never uses it. `Staff::profile` runs about 365 per-day queries | `Staffattendance.php:52`; `Staff.php:211-231` |
| Q15 | L | Staff timeline: `delete_staff_timeline` does not delete the file. `editstafftimeline` bypasses `media_storage` and names the file `{id}.{ext}` using `move_uploaded_file` | `Timeline.php:143-148`, `311-316` |
| Q16 | L | `Approve_leave` (student leave): class-teacher restriction bypass and missing RBAC checks (see §8) | `Approve_leave.php:70`, `89`, `175`, `205` |
| Q17 | L | `Teacher.php` CRUD depends on the non-existent `teachers` table | `controllers/admin/Teacher.php:19-29`, `187-243`; `models/Teacher_model.php:19` |
| Q18 | L | `Staff_model::remove`/`disablestaff` use `trans_start` with manual `trans_commit` and return undefined `$staff_id` | `Staff_model.php:280-296`, `701-715` |
| Q19 | L | `role_id == 7` / role name `'Super Admin'` are hard-coded in many places (Rbac bypass by **name**: renaming the role removes the bypass) | `libraries/Rbac.php:27`, `Staff.php:1014`, `1263`, `1284` |

---

## 13. Suggested fixes (for maintainers)

1. Add `hasPrivilege` checks (the matching key and action) to every mutating endpoint in §5 that is marked "None", starting with B1, B2, B3 and B8. For `change_password`, allow the caller's own id or `staff` can_edit, and never allow changing a role-7 record except by the same Super Admin.
2. Convert the delete URLs to POST with CSRF, and block deleting a department, designation or leave type while it is referenced. Alternatively, change the FKs to `ON DELETE SET NULL` / `RESTRICT`.
3. Replace concatenated SQL with query-builder bindings (B4, B5, B7).
4. Fix `'approved'` → `'approve'` (Q1), the "both" filter to `0,1` (Q6), and build `$present_staff_list` (Q4). Map the import notification to `staff_login_credential` (Q7).
5. In leave validation, require `to >= from`, check for overlapping requests, and exclude the current request's own days from the balance check when editing (Q5).
