# 50 — Student & Parent Portal

Audience: developers maintaining Smart School (QDOCS, CodeIgniter 3.1.13).
Scope: everything under `application/controllers/user/` except `user/gateway/*` (online fee payment; see [32-payment-gateways.md](32-payment-gateways.md)), the base controllers and libraries the portal relies on, and `application/views/user/` + `application/views/layout/student/`.

All paths are relative to `application/` unless stated otherwise. Line numbers are from the snapshot this doc was written against.

> **Read the security section (§9) before you change anything in the portal.** The portal has several authorization gaps, including legacy admin-style write endpoints that any logged-in student or parent can reach.

---

## 1. Summary

- Students and parents use **one** portal (`/user/...`). Both roles are stored in the same session key, `student`, and share one layout (`views/layout/student/header.php` + `footer.php`).
- The role is held in `$_SESSION['student']['role']` and is `student`, `parent` or `guest`. `guest` is the Online Course addon's buyer role, and that addon is **not** in this code base.
- A parent always works *as one child at a time*. After login, the parent picks a child (or the default child is chosen for them), and from then on `session['student']['student_id']` holds **that child's** `students.id`. Nearly every portal page reads data through that id and through `session['current_class']`.
- Per-module visibility for students and parents comes from table `permission_student` (columns `student` and `parent`), via `libraries/Studentmodule_lib.php`. **Only the sidebar/header checks it. Controllers never do** (§5).

---

## 2. Login flow and session shape

### 2.1 Entry point: `Site::userlogin()` (`controllers/Site.php:419-582`)

1. It reads `sch_settings.student_panel_login` / `parent_panel_login`. If both are 0, it redirects to the staff login (`site/login`) (`Site.php:423-435`).
2. If the Google Authenticator addon module is present and active, it redirects to `gauthenticate/userlogin`. That controller is not in this snapshot (addon).
3. An optional captcha applies (`captcha` table row `userlogin`; see [52-integrations-and-apis.md](52-integrations-and-apis.md#captcha)).
4. `User_model::checkLogin()` (`models/User_model.php:68-116`):
   - First it tries a **student** match: `users.username = ?`, optionally OR `students.admission_no` / `students.mobileno` / `students.email`, depending on the JSON setting `sch_settings.student_login`.
   - If that fails, it tries a **parent** match: `users JOIN students ON students.parent_id = users.id`, optionally OR `students.guardian_phone` / `guardian_email`, depending on `sch_settings.parent_login`.
   - **Passwords are stored and compared in plaintext** (`$result[0]->password == $data['password']`, `User_model.php:92,110`).
5. The user record is then loaded by role:
   - student → `read_user_information()` (`User_model.php:146`)
   - parent → `checkLoginParent()` (`User_model.php:118-144`)
6. `session['student']` is built (`Site.php:531-562`) and the user is redirected to `user/user/choose`.

Quirk: `checkLoginParent()` builds `WHERE username=? OR guardian_phone=? OR guardian_email=? AND password=?`. SQL precedence binds `AND` tighter, so the password check only applies to the last OR branch. It is harmless today only because `checkLogin()` already verified the password in PHP. Do not call `checkLoginParent()` on its own.

### 2.2 `session['student']` keys

| key | student | parent |
|---|---|---|
| `id` | `users.id` of the student login | `users.id` of the parent login |
| `student_id` | `students.id` | at login: `users.user_id` of the parent row (not meaningful); **replaced by the selected child's `students.id`** in `choose()` / class switch |
| `role` | `student` | `parent` |
| `username` | student full name | `students.guardian_name` (of the first matching child row) |
| `image` | student photo | father/mother/guardian pic, based on `guardian_is` |
| `language`, `is_rtl`, `currency*`, `date_format`, `timezone`, `sch_name`, `theme`, `db_array`, `superadmin_restriction`, `admin_panel_whatsapp*` | same for both | |

There is a second key, `session['current_class']` = `{class_id, section_id, student_session_id[, session_id]}`. This is the "active enrolment" that portal pages use.

Optional key: `session['session_array']` = `{session_id, session}`. It is set by the session switcher (`Common::updateSession`) or when a student has no enrolment in the current session.

### 2.3 Base controller gate: `Student_Controller` (`core/MY_Controller.php:111-157`)

Every portal controller in `controllers/user/` extends `Student_Controller`. Its constructor:

1. shows the maintenance page if `sch_settings.maintenance_mode` is set;
2. loads `studentmodule_lib`, `cart` and `config/app-config.php`;
3. calls `Auth::is_logged_in_user('student')` (`libraries/Auth.php:95-122`):
   - no `session['student']` → it remembers the URL in `$_SESSION['redirect_to_user']` and redirects to `site/userlogin`;
   - role `guest` → allowed through immediately;
   - no `session['current_class']` → it redirects to `user/user/choose`, unless the current method is already `choose`;
   - **the `$role` argument is only tested for truthiness. The role in the session is never compared to it**, so any session holding a `student` key passes, whatever its role;
4. applies the **fee lock** (`check_lock_enabled()`, `helpers/custom_helper.php:68`). If `sch_settings.is_student_feature_lock` is on and the active enrolment has fees overdue by more than `lock_grace_period` days, only these methods stay open. Everything else redirects to `user/user/fees`:
   - `user::fees`, `getcollectfee`, `geBalanceFee`, `change_currency`, `user_language`, `addstudentfee`
   - `offlinepayment::index`

`Parent_Controller` (`MY_Controller.php:209-220`) is **dead code**. No controller extends it, and it loads a `parentmodule_lib` library that does not exist. The route `parent/unauthorized` → `parent/parents/unauthorized` (`config/routes.php:20`) also points at a controller that does not exist.

---

## 3. Parent → child mapping and "sibling switching"

### 3.1 Data model

- A parent is a row in `users` with `role='parent'`.
- A child is linked through **`students.parent_id = users.id`** (the parent's `users.id`, not a separate parent table). All siblings share one parent login.
- `users.childs` is a legacy comma list. `Common::parents()` (`controllers/Common.php:16-36`) is a one-off migration helper that copies `users.childs` into `students.parent_id`. It is **publicly reachable with no authentication** at `GET /common/parents`: it runs an UPDATE across all parent rows and outputs nothing.
- `Student_model::getParentChilds($parent_id)` (`models/Student_model.php:115-120`) returns every active child with an enrolment in the **current** session, ordered by `student_session.default_login DESC, class_id ASC`.

### 3.2 `User::choose()` (`controllers/user/User.php:38-104`)

- **Student:** lists the student's enrolments in the current session. This matters for the "multi class" feature, where one student can have several `student_session` rows. If there is none, it falls back to the latest older session and forces `session_array` to it.
- **Parent:** lists all children (`getParentChilds`).
- If the first row has `default_login = 1`, it auto-selects that row and redirects to the dashboard.
- Otherwise it shows `views/user/choose.php` (a radio list). On POST `clschg=<student_session_id>`:
  - it loads that student;
  - it sets `session['student']['student_id']` to that student;
  - it **persists `student_session.default_login = 1`** on the chosen row (`User.php:95`), so later logins skip the chooser. Note that the flag is never cleared on the other rows;
  - it sets `current_class` and redirects to the dashboard.

### 3.3 In-portal switcher

- Header icon "switch class" (`views/layout/student/header.php:170-175`) is shown when the `multi_class` permission is on. It opens `#classSwitchModal`.
- The modal body comes from `GET/POST /common/getStudentSessionClasses` (`Common.php:55-71`, view `views/partial/_studentSessionClasses.php`). For a parent it lists all children, labelled `name class (section)`.
- On submit, the form (`views/layout/student/footer.php:62`) POSTs `clschg=<student_session_id>` to `/common/getStudentClass` (`Common.php:73-106`). That handler overwrites `session['student']['student_id']` and `session['current_class']`, and returns:

```json
{"status":"1","error":"","message":"<success_message>"}
```

- Academic session switcher: `common/getSudentSessions` (sic; `Common.php:38-53`) plus `POST common/updateSession` with `popup_session=<session_id>` (`Common.php:124-155`). It re-resolves `current_class` for the selected session. Response: `{"status":1,"message":...,"redirect_url":...}`. Note that the returned `redirect_url` is `site/userlogin` for students and parents, and the JS decides what to do with it.

**Security:** `choose()`, `getStudentClass()` and `updateSession()` never check that the posted `student_session_id` belongs to the logged-in student or parent. See §9.1.

---

## 4. What students and parents see

The same controllers and views serve both roles. Role-specific branches are few:

| Where | Student | Parent |
|---|---|---|
| `User::dashboard` notices (`User.php:522-529`), `Notification::index` (`Notification.php:20-27`) | `notification_model->getNotificationForStudent(student_id)` | `getNotificationForParent(users.id)`: notices addressed to parents |
| `Content::getsharelist` (`Content.php:29-40`) | `sharecontent_model->getStudentsharelist(student_id, class, section)` | `getParentsharelist(users.id, class, section)` |
| `Teacher::index` (rating list) (`Teacher.php:37-50`) | ratings made by the student | ratings made by the parent login |
| Header (`header.php:124`, `352`) | label "Student" | label "Parent" |
| `choose.php` / `_studentSessionClasses.php` | the student's class/section rows | child name + class/section |
| `User::user_language` (`User.php:717-745`) | saves the language to the student | **bug:** `$id` is undefined for parents (only the `student` and `guest` branches set it), so `set_studentlang(null, …)` runs |

Everything else, including profile, fees, homework, exams, attendance, timetable and chat, is rendered for the **currently selected child**. A parent therefore uses chat, the homework submission form and the online exam form *as the child*. There is no separate parent identity in chat (`Chat.php` always uses `getMyID(student_id,'student')`).

### 4.1 Sidebar and header menu (`views/layout/student/header.php:391-560`)

Each item is shown only when both conditions hold:
- (a) the system module is enabled (`module_lib->hasActive(<module>)`), where applicable;
- (b) the student-panel permission is on for the current role (`studentmodule_lib->hasActive(<short_code>)`).

| Menu item | URL | system module (`permission_group`) | `permission_student.short_code` |
|---|---|---|---|
| Dashboard | `user/user/dashboard` | — | — |
| My Profile | `user/user/profile` | — | — |
| Fees | `user/user/getfees` | `fees_collection` | `fees` |
| Online Course | `user/studentcourse` | addon `online_course` | `online_course` (not seeded) |
| Zoom Live Classes | `user/conference` | addon `zoom_live_classes` | `live_classes` (not seeded) |
| Gmeet Live Classes | `user/gmeet` | addon `gmeet_live_classes` | `gmeet_live_classes` (not seeded) |
| Class Timetable | `user/timetable` | — | `class_timetable` |
| Lesson Plan | `user/syllabus` | `lesson_plan` | `lesson_plan` |
| Syllabus Status | `user/syllabus/status` | — | `syllabus_status` |
| Homework | `user/homework` | `homework` | `homework` |
| Online Exam | `user/onlineexam` | `online_examination` | `online_examination` |
| Apply Leave | `user/apply_leave` | — | `apply_leave` |
| Visitor Book | `user/visitors` | — | `visitor_book` |
| Download Center → Contents / Video Tutorial | `user/content/list`, `user/video_tutorial` | `download_center` | `download_center` |
| Attendance | `user/attendence` | `student_attendance` | `attendance` |
| CBSE Exam → Result / Schedule | `user/cbse/exam/result`, `user/cbse/exam/timetable` | addon `cbseexam` | `cbseexam` (not seeded) |
| Examinations → Schedule / Result | `user/examschedule`, `user/exam/examresult` | `examination` | `examinations` |
| Notice Board | `user/notification` | — | `notice_board` |
| Teachers Reviews | `user/teacher` | — | `teachers_rating` |
| Library → Books / Issued | `user/book`, `user/book/issue` | `library` | `library` |
| Transport Routes | `user/route` | `transport` | `transport_routes` |
| Hostel Rooms | `user/hostelroom` | `hostel` | `hostel_rooms` |

Header extras:
- Switch class (`multi_class`)
- Calendar/To-do (`calendar_to_do_list` → `user/calendar`)
- Chat (`chat` module + `chat` permission → `user/chat`)
- Language and currency pickers
- WhatsApp link (`student_panel_whatsapp*` settings, builds a `https://wa.me/` URL)
- Change password (`user/user/changepass`)

When the fee lock is active, the sidebar gets the class `disable-sidebar` and header links get `disable-link`.

The Zoom, Gmeet, Online Course, CBSE and Google Authenticator links target controllers that are **not in this code base** (commercial addons). They are hidden unless the addon's `permission_group` row exists. Because `Auth::addonchk()` is hard-wired to `return true;` (`libraries/Auth.php:888-890`), the addon licence check never blocks them. See [52](52-integrations-and-apis.md#live-classes-zoom--google-meet).

---

## 5. Student module permissions: `Studentmodule_lib`

`libraries/Studentmodule_lib.php` (class `StudentModule_lib`):

- `loadModule()` reads **all** rows of `permission_student` (`Module_model::get_userpermission()`, `models/Module_model.php:114-120`; the `$role` argument is ignored) and builds `short_code => bool`, taking the value from the column named after the session role (`student` or `parent`). For any other role (for example `guest`), every module is false.
- `hasActive($short_code)` returns that bool. An unknown short code raises an "undefined index" notice and returns false.

Seed data (`controllers/install/database.sql:2843-2863`), all enabled for both roles by default:
`fees, class_timetable (system), homework, download_center, attendance, examinations, notice_board, library, transport_routes, hostel_rooms, calendar_to_do_list, online_examination, teachers_rating, chat, multi_class (system), lesson_plan, syllabus_status, apply_leave, visitor_book, student_timeline`.

Admin UI: **System Settings → Module** (`controllers/admin/Module.php`).
- `changeStudentStatus()` (`Module.php:59-71`) updates `permission_student.<role> = status`, where `role` is taken straight from `POST role`. That makes it a column-name mass assignment: any column of `permission_student` can be written.
- `changeStatus()` toggles a whole system module and also sets both the `student` and `parent` flags for its `group_id` (`Module_model.php:38-40`).
- `changeParentStatus()` writes to table `permission_parent`, which does **not exist** in the schema. That is dead code.
- None of these three methods has an RBAC check beyond `Admin_Controller` login.

**Important:** these flags are **presentation only**. No controller in `controllers/user/` calls `studentmodule_lib->hasActive()` or `module_lib->hasActive()` (verified by grep). A student whose Library permission is off can still open `/user/book` directly.

---

## 6. Controller reference (`controllers/user/`)

All of these extend `Student_Controller`. "Scope" says which identity the data is filtered by:
- `SID` = `session.student.student_id`
- `SSID` = `current_class.student_session_id`
- `C/S` = `current_class.class_id/section_id`
- `UID` = `session.student.id` (the `users.id`)

Endpoints that return JSON reply with `application/json`-ish text (`echo json_encode`), usually `{status, error, message}`.

### `User.php` (1801 lines): profile, dashboard, fees, account

| Method | HTTP | Purpose / notes |
|---|---|---|
| `unauthorized` | GET | "no permission" page |
| `choose` | GET/POST `clschg` | child/enrolment picker (§3.2) |
| `dashboard` | GET | attendance % for the session year; library membership; homework with status; notices dated today or earlier; syllabus progress per subject; weekly timetable; visitors; teachers of the class (`User.php:485-612`) |
| `profile` | GET | full profile, fee summary, discounts, timeline, exam results, documents, attendance by month |
| `edit` | GET/POST | self-service profile edit. Fields are limited to `student_edit_fields`. **The `sch_settings.student_profile_edit` flag is only enforced in the view** (`views/user/profile.php:193`), not here. Photos are validated by `edit_handle_upload` (`getimagesize` + extension/MIME allowlist) |
| `fees` | GET | the "fee locked" landing page (only when `is_student_feature_lock`) |
| `getfees` | GET | fee statement with pay buttons (payment → gateway doc) |
| `getcollectfee` | POST `data` (JSON array) | renders the fee-collect modal (JSON `{view: html}`) |
| `geBalanceFee`, `getBalanceFee_`, `getStuFeetypeBalance`, `getStudentTransportFeetypeBalance`, `getNotAppliedDiscount`, `getAppliedDiscounts`, `getProcessingfees`, `printFeesByGroupArray`, `printFeesByName` | POST | fee helpers (AJAX) |
| `addstudentfee` / `check_deposit` | POST `amount`, `amount_discount`, `student_fees_master_id`, `fee_groups_feetype_id`, `transport_fees_id` | validation only: `{status:'success'|'fail'}` |
| `changepass` | GET/POST `current_pass,new_pass,confirm_pass` | plaintext compare/save (`user_model->checkOldPass/saveNewPass`). `guest` redirects to the addon |
| `changeusername` | GET/POST | username change with uniqueness check |
| `user_language/{lang_id}` | GET (AJAX) | sets the session language and persists it (parent bug, §4) |
| `change_currency` | POST `currency_id` | stores `users.currency_id` |
| `download/{student_id}/{doc_id}` | GET | downloads a student document. **No ownership check** |
| `timeline_download/{x}/{file}` | GET | downloads `uploads/student_timeline/<segment 4>` |
| `view/{id}` | GET | legacy. Loads *any* student by id but renders nothing |
| `create_doc` | POST `first_title`, `first_doc`, **`student_id`** | uploads a document into `uploads/student_documents/<student_id>/` **for the posted id** |
| `printpdfresume` | GET | mPDF resume (Resume module) |
| `printStudentDetails` | GET | mPDF profile print |

### Other controllers

| Controller | Methods (HTTP) | Scope / notes |
|---|---|---|
| `Apply_leave` | `index`; `get_details/{id}`; `add` (POST `apply_date,from_date,to_date,message,files`) → triggers `mailsms('student_apply_leave')`; `remove_leave/{id}`; `download/{id}` | list by SSID. `get_details`, `remove_leave` and `download` take any leave id: **IDOR** |
| `Attendence` | `index`, `getAttendence` (month JSON for calendar), `getdaysubattendence`, `getevents` | SSID. Subject-wise vs day-wise depends on `sch_settings.attendence_type` |
| `Book` | `index` (book list), `issue` (my issued books); **legacy `create`, `edit/{id}`, `delete/{id}`** | `delete` calls `book_model->remove()`, which deletes from `books` |
| `Calendar` | `index` (my to-dos), `getevents`, `addtodo`, `gettaskbyid/{id}`, `markcomplete/{id}`, `delete_event/{id}` | to-dos are `events` rows with `event_for = UID`. **`delete_event` deletes any `events` row by id**, including school public events (`Calendar.php:193-203` → `Calendar_model::deleteEvent`) |
| `Chat` | `index`, `myuser`, `getChatRecord`, `newMessage`, `chatUpdate`, `mychatnotification`, `searchuser`, `mynewuser`, `adduser` | AJAX polling chat (no websockets). Identity is `chat_users(student, SID)`. `getChatRecord` and `newMessage` trust the posted `chat_connection_id` / `chat_to_user`: you can **read or post into other people's conversations** |
| `Content` | `list`, `getsharelist` (datatable), `view/{share_id}`, `download_content/{upload_id}`; legacy `index`, `assignment`, `studymaterial`, `syllabus`, `other`, `download/...` | "Download Center" shares (`share_contents`). `view` and `download_content` do not check that the share targets the user |
| `Default.php` | — | declares `class Defaulta`, which does not match the file name, so it cannot be routed. Dead |
| `Exam` | `examresult` (my exam-group results), `examSearch`; **legacy `create`, `edit/{id}`, `delete/{id}`** (`exams` table) | the legacy methods render admin views and `delete` removes `exams` rows |
| `Examschedule` | `index`, `getexamscheduledetail` (POST `exam_id`), `printCard` (POST admit-card params, including `exam_group_class_batch_exam_student_id[]`) | `printCard` prints admit cards for **any posted exam-student ids**. Controlled by `sch_settings.download_admit_card` in the view |
| `Homework` | `index`, `homework_detail/{id}/{status}`, `upload_docs` (POST `homework_id`, `message`, `file`), `download/{id}`, `assigmnetDownload/{id}`, daily-assignment CRUD (`dailyassignment`, `createdailyassignment`, `editdailyassignment`, `updatedailyassignment`, `deletedailyassignment/{id}`, `dailyassigmnetdownload/{id}`) | submissions stored in `uploads/homework/assignment/`. Ids are not ownership-checked |
| `Hostel` | **legacy only:** `index`, `create`, `edit/{id}`, `delete/{id}` | `delete` → `hostel_model->remove()` deletes from `hostel` |
| `Hostelroom` | `index` (my hostel room); **legacy `create`, `edit/{id}`, `delete/{id}`** | `delete` deletes from `hostel_rooms` |
| `Mark` | legacy `index`, `marklist`, `view`, **`create`, `edit`, `delete/{id}`** | `delete` → `mark_model->remove()` targets `exam_results`, which is not in the current schema, so a DB error. Legacy |
| `Notification` | `index`, `updatestatus` (POST `notification_id`), `read` (POST `notice`), `download/{id}`, `notification` (POST `message_id` → modal HTML) | notice board. `download` and `notification` accept any id |
| `Offlinepayment` | `index` (bank-transfer proof upload), `getBankPayments`, `getlistbyuser`, `getpayment`, `download/{id}` | allowed while fee-locked. See the payments doc |
| `Onlineexam` | `index`, `getexamlist`, `getclosedexamlist`, `view/{id}`, `getExamForm`, `save` (POST), `downloadattachment/{doc}` | `save` trusts the posted `onlineexam_student_id` and question ids. For descriptive answers it saves attachments to `uploads/onlinexam_images/` with **no type validation, keeping the client's extension** (`Onlineexam.php:139-146`) |
| `Route` | `index` (my route/pickup), `getbusdetail` (POST `vehrouteid`) | |
| `Studentfee` | legacy: `index`, `pdf`, `search`, `feesearch`, `reportbyname`, `reportbyclass`, `view/{id}`, **`deleteFee`, `addfee/{id}`, `deleteTransportFee`, `delete/{id}`, `create`, `edit/{id}`, `add_Ajaxfee`, `add_AjaxTransportfee`**, `printFeesByName`, `searchpayment` | see §9.2 |
| `Subject` | `index`, `getSubjctByClassandSection`; **legacy `create`, `edit/{id}`, `delete/{id}`** (`subjects` table) | |
| `Syllabus` | `index` (weekly lesson plan), `get_weekdates`, `get_subject_syllabus`, `download/{id}`, `lacture_video_download/{id}`, `status`, `addmessage`, `getmessage`, `deletemessage` (POST `fourm_id`) | `deletemessage` deletes any forum message by id |
| `Teacher` | `index` (class teachers + rating), `rating` (POST `staff_id, comment, rate, user_id, role`), `getSubjctByClassandSection`, `getSubjectTeachers`; **legacy `assignTeacher`, `create`, `edit/{id}`, `delete/{id}`, `view/{id}`** | `rating` takes `user_id` and `role` from POST, so ratings can be spoofed. `delete` targets `teachers`, which is not in the current schema (DB error) |
| `Timeline` | `add`, `edit`, `getstudentsingletimeline`, `download/{id}`, `delete_timeline` (POST `id`) | `student_id` comes from POST, and ids are not ownership-checked. Visibility is governed by the `student_timeline` permission and setting |
| `Timetable` | `index`, `printclasstimetable` | C/S |
| `Video_tutorial` | `index`, `getPage/{page}` | C/S |
| `Visitors` | `index`, `download/{id}` | SSID; download by any id |

---

## 7. Views (`views/user/`)

| Folder / file | Used by |
|---|---|
| `choose.php` | `User::choose` (standalone page, no layout) |
| `dashboard.php` | dashboard. Loads placeholder images from `https://smart-school.in/ssappresource/images/addnewitem.svg` (vendor CDN) |
| `profile.php`, `edit.php`, `_edit_student_timeline.php`, `printpdfresume.php`, `change_password.php`, `change_username.php` | `User` |
| `student/` (`fees.php`, `getfees.php`, `getcollectfee.php`, `getProcessingfees.php`, `_getAppliedDiscounts.php`, `printFeesByGroupArray.php`), `fees/`, `getfees.php`, `invoice.php`, `paymentprocessing.php`, `paymentfailed.php` | fees |
| `gateway/<provider>/` | payment gateways (see [32](32-payment-gateways.md)) |
| `apply_leave/`, `attendence/`, `book/`, `chat/`, `content/`, `eventcalendar.php`, `exam_schedule/`, `examresult/`, `homework/`, `hostelroom/`, `mark/`, `notification/`, `offlinepayment/`, `onlineexam/`, `route/`, `subject/`, `syllabus/`, `teacher/`, `timetable/`, `video_tutorial/`, `visitor/` | the matching controllers |

Layout: `views/layout/student/header.php` (menu, switchers, WhatsApp) and `footer.php` (class-switch form, session modal, currency switcher JS). Shared partials: `views/partial/_session.php`, `views/partial/_studentSessionClasses.php`.

---

## 8. Settings that affect the portal (names only)

`sch_settings`:
- **Login and panel:** `student_panel_login`, `parent_panel_login`, `student_login` (JSON of extra username fields: `admission_no|mobile_number|email`), `parent_login` (JSON: `mobile_number|email`)
- **Profile and feature toggles:** `student_profile_edit`, `student_timeline`, `is_student_feature_lock`, `lock_grace_period`, `is_offline_fee_payment`, `low_attendance_limit`, `attendence_type`, `student_resume_download`, `download_admit_card`
- **WhatsApp:** `student_panel_whatsapp`, `student_panel_whatsapp_mobile`, `student_panel_whatsapp_from`, `student_panel_whatsapp_to`
- **Other:** `maintenance_mode`, `superadmin_restriction`, `user_login_page_background`

Other tables:
- `permission_student`: per-role menu flags
- `student_edit_fields`: which profile fields are editable
- `captcha` row `userlogin`

Admin screen: **System Settings → Student / Guardian Panel** (`controllers/Schsettings.php::studentguardianpanel`).

---

## 9. Security concerns and bugs

The pattern is consistent: **portal controllers trust ids from the URL or POST and scope nothing to the logged-in user, except the "list" pages that use `SID`/`SSID`.** Treat every `{id}` parameter below as an IDOR until it is fixed.

### 9.1 Identity switching without an ownership check (high)
- `POST /common/getStudentClass` with `clschg=<any student_session.id>` (`controllers/Common.php:73-106`) sets `session['student']['student_id']` and `current_class` to **any student in the school**. There is no role check and no parent→child check.
  - A logged-in student or parent can therefore view any other student's profile, fees, results, documents and so on.
  - `Common` extends `Public_Controller`, so no login is required. With no session, `getLoggedInUserData()` returns null and the handler still creates `session['student'] = ['student_id' => X]` plus `current_class`. That appears to pass `Auth::is_logged_in_user()` (it only checks that the key exists and that `current_class` is set). This is **likely an unauthenticated read path into the portal**, possibly accompanied by PHP notices from the missing `language`/`role` keys. It has not been runtime-verified. Treat it as critical until disproven.
- `User::choose()` POST (`User.php:89-101`) has the same flaw and also writes `default_login=1` on the victim's enrolment row.
- `Common::updateSession()` re-resolves the class for the *current* `student_id`, so it is not an escalation by itself.

### 9.2 Legacy admin write endpoints reachable by students and parents (high)
These controllers are copies of old admin controllers. They extend `Student_Controller` with no permission checks, and they are reachable with a simple GET/POST:

| URL | Effect |
|---|---|
| `GET /user/exam/delete/{id}` (`Exam.php:76`) | deletes `exams` row |
| `GET /user/hostel/delete/{id}` (`Hostel.php:84`) | deletes `hostel` row |
| `GET /user/hostelroom/delete/{id}` (`Hostelroom.php:105`) | deletes `hostel_rooms` row |
| `GET /user/subject/delete/{id}` (`Subject.php:39`) | deletes `subjects` row |
| `GET /user/book/delete/{id}` (`Book.php:90`) | deletes `books` row |
| `POST /user/book/create`, `/user/book/edit/{id}`, `/user/subject/create`, `/user/hostel/create|edit`, `/user/hostelroom/create|edit`, `/user/exam/create|edit` | insert/update master data |
| `POST /user/teacher/assignTeacher` (`Teacher.php:77`) | writes and **batch-deletes** `teacher_subjects` |
| `POST /user/studentfee/add_Ajaxfee` (`Studentfee.php:251`) | inserts into `student_fees`, then fatals on the undefined `smsgateway->StudentAddFeesMSG()` (the row is already written) |
| `POST /user/studentfee/deleteFee`, `GET /user/studentfee/delete/{id}` | calls `Studentfee_model::remove($id)`, which requires 2 args, so an `ArgumentCountError` on PHP ≥ 7.1. On older PHP this would delete `student_fees_deposite` rows |
| `GET /user/teacher/delete/{id}`, `/user/mark/delete/{id}` | target tables `teachers` / `exam_results`, which are absent from the current schema (SQL error) |
| `POST /user/calendar/delete_event/{id}` | deletes **any** calendar event |
| `POST /user/syllabus/deletemessage` | deletes any lesson-plan comment |

Recommendation: delete the legacy methods (or the whole legacy controllers `Hostel`, `Subject`, `Mark`, `Studentfee`, `Exam` CRUD, `Book` CRUD, `Teacher` CRUD), and scope `delete_event` to `event_for = UID`.

### 9.3 Other IDORs (medium)
- Reads or downloads by id with no ownership check:
  - `user/user/download/{sid}/{doc}`
  - `user/apply_leave/get_details|download|remove_leave/{id}`
  - `user/notification/download/{id}`
  - `user/visitors/download/{id}`
  - `user/timeline/download/{id}`
  - `user/content/view|download_content/{id}`
  - `user/homework/*download*/{id}`
  - `user/examschedule/printCard`
- Writes with the target taken from POST:
  - `user/user/create_doc` (`student_id` from POST)
  - `user/timeline/add|edit|delete_timeline`
  - `user/teacher/rating` (`user_id`/`role` from POST)
  - `user/onlineexam/save` (`onlineexam_student_id` from POST)
  - chat `getChatRecord` / `newMessage`

### 9.4 File uploads
- `Onlineexam::save` stores descriptive-answer attachments under `uploads/onlinexam_images/<time><uniqid>.<client extension>` with **no validation** (`Onlineexam.php:139-146`).
- `Media_storage::fileupload` keeps the original file name after a `!` (`time-uniqid!name.ext`). Its callers validate against the `filetypes` table, which mixes the client-sent MIME with finfo depending on the caller.
- There is **no `.htaccess` in `uploads/`** disabling script execution. The only `.htaccess` is the root rewrite rule. Serving `uploads/` with PHP execution enabled would turn any extension bypass into RCE. Add a deny-exec rule.

### 9.5 Other
- CSRF protection is off globally (`config/config.php:444`), and portal writes are not token-protected.
- `cookie_httponly = FALSE` and `cookie_secure = FALSE` (`config.php:399-400`). Sessions are file-based in `sys_get_temp_dir()`.
- Passwords are plaintext in `users.password` (§2.1).
- `Auth::is_logged_in_user()` ignores its `$role` argument (§2.3).
- `Studentmodule_lib` permissions are UI-only (§5).
- `user_language` is broken for parents (§4).
