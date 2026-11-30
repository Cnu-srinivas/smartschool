# 20 — Student Information & Online Admission

> Scope: the student master record (admission, edit, view, disable/enable, delete, bulk delete), student categories, school houses, disable reasons, custom fields, CSV bulk import, student documents and timeline, siblings and parent (guardian) login accounts, multi-class students, promotion / session transfer (`Stdtransfer`), student-facing profile editing settings, bulk credential mail, the student information reports, and the public **Online Admission** flow (form, payment, review, approval → enrolment).
> Fees assigned at admission are covered in [30-module-fees.md](30-module-fees.md); the student/parent portal in [50-student-parent-portal.md](50-student-parent-portal.md); RBAC in [03-auth-roles-permissions.md](03-auth-roles-permissions.md).
>
> Paths are relative to `application/`. Line numbers refer to the code as shipped (CodeIgniter 3.1.13). Behaviour inferred but not traced end-to-end is marked **(unverified)**.

---

## 1. Data model

| Table | Purpose | Key columns / notes |
|---|---|---|
| `students` | One row per person (session independent). | `admission_no`, `roll_no`, names, `dob`, `gender`, `category_id`, `school_house_id`, `blood_group`, guardian/father/mother fields and photos, `parent_id` (→ `users.id` of the parent login), `is_active` (`yes`/`no`), `dis_reason`, `dis_note`, `disable_at`, `app_key`/`parent_app_key` (mobile push tokens), `created_by`. |
| `student_session` | Enrolment of a student in a class-section **for one academic session**. Almost every other module (fees, attendance, exams, homework, online exams) hangs off `student_session.id`. | `session_id`, `student_id`, `class_id`, `section_id`, `vehroute_id`, `route_pickup_point_id`, `hostel_room_id`, `fees_discount`, `is_leave`, `is_alumni`, `default_login`. |
| `users` | Login accounts for students and parents (staff use `staff`). | `username` = `std<student_id>` / `parent<student_id>`, `password` (**plain text**), `role` (`student`/`parent`), `user_id` (student id for students), `childs` (comma list of student ids for parents), `is_active`, `lang_id`. |
| `student_doc` | Uploaded documents. | `student_id`, `title`, `doc` (file stored under `uploads/student_documents/<student_id>/`). |
| `student_timeline` | Timeline entries (admin or student created). | `student_id`, `title`, `timeline_date`, `description`, `document`, `status` (`yes` = visible to student/parent), `created_student_id`. |
| `categories` | Student category (e.g. General/OBC). | `category`. |
| `school_houses` | Houses. | `house_name`, `description`. |
| `disable_reason` | Master list of reasons used when disabling a student. | `reason`. |
| `custom_fields` / `custom_field_values` | Admin-defined extra fields (for `students` and `staff`). | `belong_to`, `type`, `bs_column`, `validation` (required), `visible_on_table`, `field_values`; values keyed by `belong_table_id` (student id). |
| `student_edit_fields` | Which fields students may edit from the portal. | `name`, `status`. |
| `online_admissions` | Online application (a staging copy of `students`). | `reference_no` (6 digits), `class_section_id`, `form_status` (0 draft / 1 submitted), `paid_status` (0 unpaid / 1 paid / 2 processing — see §9.4), `is_enroll`, `document`, `submit_date`. |
| `online_admission_payment` | Application fee payments. | `online_admission_id`, `paid_amount`, `payment_mode`, `transaction_id`, `processing_charge_*`. |
| `online_admission_fields` / `online_admission_custom_field_value` | Which fields appear on the public form; custom-field values for applicants. | |
| `alumni_students` | See [23](23-module-homework-lessonplan-content-certificates.md#10-alumni). | |

Foreign keys (from `controllers/install/database.sql:8508-8514` and following) cascade **on delete** from `students` → `student_session` → `student_fees_master`, `student_fees_deposite`, `student_attendences`, `exam_group_*_students`, `onlineexam_students`, `homework_evaluation`, `student_applyleave`, etc. Deleting a student or a `student_session` row therefore silently deletes its fee, attendance and exam history.

---

## 2. Menus, URLs and permissions

Menu rows come from `sidebar_sub_menus` (seeded in `controllers/install/database.sql:3903+`). Permission codes are checked with `$this->rbac->hasPrivilege(code, action)` (Super Admin bypasses every check, `libraries/Rbac.php:22-47`).

| Menu (Student Information) | URL | Controller::method | Permission |
|---|---|---|---|
| Student Details | `student/search` | `Student::search`, `dtstudentlist`, `view/{id}`, `edit/{id}` | `student` view/edit |
| Student Admission | `student/create` | `Student::create` | `student` can_add |
| Import Student (button on admission page) | `student/import` | `Student::import`, `exportformat` | `import_student` can_view |
| Online Admission | `admin/onlinestudent` | `Onlinestudent::index`, `edit/{id}` (edit & enrol) | `online_admission` |
| Disabled Students | `student/disablestudentslist` | `Student::disablestudentslist` | `disable_student` |
| Multi Class Student | `student/multiclass` | `Student::multiclass`, `savemulticlass` | `multi_class_student` |
| Bulk Delete | `student/bulkdelete` | `Student::bulkdelete`, `ajax_delete` | menu requires `student` can_delete (controller does **not** check) |
| Student Categories | `category` | `controllers/Category.php` | `student_categories` |
| Student House | `admin/schoolhouse` | `admin/Schoolhouse.php` | `student_houses` |
| Disable Reason | `admin/disable_reason` | `admin/Disable_reason.php` | `disable_reason` |
| Academics → Promote Students | `admin/stdtransfer` | `admin/Stdtransfer.php` | `promote_student` |
| System Settings → Custom Fields | `admin/customfield` | `admin/Customfield.php` | `custom_fields` |
| System Settings → System Fields | `admin/systemfield` | `admin/Systemfield.php` | `system_fields` |
| System Settings → Student Profile Update | `student/profilesetting` | `Student::profilesetting`, `changeprofilesetting`, `save_student_dashboard_settings` | `student_profile_update` |
| System Settings → Online Admission | `admin/onlineadmission/admissionsetting` | `admin/Onlineadmission.php` | `online_admission` |
| Communicate → Login Credentials Send | `student/bulkmail` | `Student::bulkmail`, `sendbulkmail` | `login_credentials_send` |
| Reports → Student Information | `report/studentinformation` | `controllers/Report.php` (see §11) | per-report codes |
| Public website | `online_admission` → `welcome/admission` (route, `config/routes.php`) | `controllers/Welcome.php` | none (public; module must be active) |

Note: the `Student Information` parent menu lists `multiclass_student` in its `access_permissions`, whereas the controller and sub-menu use `multi_class_student` (`controllers/install/database.sql:3872`, `controllers/Student.php:42`). A role that has only the multi-class permission may not see the parent menu **(unverified in UI)**.

---

## 3. Student admission (`Student::create`, `controllers/Student.php:405-913`)

### 3.1 Validations

| Field | Rule | Source |
|---|---|---|
| `firstname`, `gender`, `dob`, `class_id`, `section_id` | required | `:471-475` |
| `guardian_name`, `guardian_is` | required only if the "guardian name" system field is enabled | `:477-480` |
| `guardian_phone` | required only if enabled | `:482-484` |
| `email` | valid email, unique across `students.email` | `:486-493`, `models/Student_model.php:1900-1929` |
| `mobileno` | unique across `students.mobileno` | `:495-502`, `Student_model.php:2182-2210` |
| `guardian_email` | valid, unique across `students.guardian_email` — **skipped when a sibling is selected** | `:504-516` |
| `admission_no` | required + `is_unique[students.admission_no]` only when auto admission numbering is off | `:517-519` |
| Transport | if months (`transport_feemaster_id[]`) are selected, route and pickup point become required | `:521-526` |
| Custom fields | `required` if the custom field has `validation` set | `:445-453` |
| Photo/documents | `callback_handle_upload` / `callback_handle_uploadfordoc` (file-type table limits) | `:465-470`, `:2492-2570` |

SaaS resource/storage limit callbacks (`validateResource`, `validateStorage`, `:348-403`) exist but their rules are commented out in `create()` (`:455-463`).

### 3.2 Admission number generation

When **Auto Admission No** (`sch_settings.adm_auto_insert`) is on (`:694-722`):

```php
// controllers/Student.php:703-707
$last_student = $this->student_model->lastRecord();          // ORDER BY id DESC LIMIT 1
$last_admission_digit = str_replace($adm_prefix, "", $last_student->admission_no);
$admission_no = $adm_prefix . sprintf("%0" . $adm_no_digit . "d", $last_admission_digit + 1);
```

* The first student ever uses `adm_prefix . adm_start_from`; `Student_model::add()` then flips `adm_update_status` to 1 (`models/Student_model.php:1036-1041`).
* The next number is derived from the **most recently inserted student row**, not from the maximum admission number. If the last student had a manually typed or non-numeric admission number, the sequence breaks. There is no locking, so two concurrent admissions can compute the same number; the `check_adm_exists` guard (`:717-721`) then aborts the second insert with "admission no already exists".

### 3.3 What a successful admission writes

1. `students` row (`Student_model::add`), custom field values (`customfield_model->insertRecord`).
2. `student_session` row for the **current session** (`add_student_session`, upsert on `(session_id, student_id)`, `Student_model.php:1090-1126`).
3. Fee groups (`studentfeemaster_model->assign_bulk_fees`), discounts (`feediscount_model->allotdiscount`), transport months (`studenttransportfee_model->add`).
4. Student login: `users` row `username = "std".$student_id`, 6-char numeric random password (`:803-813`). Prefixes are set in `libraries/Role.php:10-14`.
5. Parent login:
   * **Sibling selected** (`sibling_id > 0`): the new student reuses the sibling's `parent_id`; no new parent user (`:816-822`).
   * Otherwise a new `users` row `username = "parent".$student_id`, `role = parent`, `childs = <student_id>`, `user_id = 0`, and `students.parent_id` is set to it (`:823-840`).
6. Document folder `uploads/student_documents/<id>/` and up to four documents (`first_doc`, `second_doc`, `fourth_doc`, `fifth_doc` — there is no `third_doc`) (`:841-874`).
7. Notifications (§10) and ID-card barcode/QR PNGs (`customlib->generatebarcode`, written to `uploads/student_id_card/barcodes|qrcode/<id>.png`, `libraries/Customlib.php:2061-2084`).

Passwords are stored and later re-mailed in clear text (`models/User_model.php:92,136`; `Student::sendbulkmail` reads `users.password`).

### 3.4 Edit (`Student::edit`, `:1352-1767`)

Same validations as create, plus admission-number uniqueness through `valid_student_admission_no` when auto numbering is off (`:1437-1440`). Fee groups are re-synchronised (`assign_bulk_fees($add, $student_session_id, $delete)`), transport months replaced, discounts deleted and re-allotted (`:1741-1756`), barcode regenerated.

Sibling/parent handling on edit (`:1711-1738`):

| Situation | Effect |
|---|---|
| Sibling count unchanged | nothing |
| Student previously had siblings and the sibling link was removed | a **new** parent user `parent<student_id>_1` is created via `user_model->addNewParent` |
| A sibling was chosen | student's `parent_id` is set to the sibling's `parent_id` |

Note: joining siblings only changes `students.parent_id`; the parent user's `childs` column is **not** updated. `Student_model::remove()` uses `childs` (see §5), so these two representations can drift.

### 3.5 Student profile view (`Student::view`, `:79-319`)

Tabbed page (`views/student/studentShow.php`): profile, fees (due fees + discounts), exams (exam group results with grades — logic in [22](22-module-examinations.md)), attendance, documents, timeline, siblings, login details (`getlogindetail`, `getUserLoginDetails`), "send password" buttons (`sendpassword`, `send_parent_password`, `:1102-1114`), disable/enable, print (`printStudentDetails`).

---

## 4. CSV bulk import (`Student::import`, `controllers/Student.php:1116-1309`)

* Sample file: `backend/import/import_student_sample_file.csv` (downloaded via `student/exportformat`).
* The user chooses **one class and section**; every row is enrolled there in the current session.
* Upload check `handle_csv_upload` (`:1311-1350`): extension `csv` + a list of MIME types.
* Parser `libraries/CSVReader.php:15-47`: first line = header; rows whose column count differs from the header are **silently skipped**.
* Columns are mapped **by position** to this internal list (`:1130`): `admission_no, roll_no, firstname, middlename, lastname, gender, dob, category_id, religion, cast, mobileno, email, admission_date, blood_group, school_house_id, height, weight, measurement_date, father_*, mother_*, guardian_is, guardian_name, guardian_relation, guardian_email, guardian_phone, guardian_occupation, guardian_address, current_address, permanent_address, bank_account_no, bank_name, ifsc_code, adhar_no, samagra_id, rte, previous_school, note`.
* Dates (`date_of_birth`, `admission_date`, `measurement_date` header keys) are accepted only in exact `YYYY-MM-DD`; anything else becomes NULL/blank (`:1173-1189`).
* `category` and `student_house` columns are written straight into `category_id` / `school_house_id`, so they must contain **ids**, not names.
* No validation of email/mobile uniqueness, gender values, custom fields, fees or transport. Siblings are not detected — every row gets its own parent login (`user_id` is set to the student id here, whereas `create()` sets 0).

**Bug (observed):** in the auto-admission-number branch, when the generated number already exists the code sets `$insert = ""` but never resets `$insert_id` (`:1215-1220`). On the next loop iteration `if (!empty($insert_id))` (`:1232`) is true with the **previous row's id**, so a second `student_session` upsert and a second pair of `users` rows are created for the previous student. In the manual-number branch `$insert_id` is reset correctly (`:1222-1227`).

The flash message is overwritten on each row, so only the last row's status is shown.

---

## 5. Disable, enable, delete, bulk delete

| Action | Code | Effect |
|---|---|---|
| Disable with reason (modal) | `Student::disable_reason` (`:2093-2121`) | `students.is_active='no'`, `dis_reason`, `dis_note`, `disable_at` |
| Disable (quick) | `Student::disablestudent/{id}` (`:2001-2006`) | `is_active='no'`, `disable_at=today` |
| Enable | `Student::enablestudent/{id}` (`:2008-2013`) | `is_active='yes'` (reason fields are left as they were) |
| Delete | `Student::delete/{id}` (`:331-339`) → `Student_model::remove` (`models/Student_model.php:979-1017`) | Deletes the parent user if it has only this child (otherwise removes the id from `childs`), the `students` row, all `student_session` rows, the student `users` row. FK cascades wipe fees, attendance, exam results etc. |
| Bulk delete | `Student::ajax_delete` (`:2123-2145`) → `Student_model::bulkdelete` (`:1732-1763`) | Deletes students, their users, their custom field values, then **every parent user that no longer has any student** (orphan sweep). |

Disabled students disappear from most lists because queries filter `students.is_active='yes'`. The login check for students also uses `users.is_active` (separate flag, managed from System Settings → Users).

Notes / quirks:

* `bulkdelete`, `ajax_delete`, `disablestudent`, `enablestudent`, `disable_reason`, `doc_delete`, `savemulticlass`, `sendpassword`, `send_parent_password` perform **no RBAC check** in the controller (only the menu/buttons are permission-gated).
* `Student_model::remove()` concatenates `$id` into raw SQL (`:983`); the id comes from the URL segment.
* Because siblings are linked by `parent_id` only, `remove()` may delete a parent user whose `childs` still equals the deleted student even though a sibling uses that `parent_id` **(observed from code; depends on how siblings were created)**.
* Deleting a **class** (`Classes::delete`, `controllers/Classes.php:54-73`) cascades `student_session` rows and then bulk-deletes every student that no longer has any `student_session` row (`Student_model::getUndefinedStudent`, `:2096-2102`) — i.e. deleting a class can permanently delete students.

---

## 6. Multi-class students (`Student::multiclass`, `savemulticlass`)

A student can hold several `student_session` rows in the **same session** (e.g. a regular class plus an activity section). `savemulticlass` (`:2015-2091`) validates each row, rejects duplicate class-section pairs, then calls `Studentsession_model::add` (`models/Studentsession_model.php:96-133`), which inserts missing rows and **deletes every other `student_session` row of that student in the current session**. Removing a class from the list therefore cascades away that enrolment's fees and attendance.

On login a multi-class student chooses which class to act in (`user/User::choose`, `controllers/user/User.php:38+`).

---

## 7. Promotion / session transfer (`admin/Stdtransfer.php`)

`index()` (`:17-54`): pick current class/section, target session, target class/section. `Student_model::searchNonPromotedStudents` (`models/Student_model.php:1310-1316`) lists active, non-left students of the source class who do not already have a row in the target class-section-session.

`promote()` (`:56-134`) — per student the UI posts `result_<id>` (pass/fail) and `next_working_<id>` (continue/leave):

| Result | Next session status | Effect |
|---|---|---|
| pass | continue | new `student_session` in target session, **target** class/section, `transport_fees=0`, `fees_discount=0` |
| fail | continue | new `student_session` in target session, **same** class/section |
| any | leave | current-session row gets `is_leave=1`; `student_session.is_alumni=1` for the current session (student becomes an alumnus) |

Rules / quirks:

* Promotion does **not** copy fee groups, transport, hostel or discounts; use Fees Carry Forward ([30](30-module-fees.md)) and re-assign fees.
* `add_student_session` upserts on `(session_id, student_id)` only, so promoting a multi-class student into a session where it already has a row overwrites that row.
* `promote()` has no RBAC check; the pass/fail choice is manual (no link to exam results).
* The `searchNonPromotedStudents` SQL concatenates POST values directly (`:1312`).

---

## 8. Supporting masters and settings

| Feature | Controller → model → table | Notes |
|---|---|---|
| Student categories | `Category.php` → `Category_model` → `categories` | CRUD with RBAC `student_categories`. |
| School houses | `admin/Schoolhouse.php` → `Schoolhouse_model` → `school_houses` | Shown only when `sch_settings.is_student_house` is on. |
| Disable reasons | `admin/Disable_reason.php` → `Disable_reason_model` → `disable_reason` | Used in the disable modal and the disabled-students list. |
| Custom fields | `admin/Customfield.php` → `Customfield_model` → `custom_fields`, `custom_field_values` | Types from `config/custom_filed-config.php`: input, number, textarea, select, multiselect, checkbox, date_picker, date_picker_time, colorpicker, link. `belong_to` = students or staff. `edit`, `delete`, `updateorder` have no RBAC check. Multi-value inputs are stored comma-joined. |
| System fields | `admin/Systemfield.php` | Toggles built-in fields (roll no, category, religion, guardian fields, etc.) stored as columns of `sch_settings`; drives both admin and online-admission forms. |
| Student profile update | `Student::profilesetting` | `sch_settings.student_profile_edit` + per-field `student_edit_fields`; also student/parent dashboard widgets (`student_dashboard_settings`). |
| Timeline | `admin/Timeline.php::add`, `editstudenttimeline`, `delete_timeline` → `Timeline_model` → `student_timeline` | Files in `uploads/student_timeline/`. Visible to the student only when "visible" is ticked (`status='yes'`). Enabled by `sch_settings.student_timeline`. No RBAC check in `add()`. |
| Documents | `Student::create_doc`, `download`, `doc_delete` → `student_doc` | Portal download `user/User::download/{student_id}/{doc_id}` takes both ids from the URL and does not verify ownership (`controllers/user/User.php:710-715`). |

---

## 9. Online Admission

### 9.1 Configuration (`admin/Onlineadmission::admissionsetting`, `controllers/admin/Onlineadmission.php:22-114`)

Stored in `sch_settings`: `online_admission` (on/off), `online_admission_payment` (yes/no), `online_admission_amount` (validated by `Onlinestudent_model::validate_paymentamount`, converted to base currency), `online_admission_instruction`, `online_admission_conditions` (terms), and a downloadable application form file (`uploads/admission_form/`). Which fields appear on the form is controlled per field via `changeformfieldsetting` (`:116-146`, no RBAC) → `online_admission_fields`. The public page is also gated by the module switch `module_lib->hasActive('online_admission')`.

### 9.2 Applicant flow (public, `controllers/Welcome.php`)

```mermaid
flowchart LR
  A[welcome/admission form] -->|valid| B[(online_admissions<br/>form_status=0)]
  B --> C[welcome/online_admission_review/REF]
  C -->|edit| D[welcome/editonlineadmission/REF]
  C -->|accept terms| E[welcome/submitadmission<br/>form_status=1]
  C -->|payment enabled| F[onlineadmission/checkout → gateway]
  F -->|success| G[(online_admission_payment<br/>paid_status=1, form_status=1)]
  H[welcome/checkadmissionstatus<br/>ref no + DOB] --> C
```

| Step | Code | Rules |
|---|---|---|
| Form | `Welcome::admission` (`:255-645`) | Captcha if enabled for `admission`; `class_id`, `section_id`, `firstname`, `dob`, `gender` required; guardian fields required when enabled; email required+unique (against `online_admissions`) if the email field is enabled; custom fields; document and photos via upload callbacks. |
| Reference no | `:562-567` | random 6-digit `mt_rand(100000, 999999)`, retried until unique. |
| Review | `Welcome::online_admission_review` (`:647+`) | Only accessible if the session variable `validlogin` equals the reference number, or an admin is logged in. |
| Resume later | `Welcome::checkadmissionstatus` (`:1235-1274`) | Reference no + date of birth; refused once enrolled (`customlib->checkisenroll`). |
| Submit | `Welcome::submitadmission` (`:1276-1306`) | Terms checkbox required; sets `form_status=1`, `submit_date`; sends `online_admission_form_submission`. **The `admission_id` comes from POST and is not tied to the session's `validlogin`**, so any id can be marked submitted. |
| Payment | `controllers/onlineadmission/Checkout.php` → one of 24 gateway controllers in `controllers/onlineadmission/` (PayPal, Stripe, Razorpay, Paystack, …) | Amount = `online_admission_amount` + gateway processing fee. On success `Onlinestudent_model::paymentSuccess` (`models/Onlinestudent_model.php:408-417`) sets `paid_status` (1, or the gateway-supplied value, e.g. processing) and `form_status=1`, inserts `online_admission_payment`, and `online_admission_fees_submission` (or `_processing`) is sent. Gateway details: [32-payment-gateways.md](32-payment-gateways.md). |

### 9.3 Staff review and enrolment (`admin/Onlinestudent.php`)

* List (`index`, `getstudentlist`, `:25-571`) shows reference no, class, form status (submitted/not), payment status (paid/processing/unpaid), enrolled flag. Rows already enrolled cannot be edited.
* Before opening the edit form, `checkpaymentstatus` (`:573-596`) warns when the form is not submitted and/or unpaid; the admin can still enrol.
* `edit($id)` (`:64-437`) has two buttons: **Save** (updates `online_admissions` only) and **Save & Enrol** (`save=enroll`).

Enrolment (`Onlinestudent_model::update`, `models/Onlinestudent_model.php:119-289`), inside a DB transaction:

1. Admission number: auto (same algorithm as §3.2) or manually entered; aborts if it already exists.
2. Copies the applicant data into `students` (with `created_by`), creates `student_session` for the current session from `class_section_id`, pickup point/route.
3. Assigns selected fee groups, discounts, transport months.
4. Creates student and parent `users` exactly like manual admission (no sibling support).
5. Marks `online_admissions.is_enroll=1`.
6. Controller then copies custom-field values, the uploaded document (to `uploads/student_documents/<id>/`) and photos, generates barcode/QR, and sends notifications (`:419-427`).

Quirks observed:

* Parent credentials are sent with `mailsms('login_credential', …)` (`controllers/admin/Onlinestudent.php:427`). `libraries/Mailsmsconf.php::mailsms` has **no branch for `login_credential`**, so the parent never receives login details on online enrolment.
* The `student_admission` notification is called without `student_session_id` (`:420-421`); `mailsms()` resolves recipients only from `student_session_id` (`libraries/Mailsmsconf.php:44-58`), so no admission email/SMS is sent. The same applies to CSV import (`controllers/Student.php:1270`).
* Manual admission-number uniqueness uses `Student_model::valid_student_admission_no`; when `studentid` is not posted it runs `check_admission_no_exists($no, 0)`, which references an undefined `$class` (`models/Student_model.php:1797-1800`) and never matches. The model-level `check_adm_exists` still prevents the duplicate, but the user only sees a generic failure.

### 9.4 Payment status values

`paid_status`: `0` unpaid, `1` paid, `2` shown as "processing" in the list (`controllers/admin/Onlinestudent.php:547-551`). Some gateways pass `paid_status` explicitly to `paymentSuccess` (asynchronous confirmations) **(unverified per gateway)**.

---

## 10. Notifications

All events go through `libraries/Mailsmsconf.php::mailsms($event, …)`. Per event, `notification_setting` (System Settings → Notification Setting) decides mail / SMS / mobile push and whether the student and/or guardian receive it; templates contain `{{placeholders}}`.

| Event key | Triggered by | Recipients / channel notes |
|---|---|---|
| `student_admission` | `Student::create`, `Student::import`, `Onlinestudent::edit` (enrol), `Student::sendbulkmail` | Recipients resolved from `student_session_id` (only `create()` passes it — see §9.3). |
| `student_login_credential` | create, import, enrol (student only), `sendpassword`, `send_parent_password`, `sendbulkmail` | Email goes to the address in the payload. For SMS, the code loops over the configured recipients and **overwrites** `contact_no` with each (`libraries/Mailsmsconf.php:262-268`), so a student's credential SMS can also reach the guardian phone and vice versa when both recipient flags are on. |
| `online_admission_form_submission` | `Welcome::submitadmission` | applicant email/mobile and guardian email/phone |
| `online_admission_fees_submission` / `online_admission_fees_processing` | gateway success / pending callbacks | same |

`Student::sendbulkmail` (`:2284-2340`): *message_to* 1=student, 2=guardian, 3=both; *notification_type* 1=admission message, 2=login credentials, 3=both. The student-admission branch omits the combination (both recipients, admission only) (`:2306`), so for "Both + Admission" only the guardian receives it.

---

## 11. Reports (Reports → Student Information, `controllers/Report.php`)

| Report | URL | Permission | Model method |
|---|---|---|---|
| Student Report | `report/studentreport` (+`dtstudentreportlist`) | `student_report` | `Student_model::searchdatatableByClassSectionCategoryGenderRte` |
| Class & Section Report | `report/classsectionreport` | `student_report` **(unverified)** | `Student_model::reportClassSection` |
| Guardian Report | `report/guardianreport` | `guardian_report` | `studentGuardianDetails` / `searchGuardianDetails` |
| Student History | `report/admissionreport` | `student_history` | `searchdatatablebyAdmissionDetails`, `admissionYear` |
| Student / Parent Login Credential | `report/logindetailreport`, `report/parentlogindetailreport` | `student_login_credential_report` | shows usernames **and plain-text passwords** |
| Class Subject Report | `report/class_subject` | `class_subject_report` | |
| Admission Report | `report/admission_report` | `admission_report` | `Student_model::admission_report` |
| Sibling Report | `report/sibling_report` | `sibling_report` | `sibling_report`, `sibling_reportsearch` |
| Student Profile | `report/student_profile` | `student_profile` | `Student_model::student_profile` |
| Student Gender Ratio | `report/boys_girls_ratio` | | `Student_model::student_ratio` |
| Student Teacher Ratio | `report/student_teacher_ratio` | | `Report::getRatio` |
| Online Admission Report | `report/online_admission_report` | `online_admission_report` | `Student_model::getonlineadmissionreport` |

Class-teacher restriction: when `sch_settings.class_teacher` is enabled, `class_model->get('', 'yes')` limits class dropdowns for teachers to their assigned classes; this affects admission, import, search and promotion screens.

---

## 12. Quirks and risks (summary)

| # | Observation | Where |
|---|---|---|
| 1 | Student/parent passwords stored and displayed in plain text; login compares raw strings. | `models/User_model.php:92,136`; login credential reports |
| 2 | CSV import can duplicate `student_session`/`users` rows for the previous row when an auto admission number collides (stale `$insert_id`). | `controllers/Student.php:1215-1232` |
| 3 | Admission / parent credential notifications silently not sent on online enrolment and CSV import. | `controllers/admin/Onlinestudent.php:421,427`; `controllers/Student.php:1270` |
| 4 | Auto admission number derived from the last inserted row; no locking. | `controllers/Student.php:703-707` |
| 5 | Deleting a class deletes students left without any enrolment; deleting a session (`Sessions::delete`) cascades all enrolments of that session. The "current session" delete button is only disabled in the view. | `controllers/Classes.php:54-73`, `controllers/Sessions.php:43-51`, `views/session/sessionList.php:92-96` |
| 6 | Saving multi-class deletes other enrolments (and via FK their fees/attendance). | `models/Studentsession_model.php:117-122` |
| 7 | Many state-changing endpoints lack server-side RBAC checks (bulk delete, enable/disable, promote, timeline add, custom field edit/delete, online admission field settings). | see §5, §7, §8 |
| 8 | Online admission `submitadmission` trusts the posted `admission_id`. | `controllers/Welcome.php:1276-1290` |
| 9 | Portal document download and student view take ids from the URL without ownership checks. | `controllers/user/User.php:710-715,780` |
| 10 | Parent linkage stored twice (`students.parent_id` and `users.childs`) and not kept in sync on sibling changes. | `controllers/Student.php:1711-1737`, `models/Student_model.php:983-999` |
