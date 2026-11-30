# 22 — Examinations (offline and online)

> Scope: the exam-group based offline examination system (exam groups, exams, subjects/schedule, student assignment, marks entry and CSV import, teacher remarks, publishing, result screens, ranking, consolidated results with weightage, marksheets, admit cards, grades and mark divisions), the five **exam types** from `config/app-config.php` and exactly how each one computes results, the public result lookup, and the **Online Examination** module (question bank, question types, exams, attempts, evaluation, scoring, ranking).
>
> Paths are relative to `application/`. Line numbers refer to the shipped code. Behaviour inferred but not traced end-to-end is marked **(unverified)**.

---

## 1. Two generations of exam code

| Generation | Status | Controllers | Tables |
|---|---|---|---|
| Legacy "exam / exam schedule / marks" | Not in the menu; partly broken (`exam_results` table is **absent** from `controllers/install/database.sql`). | `admin/Exam.php`, `admin/Examschedule.php`, `admin/Mark.php` | `exams`, `exam_schedules`, (`exam_results` missing) |
| **Current "exam group"** | Live | `admin/Examgroup.php`, `admin/Exam_schedule.php`, `admin/Examresult.php`, `admin/Grade.php`, `admin/Marksdivision.php`, `admin/Admitcard.php`, `admin/Marksheet.php` | below |

The rest of this document covers the current generation unless stated otherwise.

## 2. Data model (offline exams)

```
exam_groups (id, name, exam_type, description, is_active)             ← exam_type fixes the grading scheme
  └─ exam_group_class_batch_exams (id, exam_group_id, exam, session_id, passing_percentage,
  │                                use_exam_roll_no, is_publish, is_rank_generated, is_active)
  │     ├─ exam_group_class_batch_exam_subjects (id, exam_group_class_batch_exams_id, subject_id,
  │     │        date_from, time_from, duration, room_no, max_marks, min_marks, credit_hours)
  │     ├─ exam_group_class_batch_exam_students (id, exam_group_class_batch_exam_id, student_id,
  │     │        student_session_id, roll_no (exam roll no), teacher_remark, rank)
  │     └─ exam_group_exam_results (id, exam_group_class_batch_exam_student_id,
  │              exam_group_class_batch_exam_subject_id, attendence present|absent, get_marks, note)
  └─ exam_group_exam_connections (exam_group_id, exam_group_class_batch_exams_id, exam_weightage)

grades (id, exam_type, name, point, mark_from, mark_upto, description)
mark_divisions (id, name, percentage_from, percentage_to)
template_admitcards (heading, title, logos, exam_name, school_name, exam_center, sign,
                     background_img, is_name, is_father_name, … is_photo, is_class, is_section, content_footer)
template_marksheets (header_image, heading, title, logos, exam_name, school_name, exam_center,
                     left/middle/right_sign, exam_session, is_* flags incl. is_division, is_rank,
                     is_customfield, is_teacher_remark, content, content_footer, date)
```

All exam tables cascade from `exam_groups` and from `student_session`/`students` (see FKs at `controllers/install/database.sql:8029-8068`). Uniqueness of a result per (student, subject) is enforced in PHP only (`Examgroupstudent_model::add_result`, `models/Examgroupstudent_model.php:87-122`).

## 3. Menus, URLs and permissions

| Menu (Examinations) | URL | Controller::method | Permission |
|---|---|---|---|
| Exam Group | `admin/examgroup` → `addexam/{group_id}` | `Examgroup::index`, `addexam`, `ajaxaddexam`, `addexamsubject`, `examstudent`/`entrystudents`, `subjectstudent`/`entrymarks`, `uploadfile`, `exportformat`, `saveexamremark`, `ajaxConnectForm`, `deleteExam` | `exam_group`, `exam` (+ `exam_subject`, `exam_marks`, `exam_publish`, `link_exam`, `exam_assign_view_student`, `marks_import` used for buttons) |
| Exam Schedule | `admin/exam_schedule` | `Exam_schedule::index` | controller `exam_schedule`; **menu row uses `student_attendance`** (`controllers/install/database.sql`, sub-menu id 37) |
| Exam Result | `admin/examresult` | `Examresult::index`, `examrank`, `updaterank` | `exam_result` |
| Design Admit Card | `admin/admitcard` | `Admitcard::index`, `edit`, `delete`, `view`, `save_active_status` | `design_admit_card` |
| Print Admit Card | `admin/examresult/admitcard` | `Examresult::admitcard`, `printCard` | `print_admit_card` |
| Design Marksheet | `admin/marksheet` | `Marksheet::index`, `edit`, … | `design_marksheet` |
| Print Marksheet | `admin/examresult/marksheet` | `Examresult::marksheet`, `printmarksheet`, `pdftmarksheet` | `print_marksheet` |
| Marks Grade | `admin/grade` | `Grade.php` | `marks_grade` |
| Marks Division | `admin/marksdivision` | `Marksdivision.php` | `marks_division` |
| Reports → Examinations → Rank Report | `admin/examresult/rankreport` | `Examresult::rankreport` | `rank_report` |
| Public website → Exam Result | `examresult` → `welcome/examresult` | `Welcome::examresult`, `getstudentexam` | none (public; `sch_settings.exam_result` toggles the page) |

Many AJAX endpoints (`ajaxaddexam`, `addexamsubject`, `entrymarks`, `entrystudents`, `saveexamremark`, `updaterank`, `ajaxConnectForm`) perform **no server-side RBAC check**; only the page/buttons are gated.

## 4. Workflow

```mermaid
flowchart TD
  G[Create exam group<br/>name + exam_type] --> E[Add exam to group<br/>session, passing %, publish flags]
  E --> S[Exam subjects = schedule<br/>date, time, duration, room, max/min, credit hrs]
  E --> A[Assign students<br/>by class-section-session]
  S --> M[Marks entry per subject<br/>or CSV import]
  A --> M
  M --> R[Teacher remarks]
  M --> P[Publish exam → notification]
  M --> K[Generate rank]
  E --> C[Link exams in group<br/>with weightage = 100%]
  P --> O[Result screen / marksheet / portal / public lookup]
  K --> O
  C --> O
```

### 4.1 Exam group and exam

* `Examgroup::index` (`controllers/admin/Examgroup.php:114-149`): name + `exam_type` required. Types come from `config/app-config.php:11-17`.
* `ajaxaddexam` (`:410-486`): exam name + session required; `passing_percentage` required only for `average_passing` groups. Flags `is_active`, `is_publish`, `use_exam_roll_no`.
* **Publishing** sends `exam_result` (§9). The code reads `getExamByID($exam_id)` **before** checking whether this was an insert (`:470-476`); for a new exam `$exam_id` is 0, so the notification is built from an empty exam and an empty student list — publishing only notifies when an existing exam is edited. Every subsequent save with "publish" ticked re-sends the notification.

### 4.2 Exam subjects / schedule (`addexamsubject`, `:608-713`)

Per row: subject, date, start time, duration, credit hours, room, max marks, min marks — all required; max and min must be > 0; the same subject cannot appear twice. **Not validated:** `min_marks <= max_marks`, clashes with other exams. Rows removed in the UI are deleted (`Examsubject_model::add(..., $not_be_del, ...)`). `admin/exam_schedule` is a read-only view of these rows; students see it in the portal (`controllers/user/Examschedule.php`) and on admit cards.

### 4.3 Assigning students (`examstudent`, `entrystudents`, `:382-408`, `:931-967`)

Students are chosen from a class-section-session and stored in `exam_group_class_batch_exam_students` (`Examstudent_model::add_student`), with an optional exam roll number (`use_exam_roll_no` decides whether exam roll no or class roll no is printed). The older `Examgroup::assign/{id}` + `addstudent` pair (`:715-787`; `assign` checks the unrelated `fees_group_assign` permission) writes `exam_group_students` and sets `student_session_id = student_id` — legacy path, avoid.

### 4.4 Marks entry (`subjectstudent`, `entrymarks`, `:331-380`, `:496-535`)

* The teacher selects class/section/session/subject; `Examgroupstudent_model::examGroupSubjectResult` returns students with existing marks.
* A teacher (role id 2) under the class-teacher restriction can open the form only if class teacher or scheduled to teach that subject in the timetable (`Subjecttimetable_model::canAddExamMarks`, `models/Subjecttimetable_model.php:217-231`). `entrymarks` itself does not re-check.
* Each row: attendance (`present`/`absent`, default present), marks, note → `add_result` upsert.
* **No server-side check** that marks are ≤ max marks or ≥ 0 (client-side only **(unverified)**).
* CSV import (`uploadfile`, `:31-74`): sample `backend/import/import_marks_sample_file.csv`; columns `admission_no, attendance, marks, note`; rows with any of the first three empty are skipped; marks formatted to 2 decimals. The parsed rows are returned to the browser, which fills the grid; the user then saves normally.

### 4.5 Teacher remarks and connecting exams

* `saveexamremark` (`:969-985`) stores `teacher_remark` per exam student (printed when the marksheet template has `is_teacher_remark`).
* `ajaxConnectForm` (`:789-886`) links ≥ 2 exams of the group into a consolidated result. Rules: weightages must add up to exactly **100**; every linked exam must have subjects and **the same subject set** (`compare_multi_Arrays`). "Reset" deletes the connection.

---

## 5. Grades and divisions — lookup rules

### 5.1 Grades (`admin/Grade.php`)

A grade belongs to one exam type (`grades.exam_type`). Field naming is inverted relative to its meaning: the form labels `mark_from` as **"Percent Upto"** and `mark_upto` as **"Percent From"** (`controllers/admin/Grade.php:36-37`, `views/admin/grade/creategrade.php:50-58`). All lookups use:

```php
// views/admin/examresult/index.php:364-374 (same code in marksheets, portal and public themes)
if ($grade->mark_from >= $percentage && $grade->mark_upto <= $percentage) return $grade->name;
```

So a grade matches when `lower (mark_upto) ≤ % ≤ upper (mark_from)`, **both inclusive**, scanning grades in id order (`models/Grade_model.php:64-71`). Consequences:

* Overlapping boundaries (e.g. A = 80–100, B = 60–80): exactly 80 % gets whichever grade has the lower id.
* Gaps (e.g. A = 80–100, B = 60–79) leave fractional values (79.5 %) ungraded: name `-`, grade point `0`.
* Grade **point** (`grades.point`) is used only by GPA.

### 5.2 Mark divisions (`admin/Marksdivision.php`)

Used only on marksheets/portal when the template has `is_division`. The form labels `percentage_from` as "Percent From" and `percentage_to` as "Percent Upto" (`views/admin/marksdivision/create.php:33-41`), but the lookup is:

```php
// views/admin/examresult/_printmarksheet.php:1423-1432
if ($division->percentage_from >= $percentage && $division->percentage_to <= $percentage) return $division->name;
```

i.e. it expects `percentage_from` to be the **upper** bound. Entered as the labels suggest (From 60, Upto 100) the condition `60 >= % && 100 <= %` can never be true, so the division is blank. It only works if administrators enter the larger number in "Percent From". **(Observed from code; no seed data.)**

---

## 6. Exam types and how results are computed

Defined in `config/app-config.php:11-17`. All calculations are done **in the views**, not in models; the main implementations are:

* per-exam result grid: `views/admin/examresult/index.php` (and `_partialexamrank.php` for ranking),
* printed marksheet: `views/admin/examresult/_printmarksheet.php` / `_printpdfmarksheet.php`,
* student profile / portal / consolidated: `views/admin/examresult/_getExamGroupResult.php`, `views/student/studentShow.php`, `views/user/examresult/index.php`, `views/themes/*/pages/examresult.php`.

Common definitions per student and exam: `total_marks = Σ max_marks` over all exam subjects; `get_marks = Σ get_marks` over subjects that have a result row; `percentage = get_marks × 100 / total_marks`.

| Type key | UI label | Per-subject display | Overall figure | Pass / fail rule (result grid) |
|---|---|---|---|---|
| `basic_system` | Basic System | marks, plus `(F)` if `get_marks < min_marks` | `get_marks/total_marks`, `%` and overall grade | **Fail if any subject < min_marks**, else Pass |
| `school_grade_system` | School Grade System | marks + grade of that subject's % | total, %, overall grade | Min-marks failure is tracked but **no Pass/Fail label is shown** in the result grid |
| `coll_grade_system` | College Grade System | marks + grade of subject % | total, %, overall grade | as school grade (no label) |
| `gpa` | GPA Grading System | `point × credit_hours` where point = grade point of subject % | `GPA = Σ(point × credit) / Σ credit` shown with the grade of the overall % | none; min marks ignored |
| `average_passing` | Average Passing | marks | total, %, grade | **Pass iff overall % ≥ exam `passing_percentage`**; subject min marks are shown but ignored for the result |

Key excerpts:

```php
// GPA — views/admin/examresult/index.php:213-222, 294-299
$percentage_grade = ($result->get_marks * 100) / $result->max_marks;
$point            = findGradePoints($exam_grades, $percentage_grade);
$total_quality_point += $point * $subject_credit_hour;
...
$exam_qulity_point = number_format($total_quality_point / $total_credit_hour, 2, '.', '');

// Average passing — :309-311
$result_status = ($exam_details->passing_percentage > $total_percentage) ? 0 : 1;
```

Details and edge cases:

* **Absent** students: marks entered for an absent row still count (usually 0); `attendence = absent` is only displayed. In the result grid an absent subject fails only via the min-marks test.
* Subjects without any result row still add their `max_marks` to `total_marks` (lowering the %), but do not trigger min-marks failure. A student with no result rows at all gets no Pass/Fail (`$no_subject_result`).
* `total_marks = 0` (no subjects) causes a division by zero in the view.

### 6.1 Printed marksheet differs from the result grid

`views/admin/examresult/_printmarksheet.php:449-481` decides the "Result" row:

```php
if ($exam->exam_group_type == "average_passing") {
    pass if passing_percentage <= percentage_total
} else {
    fail if any subject < min_marks OR any subject absent;
    otherwise pass only if percentage_total > 40      // hard-coded 40 %
}
```

So for basic/school/college types the marksheet (a) fails a student who was marked absent even with marks ≥ min, and (b) applies an undocumented **> 40 % overall** rule that the result grid does not apply. The "Result" row is hidden for GPA. For GPA the division uses `percentage_total = GPA × 100 / 10` (`:426`), i.e. assumes a 10-point scale.

### 6.2 Consolidated results (linked exams)

Computed in `views/admin/examresult/_getExamGroupResult.php` (student profile and portal) and the consolidated part of `_printmarksheet.php`:

| Type | Consolidated figure |
|---|---|
| `coll_grade_system` | `Σ_exam ( exam% × weight / 100 )`, where exam% = Σ get / Σ max for that exam; grade of the result (`:359-405`) |
| `school_grade_system`, `basic_system` | per **subject**: `Σ_exam ( subject% × weight / 100 )` with grade; `N/A` if any linked exam lacks a result for the subject (`:409-560`) |
| `gpa` | per exam GPA via `getExamQualityPoints`, then **CGPA = simple average of the exam GPAs** — the configured weightages are ignored (`:339-351`) |
| `average_passing` | not handled in `_getExamGroupResult.php` (no consolidated block rendered); the marksheet has its own weighted logic (`_printmarksheet.php:1165-1266`) |

Quirks: in the per-exam basic-system table of the same view the code forces `$subjects_value->attendence = "present"` before evaluating (`_getExamGroupResult.php:119`), so absence is never considered. `findGradePoints` there returns the string `"-"` when no grade matches, which is then multiplied by credit hours — a warning (PHP 7) or a `TypeError` (PHP 8) **(unverified at runtime)**; `getExamQualityPoints` divides by total credit hours without a zero check.

## 7. Ranking

* `Examresult::examrank` (`controllers/admin/Examresult.php:358-383`) renders `_partialexamrank.php`, which splits students into **passed** and **failed** (min-marks rule; for `average_passing` the passing-percentage rule; for GPA everybody "passes"), sorts each list by overall percentage descending, then concatenates passed + failed and numbers them 1…n (`views/admin/examresult/_partialexamrank.php:84-160`).
* Ties receive **different consecutive ranks** (order among equal percentages is arbitrary). GPA exams are ranked by percentage, not by GPA.
* "Generate rank" posts the numbers to `updaterank` (`:338-356`) → `exam_group_class_batch_exam_students.rank`, and `is_rank_generated=1`. Ranks are not recalculated automatically when marks change.
* Rank Report (`Examresult::rankreport`, `:503-567`) lists stored ranks.

## 8. Admit cards and marksheets

| Feature | Design | Print |
|---|---|---|
| Admit card | `admin/admitcard` → `template_admitcards` (logos, signature, background in `uploads/admit_card/`, field toggles) | `admin/examresult/admitcard` → select exam/class/students → `printCard` (`controllers/admin/Examresult.php:23-57`) renders `admin/admitcard/_printadmitcard` with the exam subjects as timetable. `save_active_status` sets `sch_settings.download_admit_card` so students can download from the portal. |
| Marksheet | `admin/marksheet` → `template_marksheets` (header image, signatures, toggles for division, rank, custom fields, teacher remark, background in `uploads/marksheet/`) | `admin/examresult/marksheet` → `printmarksheet` (HTML, `:220-276`) or `pdftmarksheet` (mPDF, `:153-218`): `type=download` streams the PDF; `type=email` sends it through the `email_pdf_exam_marksheet` event to the student/guardian e-mail. |

`pdftmarksheet` loads its stylesheet with `file_get_contents(base_url().'backend/pdf_style.css')` — an HTTP request to itself, which fails behind some proxies/SSL setups.

## 9. Notifications (offline exams)

| Event | Trigger | Implementation |
|---|---|---|
| `exam_result` | exam saved with "publish" (see §4.1 bug) | `libraries/Mailsmsconf.php:390-448`: e-mail to guardian/student, SMS to both numbers, push via `app_key` / `parent_app_key` |
| `email_pdf_exam_marksheet` | "Email" button on marksheet print | PDF attached, student and/or guardian address |

## 10. Where students/parents see results

* Portal: `controllers/user/Examschedule.php`, `views/user/examresult/index.php` (only **published** exams, `getexamresult(..., $is_publish = true)`), plus admit-card download when enabled.
* Public website: `welcome/examresult` asks only for **admission number + exam** (`controllers/Welcome.php:1321-1365`); `welcome/getstudentexam` returns, as JSON and without any check, the student's name, roll no, class, section and the list of current-session exams for any admission number (`models/Examstudent_model.php:174-180`). Admission numbers are usually sequential, so this endpoint allows enumeration of student names **(privacy risk)**.

---

## 11. Online Examination

### 11.1 Data model

```
questions (id, staff_id, subject_id, question_type, level, class_id, section_id, class_section_id,
           question (HTML), opt_a … opt_e, correct, descriptive_word_limit)
onlineexam (id, session_id, exam, attempt, exam_from, exam_to, duration HH:MM:SS, passing_percentage,
            description, publish_result, auto_publish_date, is_quiz, answer_word_count,
            is_active, is_marks_display, is_neg_marking, is_random_question, is_rank_generated,
            publish_exam_notification, publish_result_notification)
onlineexam_questions (onlineexam_id, question_id, session_id, marks, neg_marks)
onlineexam_students  (onlineexam_id, student_session_id, is_attempted, rank, quiz_attempted)
onlineexam_attempts  (onlineexam_student_id, created_at)          ← one row per exam opening
onlineexam_student_results (onlineexam_student_id, onlineexam_question_id, select_option,
                            marks (teacher score for descriptive), remark,
                            attachment_name, attachment_upload_name)
```

### 11.2 Menus

| Menu | URL | Controller | Permission |
|---|---|---|---|
| Online Exam | `admin/onlineexam` (+ `assign/{id}`, `evalution/{id}`) | `admin/Onlineexam.php` | `online_examination`, `online_assign_view_student`, `add_questions_in_exam` |
| Question Bank | `admin/question` | `admin/Question.php` | `question_bank`, `import_question` |
| Reports → Online Examinations | `admin/onlineexam/report`, `report/onlineexams`, `report/onlineexamattend`, `report/onlineexamrank` | `Onlineexam::report`, `controllers/Report.php` | `online_exam_wise_report`, `online_exams_report`, `online_exams_attempt_report`, `online_exams_rank_report` |
| Student portal | `user/onlineexam` | `controllers/user/Onlineexam.php` | student login |

### 11.3 Question bank (`admin/Question.php`)

Question types (`config/mailsms.php` → `question_type`): `singlechoice`, `multichoice`, `true_false`, `descriptive`; levels `low`, `medium`, `high`.

| Type | Required on add (`add`, `:179-282`) | `correct` stored as |
|---|---|---|
| singlechoice | option A, option B, answer | option key, e.g. `opt_c` |
| multichoice | option A, option B, ≥1 answer | JSON array, e.g. `["opt_b","opt_c"]` |
| true_false | answer | `true` / `false` |
| descriptive | — | none (word limit optional) |

* The `question` text is saved without `xss_clean` (rich HTML) and rendered to students — stored-XSS exposure for any staff user who can add questions.
* CSV import (`uploadfile`, `:81-139`): sample `backend/import/import_question_sample_file.csv`; columns `question_type, level, question, opt_a…opt_e, correct`; class/section/subject chosen on screen; **no validation** of type/level/correct values.
* Visibility: with `sch_settings.class_teacher = yes` and `my_question = 1`, teachers see only their own questions (`models/Question_model.php:107-130`).
* `bulkdelete`, `getimages`, `editform` have no RBAC check.

### 11.4 Creating an online exam (`Onlineexam::add`, `:746-876`)

Required: title, attempts, from/to date-time, duration (`HH:MM:SS`, not `00:00:00`), description, passing %, answer word limit (≠ 0). Options: active, publish result, auto-publish date, show marks, negative marking, random question order, **quiz** (quiz forces `publish_result=0` and no auto-publish; results are shown to the student immediately after attempting — `views/user/onlineexam/view.php:19-20`).

Not validated: `exam_from < exam_to`, duration vs. window, passing % range (HTML input only). `add()` and `delete()` have no RBAC check.

Questions are attached with marks and negative marks per exam (`questionAdd`, `:1002-1031`); students are assigned by class-section (`assign/{id}`, `addstudent`, `:423-522`).

Notifications (`online_examination_publish_exam`, `online_examination_publish_result`) are sent **only when an existing exam is edited** (`if ($id != 0)`, `:830-872`) and only once each (tracked by `publish_exam_notification` / `publish_result_notification`). Creating an exam as active, or reaching `auto_publish_date`, sends nothing.

### 11.5 Taking the exam (student, `controllers/user/Onlineexam.php`)

* List: `getexamlist` / `getclosedexamlist`. The start button is shown only while `exam_from ≤ now ≤ exam_to`, the exam is active, not attempted and results unpublished (`views/user/onlineexam/view.php:401`).
* `getExamForm` (`:163-199`):
  * refuses if `now ≥ exam_to`; **does not check `exam_from` server-side**;
  * if `attempt > attempts used` it inserts an `onlineexam_attempts` row **when the form is opened** (not on submit);
  * timer = min(duration, time left until `exam_to`).
* `save` (`:90-161`) inserts one `onlineexam_student_results` row per answered question and sets `is_attempted = 1`. It does **not** verify that `onlineexam_student_id` belongs to the logged-in student, nor re-check time or attempts. A second attempt **appends** another set of rows (no delete of the previous attempt).
* Descriptive answers may attach a file, saved with `move_uploaded_file` to `uploads/onlinexam_images/` **without any extension/MIME check** (`:139-146`). `uploads/` ships without an `.htaccess`, so on servers that execute PHP in that folder this is a remote-code-execution risk.

### 11.6 Evaluation and scoring

* Descriptive answers are marked by staff in `evalution/{id}` → `fillmarks` (`:924-951`): marks must be numeric and ≤ the question's marks (the maximum comes from the POST, negative values are not rejected), optional remark.
* Scoring (identical in `views/admin/onlineexam/_getstudentresult.php`, `_rankgenerate.php`, `views/user/onlineexam/view.php`):

| Question type | Marks awarded | Negative marks applied when |
|---|---|---|
| singlechoice, true_false | full marks if `select_option == correct`, else 0 | answered wrongly |
| multichoice | full marks only if the selected set **exactly equals** the correct set (all-or-nothing) | answered wrongly |
| descriptive | teacher-entered `marks` | — |
| **any unanswered question** | 0 | **always** (if negative marking is on) |

```php
// views/admin/onlineexam/_rankgenerate.php:59-63
if (!$onlineexam->is_neg_marking) { $exam_total_neg_marks = 0; }
$get_marks = (int) ($exam_total_scored - $exam_total_neg_marks);
```

* Score % = (scored − negative) × 100 / Σ question marks. The passing percentage is displayed next to the score; no explicit Pass/Fail label was found in these views **(observed)**.
* Rank (`rankgenerate` / `saverank`, `:726-744`, `:892-922`): students are grouped by the **integer-truncated** net score and sorted descending; equal scores share a rank and the next group gets the next integer (dense ranking). Stored in `onlineexam_students.rank`.

### 11.7 Result visibility

Results are visible to students when `publish_result = 1`, or when `auto_publish_date` has passed, or immediately for quizzes (`views/user/onlineexam/view.php:19-29`). Admin lists apply the same logic (`controllers/admin/Onlineexam.php:65,125`).

---

## 12. Quirks and risks (summary)

| # | Observation | Where |
|---|---|---|
| 1 | Result logic lives in many duplicated views; they disagree (marksheet adds "> 40 %" and "absent ⇒ fail"). | `views/admin/examresult/_printmarksheet.php:461-477` vs `index.php:306-327` |
| 2 | Grade/division field names are inverted; divisions entered "naturally" never match. | §5 |
| 3 | GPA CGPA ignores exam weightage; GPA ranked by percentage. | `_getExamGroupResult.php:351`, `_partialexamrank.php` |
| 4 | Publishing a new offline exam sends an empty notification; re-saving re-sends. | `controllers/admin/Examgroup.php:470-476` |
| 5 | No server-side mark-range validation; `min_marks ≤ max_marks` not enforced. | `Examgroup::entrymarks`, `addexamsubject` |
| 6 | Public `getstudentexam` exposes student name/class/roll by admission number. | `controllers/Welcome.php:1367-1372` |
| 7 | Online exam: unrestricted file upload for descriptive answers. | `controllers/user/Onlineexam.php:139-146` |
| 8 | Online exam: attempts counted on opening; no ownership/time checks on submit; re-attempt duplicates answers. | `controllers/user/Onlineexam.php:90-199` |
| 9 | Online exam: negative marks charged for unanswered questions. | `views/admin/onlineexam/_rankgenerate.php:49-51` |
| 10 | Legacy `Exam`, `Examschedule`, `Mark` controllers reference a missing `exam_results` table. | `models/Examresult_model.php`, `models/Mark_model.php` |
