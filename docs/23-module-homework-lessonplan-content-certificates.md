# 23 — Homework, Lesson Plan & Syllabus, Download Center, Video Tutorials, Certificates, ID Cards, Admit Cards, Student CV, Alumni

> Scope: homework and student "daily assignments" (creation, submission, evaluation, reports), lesson plan (lessons, topics, per-period syllabus plans, completion status, comments, copying from old sessions), Download Center (content types, upload, sharing by group/class/individual/public link), video tutorials, student certificates and ID cards (templates and placeholders), admit cards (pointer to [22](22-module-examinations.md#8-admit-cards-and-marksheets)), Student CV / resume builder, and Alumni (records, events, alumni report).
>
> Paths are relative to `application/`. Line numbers refer to the shipped code. Behaviour inferred but not traced end-to-end is marked **(unverified)**.

---

## 1. Homework

### 1.1 Data model

| Table | Purpose |
|---|---|
| `homework` | `class_id`, `section_id`, `session_id`, `subject_group_subject_id`, `staff_id`, `homework_date`, `submit_date`, `marks` (max marks, optional), `description` (HTML), `document`, `evaluation_date`, `evaluated_by`, `created_by`. |
| `submit_assignment` | Student submission: `homework_id`, `student_id`, `message`, `docs` (file in `uploads/homework/assignment/`). One row per student (upsert). |
| `homework_evaluation` | Staff evaluation per student: `homework_id`, `student_id`, `student_session_id`, `marks`, `note`, `status` (`completed`). |
| `daily_assignment` | Student-initiated "daily assignment": `student_session_id`, `subject_group_subject_id`, `title`, `description`, `attachment`, `remark`, `evaluated_by`, `evaluation_date`. |

### 1.2 Menus and permissions

| Menu | URL | Controller::method | Permission |
|---|---|---|---|
| Homework → Add Homework | `homework` | `controllers/Homework.php::index`, `dthomeworklist`, `closehomeworklist`, `create`, `getRecord`, `edit`, `delete`, `evaluation/{id}`, `add_evaluation` | `homework`, `homework_evaluation` |
| Homework → Daily Assignment | `homework/dailyassignment` | `dailyassignment`, `searchdailyassignment`, `getdailyassignmentdetails`, `submitassignmentremark` | `daily_assignment` |
| Reports → Homework | `homework/homeworkordailyassignmentreport` → `homeworkreport`, `evaluation_report`, `dailyassignmentreport` | | `homework`, `homehork_evaluation_report` (sic — the typo is in the seed data too, `controllers/install/database.sql:2660`), `daily_assignment` |
| Student/parent portal | `user/homework` | `controllers/user/Homework.php::index`, `upload_docs`, `homework_detail`, `dailyassignment`, `createdailyassignment`, `updatedailyassignment`, `deletedailyassignment` | student login |

### 1.3 Business rules

* **Create** (`Homework::create`, `controllers/Homework.php:289-397`): class, section, subject group, subject, homework date, submission date, description required; attachment via `handle_upload` (file-type settings). `marks` optional. `create` is also used for edits when `record_id > 0` (still checks only `can_add`). **Not validated:** `submit_date >= homework_date`.
* Lists split into open and closed homework by submission date (`dthomeworklist` / `closehomeworklist`).
* **Student submission** (`user/Homework::upload_docs`, `controllers/user/Homework.php:59-91`): message required, file optional (required if `check_assignment` says so). Re-submitting overwrites (`Homework_model::upload_docs`, `models/Homework_model.php:398-410`). **No due-date enforcement** and submissions are still accepted after evaluation.
* **Evaluation** (`add_evaluation`, `:612-700`): evaluation date and ≥1 student required; each student's marks must be ≤ homework marks (`check_valid_marks`). Evaluated students get a `homework_evaluation` row with `status = completed`; the homework's `evaluation_date`/`evaluated_by` are updated.
* **Daily assignments** are created by students for a subject (`createdailyassignment`, attachment validated by `assignment_handle_upload`); staff add an evaluation date and remark (`Homework::submitassignmentremark`, `:977-1001`).
* Reports: homework report (per class/subject: counts of submitted/evaluated, `count_percentage`), evaluation report, daily assignment report.

### 1.4 Notifications

| Event | Trigger | Notes |
|---|---|---|
| `homework` | new homework only (`record_id == 0`, `:378-390`) | to all students of the class-section (student/guardian per notification setting), `libraries/Mailsmsconf.php:710+` |
| `homework_evaluation` | every `add_evaluation` save (`:684-694`) | re-sent on each evaluation save |

---

## 2. Lesson Plan and Syllabus

### 2.1 Data model

```
lesson  (id, session_id, subject_group_subject_id, subject_group_class_sections_id, name)
  └─ topic (id, session_id, lesson_id, name, status 0|1, complete_date)
       └─ subject_syllabus (id, topic_id, session_id, created_by, created_for (staff),
                            date, time_from, time_to, sub_topic, teaching_method,
                            general_objectives, previous_knowledge, comprehensive_questions,
                            presentation, attachment, lacture_youtube_url, lacture_video, status)
            └─ lesson_plan_forum (subject_syllabus_id, type staff|student, staff_id, student_id,
                                  message, created_date)       ← comment thread
```

### 2.2 Menus and permissions

| Menu (Lesson Plan) | URL | Controller::method | Permission |
|---|---|---|---|
| Copy Old Lessons | `admin/lessonplan/copylesson` | `Lessonplan::copylesson`, `saveCopyLesson` | `copy_old_lesson` |
| Manage Lesson Plan | `admin/syllabus` | `Syllabus::index`, `get_weekdates`, `get_subject_syllabus`, `add_syllabus`, `delete_subject_syllabus` | `manage_lesson_plan` |
| Manage Syllabus Status | `admin/syllabus/status` | `Syllabus::status`; `Lessonplan::changeTopicStatus`, `topic_completedate` | `manage_syllabus_status` |
| Lesson | `admin/lessonplan/lesson` | `Lessonplan::lesson`, `createlesson`, `editlesson`, `updatelesson`, `deletelesson`, `deletelessonbulk` | `lesson` |
| Topic | `admin/lessonplan/topic` | `Lessonplan::topic`, `createtopic`, `edittopic`, `updatetopic`, `deletetopicbulk` | `topic` |
| Comments | (inside a plan) | `Syllabus::addmessage`, `getmessage`, `deletemessage` | `lesson_plan_comments` (view only) |
| Reports → Lesson Plan | `report/lesson_plan`, `report/teachersyllabusstatus` | `controllers/Report.php:939-1138` | `syllabus_status_report`, `teacher_syllabus_status_report` |

`Lessonplan::index` checks `manage_syllabus_status` rather than a lesson-plan permission (`controllers/admin/Lessonplan.php:22`).

### 2.3 Business rules

* Lessons are created per class-section + subject group + subject for the current session; multiple lesson names can be added at once. Topics belong to a lesson.
* **Lesson plan** (`Syllabus::index` → week view per teacher, `add_syllabus`, `controllers/admin/Syllabus.php:133-189`): lesson, topic, date, time from/to required; attachment and lecture video uploads (`uploads/syllabus_attachment/`, `…/lacture_video/`), optional YouTube URL. Rich-text fields (`presentation`, `sub_topic`, `teaching_method`, etc.) are read directly from `$_POST` **without XSS filtering** and displayed to students/parents.
* **Syllabus status**: a topic is complete when `status = 1` with a `complete_date` (`topic_completedate`, `Lessonplan.php:695-719`); switching back sets status 0 and `complete_date = 0000-00-00` (`changeTopicStatus`, `:682-693`). `changeTopicStatus` and `topic_completedate` have no RBAC check.
* **Completion %** (Report, `controllers/Report.php` ~`:972-990`): per subject, `complete% = completed topics / total topics × 100`, rounded; also a per-lesson topic list with completion dates.
* **Copy old lessons** (`saveCopyLesson`, `:267-333`): select topics from a previous session and a target class/section/subject group/subject; lessons and topics are duplicated into the current session (`add_copy_lesson`); per-period plans are not copied **(unverified)**.
* Students/parents see the plan and topic status in the portal (`controllers/user/Syllabus.php`) and can comment (forum `type = student`).

No notifications are sent by this module.

---

## 3. Download Center (content sharing)

### 3.1 Data model

| Table | Purpose |
|---|---|
| `content_types` | Admin-defined categories (e.g. Assignment, Syllabus, Study Material). |
| `upload_contents` | Uploaded files (`uploads/school_content/material/media/` + 100×100 thumb) or video URLs (`vid_url`, `vid_title`), with `content_type_id`, `upload_by`. |
| `share_contents` | A share: `title`, `send_to` (`group` / `individual` / `class` / `public`), `share_date`, `valid_upto`, `description`, `created_by`. |
| `share_content_for` | Audience rows: `group_id` (`student`, `parent`, or a staff role id), `student_id`, `user_parent_id`, `staff_id`, `class_section_id`. |
| `share_upload_contents` | Which uploads belong to a share. |
| `contents`, `content_for` | Legacy tables from the older Download Center (still in the schema). |

### 3.2 Menus

| Menu | URL | Controller | Permission |
|---|---|---|---|
| Upload/Share Content | `admin/content/upload` | `admin/Content.php::upload`, `ajaxupload`, `getuploaddata`, `share`, `generate_url`, `delete`, `delete_array` | `upload_content` |
| Content Share List | `admin/content/list` | `getsharelist`, `getsharedcontents`, `delete_content` | `content_share_list` |
| Content Type | `admin/contenttype` | `admin/Contenttype.php` | `content_type` |
| Video Tutorial | `admin/video_tutorial` | §4 | `video_tutorial` |
| Portal | `user/content` | `controllers/user/Content.php` | student/parent |

### 3.3 Rules

* Upload (`ajaxupload`, `controllers/admin/Content.php:177-315`): content type required; either a file (validated against the file-type settings by `handle_upload_file`) or a URL.
* Share (`share`, `:354-487`): title, share date, recipients and ≥1 content required. Recipients:
  * **group** → one row per selected group (`student`, `parent`, staff roles);
  * **individual** → students, parents, staff, or "student + guardian" (creates two rows);
  * **class** → one row per class-section.
* Visibility for students/parents: `Sharecontent_model::getStudentsharelist` / parent variant (`models/Sharecontent_model.php:201-220`) — any share targeting the group `student`/`parent`, the student/parent individually, or their class-section. Staff see shares they created or that target their role/their id and are still valid (`:184`).
* **Public link** (`generate_url`, `:489-531`): creates a share with `send_to = public` and returns `site/share/<token>`, where the token is `Enc_lib::encrypt(share_id)` (AES-256-CBC with a static key and static IV hard-coded in `libraries/Enc_lib.php`). `Site::share` (`controllers/Site.php:304-311`) decrypts the token and shows **any** share id — it does not check `send_to = public`; the view only checks `share_date ≤ today ≤ valid_upto` (`views/share.php:62`). Because the key is identical in every installation that has not changed it, tokens for non-public shares can be forged **(security observation)**.
* The student/parent share-list SQL concatenates ids directly into the query (`:203`, `:214`).

No notifications are sent when content is shared.

---

## 4. Video tutorials (`admin/Video_tutorial.php`)

* Tables: `video_tutorial` (`title`, `vid_title`, `video_link`, `description`, thumbnail paths, `created_by`) and `video_tutorial_class_sections`.
* Add (`add`, `:30-122`): class, ≥1 section, title and video link required. The link is resolved through YouTube oEmbed (`https://www.youtube.com/oembed?url=…`) and the thumbnail is downloaded to `uploads/video_tutorial/youtube_video/` (300×200 thumb) — effectively **YouTube-only**; other hosts fail oEmbed **(unverified error message)**.
* Students see tutorials of their class-section (`controllers/user/Video_tutorial.php`). Edit/delete are permission-checked (`video_tutorial` can_edit / can_delete).

---

## 5. Student certificates

### 5.1 Templates (`admin/Certificate.php`, table `certificates`)

Menu Certificate → Student Certificate (`admin/certificate`, perm `student_certificate`). Fields: name, body text (`certificate_text`), left/center/right header and footer, background image (`uploads/certificate/`), header/content/footer vertical offsets and content width (px), optional student photo with its offset. `created_for = 2` marks student certificates.

### 5.2 Generation (`admin/Generatecertificate.php`)

Menu Certificate → Generate Certificate (`admin/generatecertificate`, perm `generate_certificate`): choose class/section and template, tick students, `generatemultiple` (`:90-120`) loads `Student_model::getStudentsByArray` and renders `views/admin/certificate/printcertificate.php` for browser printing (no PDF, no stored certificate number or register).

### 5.3 Placeholders

Substitution (`views/admin/certificate/printcertificate.php:29-50`) replaces `[column]` with every column returned by `getStudentsByArray` (`models/Student_model.php:1594-1625`), after four aliases:

| Placeholder | Source |
|---|---|
| `[name]` | full name (built in the controller with the middle/last-name settings) |
| `[present_address]` → `[current_address]`, `[guardian]` → `[guardian_name]`, `[phone]` → `[mobileno]` | aliases |
| `[dob]`, `[admission_date]`, `[created_at]` | formatted with the school date format |
| `[admission_no]`, `[roll_no]`, `[class]`, `[section]`, `[gender]`, `[religion]`, `[cast]`, `[category]`, `[email]`, `[father_name]`, `[mother_name]`, `[blood_group]`, `[permanent_address]`, `[state]`, `[city]`, `[pincode]`, `[guardian_relation]`, `[guardian_phone]`, `[guardian_address]`, `[adhar_no]`, `[samagra_id]`, `[bank_account_no]`, `[bank_name]`, `[ifsc_code]`, `[rte]`, `[house_name]`, `[username]` … | direct columns |
| `[<custom field name>]` | each student custom field, keyed by its display name |

The editor advertises only a subset: `[name] [dob] [present_address] [guardian] [created_at] [admission_no] [roll_no] [class] [section] [gender] [admission_date] [category] [cast] [father_name] [mother_name] [religion] [email] [phone]` (`views/admin/certificate/createcertificate.php`).

Quirks:

* Empty values are **not** replaced (`$std_value ? str_replace(...) : ...`), so a blank field leaves the literal `[placeholder]` on the printed certificate.
* The query also returns `user_tbl_password`, so a template containing `[user_tbl_password]` would print the student's plain-text password.
* The single-student routes `Generatecertificate::generate` and `Generateidcard::generate` call `student_model->searchByClassStudent()`, which does not exist in any model → fatal error (legacy, not linked from the UI **(unverified)**).

---

## 6. Student ID cards

* Templates: `admin/Studentidcard.php` (perm `student_id_card`), table `id_card`: title, school name/address, background, logo, signature, header colour, vertical layout flag, and toggles `enable_admission_no`, `enable_student_name`, `enable_class`, `enable_fathers_name`, `enable_mothers_name`, `enable_address`, `enable_phone`, `enable_dob`, `enable_blood_group`, `enable_student_barcode`, `enable_student_rollno`, `enable_student_house_name`.
* Generation: `admin/generateidcard/search` (perm `generate_id_card`) → `generatemultiple` (`controllers/admin/Generateidcard.php:77-104`) renders `views/admin/certificate/generatemultiple.php`. For each student it (re)generates a Code128 barcode and a QR code of the **admission number** (`libraries/Customlib.php:2061-2084`) and prints the one selected by `sch_settings.scan_code_type` (`barcode` / `qrcode`). The same images are regenerated on every admission/edit.
* Staff ID cards (`admin/Staffidcard.php`, `admin/Generatestaffidcard.php`) follow the same pattern — see [40](40-module-human-resource.md).

## 7. Admit cards

Designed at `admin/admitcard` and printed from `admin/examresult/admitcard`; full description in [22-module-examinations.md §8](22-module-examinations.md#8-admit-cards-and-marksheets). Students may download their admit card from the portal when enabled (`Admitcard::save_active_status` → `sch_settings.download_admit_card`).

---

## 8. Student CV / Resume (`admin/Resume.php`)

* Sidebar menu "Student CV" (`sidebar_menus` id 37) is seeded **inactive** (`is_active = 0`); enable it from System Settings → Sidebar Menu. Sub-menus: Build CV `admin/resume/index` (perm `build_cv`), Download CV `admin/resume/download` (perm `download_cv`).
* Tables: `student_work_experience`, `student_educational_details`, `student_skills_detail`, `student_refrence` (sic), plus `resume_settings_fields` / `resume_additional_fields_settings` (which profile sections/fields appear on the CV).
* Features: search students by class/section; per-student editor (`student_resume_details/{id}`) with repeatable work-experience, education, skills and reference rows (`add_work`, `add_education`, `add_skill`, `add_referensh`, `add_other_details`); field settings (`resume_setting`, `changeresumefieldsetting`, `change_additional_fields_status`); PDF via mPDF (`printpdfresume`).
* `enable_download_setting` toggles `sch_settings.student_resume_download`, allowing students to download their own CV from the portal (`controllers/user/User.php::printpdfresume`, `:1689+`).
* **No `hasPrivilege` call exists anywhere in `admin/Resume.php`** — every method (including writes) relies on the menu being hidden.

---

## 9. Alumni (`admin/Alumni.php`)

### 9.1 How a student becomes an alumnus

Only through promotion with "Leave" (`Stdtransfer::promote` sets `student_session.is_alumni = 1` for the current session and `is_leave = 1`, see [20 §7](20-module-students-admissions.md#7-promotion--session-transfer-adminstdtransferphp)). There is no direct "mark as alumni" button.

### 9.2 Features

| Menu | URL | Method | Permission | Notes |
|---|---|---|---|---|
| Manage Alumni | `admin/alumni/alumnilist` | `alumnilist`, `get_alumnidetails`, `add`, `deletestudent` | `manage_alumni` | Search by pass-out session + class (+section) or by admission no (`Student_model::search_alumniStudent`, filter `student_session.is_alumni = 1` and `students.is_active = 'yes'`). `add` stores current email, **phone (required)**, occupation, address and photo in `alumni_students` (upsert per student). |
| Events | `admin/alumni/events` | `events`, `add_event`, `get_event`, `delete_event`, `getevent` | `events` | `alumni_events`: title, `event_for` (`all` or a class/section/session), from/to dates, note, photo, `is_active`, `show_onwebsite`, notification message. |
| Reports → Alumni | `report/alumnireport` | `controllers/Report.php:1140-1208` | `alumni_report` | list with alumni contact details and custom fields |

### 9.3 Notifications

When saving an event with "email" and/or "SMS" ticked, `add_event` sends the message to the **alumni contact details** (`alumni_students.current_email` / `current_phone`) — for `event_for = all` to every alumni record, otherwise to alumni of the chosen class/section/session (`Alumni_model::alumniMail`). Sending goes through `Mailsmsconf::mailsmsalumnistudent` (`libraries/Mailsmsconf.php:380-388`), which bypasses the notification-setting table; the SMS template id is entered on the form. Students who never had their alumni details saved receive nothing.

Quirks: `show_onwebsite` is stored but no reader of `alumni_events` was found outside `Alumni_model` in this source tree, so the website display is **not implemented / unverified**. `add`, `add_event`, `delete_event` and `deletestudent` have no RBAC checks.

---

## 10. Quirks and risks (summary)

| # | Observation | Where |
|---|---|---|
| 1 | Homework submission accepted after due date and after evaluation; resubmission overwrites. | `controllers/user/Homework.php:59-91` |
| 2 | Lesson-plan rich-text fields stored from raw `$_POST` (stored XSS towards students/parents). | `controllers/admin/Syllabus.php:156-171` |
| 3 | Public share links use a static AES key/IV and do not check `send_to = public`. | `libraries/Enc_lib.php`, `controllers/Site.php:304-311` |
| 4 | Certificate placeholders expose any selected column (including the plain-text password) and leave blanks as literal `[tags]`. | `views/admin/certificate/printcertificate.php:29-50` |
| 5 | Single-student certificate/ID-card generate routes call a non-existent model method. | `controllers/admin/Generatecertificate.php:84`, `Generateidcard.php:71` |
| 6 | Student CV controller has no RBAC checks; menu inactive by default. | `controllers/admin/Resume.php` |
| 7 | Alumni notifications bypass notification settings and depend on manually entered alumni contacts. | `controllers/admin/Alumni.php:206-354` |
| 8 | Homework evaluation notification re-sent on every save; `create()` used for edits with only `can_add`. | `controllers/Homework.php:289-397,684-694` |
