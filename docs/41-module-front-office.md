# 41 – Module: Front Office

> Scope: Admission Enquiry (with follow-ups), Visitor Book, Phone Call Log, Postal Dispatch, Postal Receive, Complaints, and the Front Office setup masters (Purpose, Complaint Type, Source, Reference).
> Codebase: Smart School (QDOCS), CodeIgniter 3.1.13. All paths are relative to `application/` unless stated otherwise.
> Audience: developers and functional consultants.
> Method: static reading of the code and of `controllers/install/database.sql`. Nothing was run. Anything not confirmed in code is marked **(unverified)**.

---

## 1. Purpose

The Front Office module handles the reception desk:

| Sub-module | Business purpose |
|---|---|
| Admission Enquiry | Log prospective-admission leads, assign them to staff, track follow-ups and lead status (active / passive / dead / won / lost). |
| Visitor Book | Record visitors: who they met (a staff member or a student), purpose, ID proof, in/out time, and an optional attachment. |
| Phone Call Log | Log incoming and outgoing calls, with an optional follow-up date. |
| Postal Dispatch / Receive | A register of outgoing and incoming post, with an optional scanned attachment. |
| Complaint | Record complaints (type, source, action taken, assigned to), with an optional attachment. Complaints can also come in from the public website. |
| Setup Front Office | Master lists: Visitor Purpose, Complaint Type, Source, Reference. |

The code does **not** turn an enquiry into a student admission. Nothing links `enquiry` to `students` or to online admission (grep for `enquiry` outside the module finds only the dashboard counter). "Won" is only a status value.

---

## 2. Roles and features

Access is controlled by RBAC permission categories in permission group 17, "Front Office" (`database.sql:2603-2610`). The default seed grants these:

| Permission key (`short_code`) | Name | Flags enabled (V/A/E/D) | Admin (role 1) | Receptionist (role 6) |
|---|---|---|---|---|
| `admission_enquiry` | Admission Enquiry | 1/1/1/1 | full | full |
| `follow_up_admission_enquiry` | Follow Up Admission Enquiry | 1/1/**0**/1 (no edit) | V/A/D | V/A/D |
| `visitor_book` | Visitor Book | 1/1/1/1 | full | full |
| `phone_call_log` | Phone Call Log | 1/1/1/1 | full | full |
| `postal_dispatch` | Postal Dispatch | 1/1/1/1 | full | full |
| `postal_receive` | Postal Receive | 1/1/1/1 | full | full |
| `complaint` | Complain | 1/1/1/1 | full | full |
| `setup_font_office` (sic) | Setup Front Office | 1/1/1/1 | full | full |

- **Super Admin** (role 7) passes every `hasPrivilege()` check (`libraries/Rbac.php:27-29`).
- The seed gives Teacher, Accountant and Librarian no Front Office permissions (from `roles_permissions`, `database.sql:3077+`).
- **Any staff member**: `admin/visitors/staffvisitor` lists visitors who came to meet the logged-in staff member. It has no permission check. No menu link to it was found in views or controllers, so it may be orphaned **(unverified)**; it might be linked from a DB-driven menu.
- **Student / Parent**: the student panel has a "Visitor Book" page (`user/visitors`) listing visitors recorded against the student's current `student_session_id`. The link appears in the student header when student-module permission `visitor_book` is active (`permission_student` id 24, student=1, parent=1; `views/layout/student/header.php:~450`). The student dashboard also has a "visitor_list" widget (`controllers/user/User.php:595`, `views/user/dashboard.php:342`). How this behaves for a parent with several children is **unverified**.
- **Public website (anonymous)**: the Front CMS "contact_us" and "complain" form-builder forms insert rows into `visitors_book` and `complaint` (`controllers/Welcome.php:155-181`).

---

## 3. URL / action table

All admin controllers extend `Admin_Controller`. "Perm" is the `hasPrivilege()` check that the method itself performs. "—" means the method has **no** permission check.

### 3.1 Admission Enquiry — `controllers/admin/Enquiry.php`

| URL | What it does | Perm |
|---|---|---|
| `admin/enquiry` (GET) | Lists **active** enquiries by default, each with its latest follow-up. | `admission_enquiry` view |
| `admin/enquiry` (POST filter) | Filters by class, source, status (`all` supported) and date range. `from_date`/`to_date` are **required**, so you cannot filter without dates. | `admission_enquiry` view |
| `admin/enquiry/add` (AJAX POST) | Creates an enquiry with `status='active'` and `created_by` = the current staff member. Returns JSON. | `admission_enquiry` add |
| `admin/enquiry/details/{id}/{status}` | Loads the edit modal (`enquiryeditmodalview`). | `admission_enquiry` view |
| `admin/enquiry/editpost/{id}` (AJAX) | Updates an enquiry. | `admission_enquiry` edit |
| `admin/enquiry/delete/{id}` (AJAX) | Deletes an enquiry. The FK cascade also deletes its `follow_up` rows. | `admission_enquiry` delete |
| `admin/enquiry/follow_up/{id}/{status}/{created_by}` | Follow-up modal: enquiry summary, assigned staff, latest follow-up, status dropdown. | `follow_up_admission_enquiry` view |
| `admin/enquiry/follow_up_insert` (AJAX) | Adds a follow-up (date, next date, response, note). `followup_by` = current staff member. | `follow_up_admission_enquiry` add |
| `admin/enquiry/follow_up_list/{id}` | Renders the follow-up history partial. | — |
| `admin/enquiry/follow_up_delete/{fid}/{eid}` | Deletes a follow-up and re-renders the list. | `follow_up_admission_enquiry` delete |
| `admin/enquiry/change_status` (AJAX POST `id`,`status`) | Changes the enquiry status. | — |
| `admin/enquiry/check_number` (AJAX POST) | Duplicate-phone check. Returns the name of the existing enquirer. | — |

### 3.2 Visitor Book — `controllers/admin/Visitors.php`, `controllers/user/Visitors.php`

| URL | What it does | Perm |
|---|---|---|
| `admin/visitors` | Visitor list plus the add modal. | `visitor_book` view |
| `admin/visitors/add` (AJAX POST) | Adds a visitor, with an optional file. | — |
| `admin/visitors/editvisitor` (AJAX POST) | Returns the edit-form HTML as JSON. | — |
| `admin/visitors/edit` (AJAX POST) | Updates a visitor. Replaces the file if a new one is uploaded. | — |
| `admin/visitors/details/{id}` | Detail modal. | `visitor_book` view |
| `admin/visitors/delete` (POST `id`) | Deletes the row and its file. | `visitor_book` delete |
| `admin/visitors/download/{id}` | Downloads the attachment. | — |
| `admin/visitors/getstudent` (AJAX) | Students for a class/section in the current session. | — |
| `admin/visitors/staffvisitor` | Visitors who met the logged-in staff member. | — |
| `user/visitors` | Student/parent: visitors recorded against the student's current session. | Student_Controller login only |
| `user/visitors/download/{id}` | Downloads **any** visitor's attachment by id. | Student_Controller login only |

### 3.3 Phone Call Log — `controllers/admin/Generalcall.php`

| URL | What it does | Perm |
|---|---|---|
| `admin/generalcall` (GET/POST) | List (via DataTables) plus the add form. A POST adds a call. | `phone_call_log` view (for add too) |
| `admin/generalcall/getcalllist` | Server-side DataTables JSON. | — |
| `admin/generalcall/edit/{id}` | Edit form and update. | `phone_call_log` edit |
| `admin/generalcall/details/{id}` | Detail modal. | `phone_call_log` view |
| `admin/generalcall/delete/{id}` (GET) | Delete. | `phone_call_log` delete |
| `admin/generalcall/test` | Leftover debug method. Echoes `gc_disable()` if the student_information module is active. | — |

### 3.4 Postal Dispatch / Receive — `controllers/admin/Dispatch.php`, `controllers/admin/Receive.php`

| URL | What it does | Perm |
|---|---|---|
| `admin/dispatch` (GET/POST) | List plus add. A POST adds `type='dispatch'`. | `postal_dispatch` view (for add too) |
| `admin/dispatch/editdispatch/{id}` | Edit and update. | `postal_dispatch` edit |
| `admin/dispatch/details/{id}/{type}` | Detail modal for **both** dispatch and receive (the receive view calls it with `/receive`). | `postal_dispatch` view |
| `admin/dispatch/download/{id}` | Downloads the attachment. | — |
| `admin/dispatch/delete/{id}` (GET) | Delete. | `postal_dispatch` delete |
| `admin/receive` (GET/POST) | List plus add. A POST adds `type='receive'`. | `postal_receive` view (for add too) |
| `admin/receive/editreceive/{id}` | Edit and update. | `postal_receive` **view** (should be edit) |
| `admin/receive/download/{id}` | Downloads the attachment. | — |
| `admin/receive/delete/{id}` (GET) | Delete. | `postal_receive` delete |

### 3.5 Complaint — `controllers/admin/Complaint.php`

| URL | What it does | Perm |
|---|---|---|
| `admin/complaint` (GET/POST) | List plus add, with an optional file. | `complaint` view (for add too) |
| `admin/complaint/edit/{id}` | Edit and update. | `complaint` edit |
| `admin/complaint/details/{id}` | Detail modal. | `complaint` view |
| `admin/complaint/delete/{id}` (GET) | Delete. | `complaint` delete |
| `admin/complaint/download/{id}` | Downloads the attachment. | — |

### 3.6 Setup masters

| URL | What it does | Perm |
|---|---|---|
| `admin/visitorspurpose[/edit/{id}\|/delete/{id}]` | CRUD for `visitors_purpose`. | `setup_font_office` view (add) / edit / delete |
| `admin/complainttype[/editcomplainttype/{id}\|/delete/{id}]` | CRUD for `complaint_type`. | same |
| `admin/source[/edit/{id}\|/delete/{id}]` | CRUD for `source`. | same |
| `admin/reference[/edit/{id}\|/delete/{id}]` | CRUD for `reference`. | same |

Every controller in this module that adds records through its `index()` POST checks only `can_view`, never `can_add`: Dispatch, Receive, Complaint, Generalcall and all four masters. The views hide the add form when the user lacks `can_add`, for example `dispatchview.php:8`. That is UI-only enforcement.

---

## 4. Controller → Model → Table mapping

| Controller | Model (file) | Tables written/read |
|---|---|---|
| `Enquiry` | `enquiry_model` (`models/Enquiry_model.php`) | `enquiry`, `follow_up`; reads `classes`, `staff`, `staff_roles`, `source`, `reference`, `enquiry_type` |
| `Visitors` (admin + user) | `visitors_model` (`models/Visitors_model.php`, autoloaded in `core/MY_Controller.php:19`) | `visitors_book`, `visitors_purpose`; reads `student_session`, `students`, `classes`, `sections`, `staff`, `staff_roles`, `roles` |
| `Visitorspurpose` | `visitors_purpose_model` | `visitors_purpose` |
| `Generalcall` | `general_call_model` (uses the `datatables` library) | `general_calls` |
| `Dispatch`, `Receive` | `dispatch_model` (`models/Dispatch_model.php`) | `dispatch_receive` (**one shared table**; the `type` column holds `'dispatch'` or `'receive'`) |
| `Complaint` | `complaint_Model` (`models/Complaint_Model.php`) | `complaint`; reads `complaint_type`, `source` |
| `Complainttype` | `ComplaintType_model` (generic, table name passed as a parameter) | `complaint_type` |
| `Source` | `source_model` | `source` |
| `Reference` | `reference_model` | `reference` |
| `Welcome` (public CMS) | `Visitors_model`, `complaint_Model` | `visitors_book`, `complaint` |
| `Admin::dashboard` | `admin_model::getAllEnquiryCount` | `enquiry` |

### 4.1 Key table columns (from `controllers/install/database.sql`)

| Table | Notable columns | FKs |
|---|---|---|
| `enquiry` | name(100), contact(20), address, reference **varchar(20)**, date, description(500), follow_up_date, note, source(50), email(50), assigned→staff, class_id→classes, no_of_child varchar(11), status varchar(100), created_by→staff | `assigned`, `created_by` → `staff` **ON DELETE CASCADE**; `class_id` → `classes` **ON DELETE CASCADE** (`database.sql:8009-8011`) |
| `follow_up` | enquiry_id, date, next_date, response, note, followup_by | `enquiry_id` → `enquiry` CASCADE; `followup_by` → `staff` CASCADE (`:8117-8118`) |
| `visitors_book` | staff_id, student_session_id, source, purpose(255), name, email, contact **varchar(12)**, id_proof(50), no_of_people, date, in_time, out_time (varchar), note, image(100), meeting_with | `staff_id` → `staff` CASCADE; `student_session_id` → `student_session` CASCADE (`:8637-8638`) |
| `general_calls` | name, contact **varchar(12)**, date, description(500), follow_up_date (NOT NULL date), call_duration varchar(50), note, call_type varchar(20) | none |
| `dispatch_receive` | reference_no(50), to_title(100), type(10), address(500), note(500), from_title(200), date, image(100) | none |
| `complaint` | complaint_type(255), source(255), name, contact(15), email(200) NOT NULL, date, description, action_taken(200), assigned **varchar(50) free text**, note, image(100) | none |
| `complaint_type` / `source` / `reference` / `visitors_purpose` | name column plus description | none |
| `enquiry_type` | enquiry_type, description | Read by `Enquiry::details`, but no controller maintains it (no CRUD found) |

**Denormalisation:** source, reference, complaint type and visitor purpose are stored on the transaction row as **text values**, not IDs. The views use the name as the `<option value>`, for example `enquiryview.php:281,293` and `complaintview.php:22,32`. Renaming or deleting a master entry does not update existing records. `enquiry.reference` is `varchar(20)` while `reference.reference` is `varchar(100)`, and `enquiry.source` is `varchar(50)` while `source.source` is `varchar(100)`. Because `stricton => FALSE` (`config/database.php:94`, which strips STRICT modes in the CI mysqli driver), longer values are **silently truncated**.

---

## 5. Configuration

| Config | Location | Content |
|---|---|---|
| `meeting_with` | `config/front_office.php` | `student`, `staff`. Loaded only by `admin/Visitors`. |
| `enquiry_status` | `config/payroll.php:42-48` (odd location; loaded by `Enquiry::__construct` through `$this->config->load("payroll")`) | `active`, `passive`, `dead`, `won`, `lost` |
| Call types | `libraries/Customlib.php:106-112` (`getCalltype()`) | `Incoming`, `Outgoing` (stored as these literal keys) |
| Upload allow-list | DB table `filetypes`, via `filetype_model->get()` | Allowed extensions, MIME types and max size. The `file_validate` config item in `config/app-config.php:34` is fetched into `$image_validate` but never used. |
| Public forms | `config/form-builder.php` (`contact_us` at :116, `complain` at :155) | Validation rules for the public CMS forms. Captcha is optional (`captchalib->is_captcha`). |

`config/front_office.php` does **not** configure enquiry statuses or call types.

---

## 6. Business rules and validation

### 6.1 Enquiry
- **Required on add and edit:** name, contact (phone), source, date, next follow-up date. All use `trim|required|xss_clean` (`Enquiry.php:73-77`, `219-223`). Email, address, reference, class, assigned, no_of_child, description and note are optional. There is no email or phone format validation.
- **New enquiries** always start as `status='active'` (`Enquiry.php:108`).
- **Default list** shows only `active` (`Enquiry_model::getenquiry_list`, `:91-109`). Status `all` in the filter removes the status condition (`:250-259`).
- **Overdue highlighting:** a row turns red (`class='danger'`) when the latest follow-up's `next_date`, or failing that the enquiry's own `follow_up_date`, is before today (`enquiryview.php:134-145`).
- **Duplicate phone:** `check_number` warns if the contact already exists (`Enquiry_model::check_number`). It is advisory only; save is not blocked.
- **Follow-up:** requires response, date and next date (`Enquiry.php:164-166`). Adding a follow-up does **not** update `enquiry.follow_up_date`; the list shows the latest follow-up's `next_date` instead. Follow-ups cannot be edited (perm flag `enable_edit=0`). `Enquiry_model::follow_up_update` exists but redirects to a non-existent `follow_up_edit` action (`Enquiry_model.php:153-159`), so it is dead code.
- **"Created by" visibility in the follow-up modal:** if superadmin visibility is restricted, a non-super-admin sees the creator's name only when they created the enquiry themselves (`follow_up_modal.php:127-147`). The follow-up history also hides entries by Super Admin staff under that restriction (`Enquiry_model.php:123-130`).

### 6.2 Visitor Book
- **Required:** purpose, meeting_with, visitor name, date. Then either `staff_id` (meeting_with=staff) or class + section + `student_session_id` (meeting_with=student) (`Visitors.php:118-131`). No `xss_clean`.
- For any value of `meeting_with` other than `staff`, the code stores `student_session_id` (`Visitors.php:158-162`).
- The student picker only lists students in the **current session** (`Visitors_model::getstudent`, `:165-175`).
- **Super Admin hiding:** the visitor list excludes visitors whose met-staff is a Super Admin, unless the viewer is a Super Admin (`Visitors_model.php:69-80`).

### 6.3 Phone Call Log
- **Required:** call_type, contact, date (`Generalcall.php:25-27`). Follow-up date is optional. On edit, an empty follow-up date is written as `''`, which non-strict MySQL stores as `0000-00-00`; the list hides that value (`:151`).

### 6.4 Postal Dispatch / Receive
- **Required:** dispatch → `to_title`; receive → `from_title`. Everything else is optional.
- The two use different date parsers: dispatch uses `customlib->dateFormatToYYYYMMDD` (`Dispatch.php:43,78`), receive uses `date('Y-m-d', datetostrtotime(...))` (`Receive.php:41,77`). Behaviour for an empty date may differ between them **(unverified)**.

### 6.5 Complaint
- **Required:** only `name` ("complain by"), `Complaint.php:26,60`. Type, source, `assigned` (free text, not a staff FK) and `action_taken` are optional. There is no status or closure workflow; "action taken" is free text.
- The public complaint form stores `complaint_type='General'`, `source='Online'` (`Welcome.php:171-181`).

### 6.6 Audit log
All main models call `MY_Model::log()` on insert, update and delete, except `add_follow_up`/`delete_follow_up`, `changeStatus` (enquiry status changes are **not audited**), and `image_*` helpers. The postal log messages wrongly say "On Admission Enquiry Postal Dispatch/Receive" (`Dispatch_model.php:32,101`), and the delete message always says "Postal Dispatch", even for receive records (`:144`).

---

## 7. Notifications

- **None** of the admin front-office controllers send email, SMS or push notifications. No `mailer` or `smsgateway` usage was found in the module. The enquiry "email" field is stored only.
- **Public website forms only:** after a `contact_us` or `complain` submission, `Welcome.php` emails the CMS `contact_us_email` using `mailer->send_mail` (`Welcome.php:183-193`). The mail body is built by concatenating **every** POST field, unescaped, as HTML. The subject comes from the POSTed hidden `email_title` field, so the submitter controls it.
- There are no follow-up reminders (no cron or calendar integration for `follow_up.next_date` or `general_calls.follow_up_date` was found).

---

## 8. Reports and dashboard widgets

| Where | What | Gate |
|---|---|---|
| Admin dashboard (`controllers/admin/Admin.php:305-345`, `views/admin/dashboard.php:295-335`) | "Enquiry Overview": counts and percentages for active / won / passive / lost / dead in the **current calendar month** (`date('Y-m-01')` to `date('Y-m-t')`, `Admin.php:207-208`), by `enquiry.date` | `enquiry_overview_widegts` view |
| Student/parent dashboard | Visitor list widget (`views/user/dashboard.php:342`) | dashboard setting `visitor_list` + `front_office` module + student-module `visitor_book` |
| List pages | DataTables export buttons (the `download_label` divs) for enquiry, visitor, dispatch, receive, complaint and call lists | as per list |

No dedicated Front Office report exists under the Reports module (grep of the report controllers and models found nothing).

---

## 9. File upload behaviour

| Sub-module | Form field | Stored in (DB col) | Directory |
|---|---|---|---|
| Visitor | `file` | `visitors_book.image` | `uploads/front_office/visitors/` |
| Dispatch / Receive | `file` | `dispatch_receive.image` | `uploads/front_office/dispatch_receive/` |
| Complaint | `file` | `complaint.image` | `uploads/front_office/complaints/` |

- **Validation:** each controller has its own copy of `handle_upload()`, used as `callback_handle_upload[file]`. It checks that:
  1. the client-supplied MIME type (`$_FILES[..]['type']`) is in `filetypes.file_mime`;
  2. the last extension is in `filetypes.file_extension`;
  3. the size is ≤ `filetypes.file_size`.

  The MIME type is **client-controlled**, and there is no content sniffing (`Visitors.php:76-114`, `Dispatch.php:131-170`, `Receive.php:113-153`, `Complaint.php:143-182`).
- **Storage** (`libraries/Media_storage.php:19-35`): the file name is `time()-uniqid(rand())!<original name>`, under `customlib->getFolderPath()`. On download, the original name after `!` is restored (`:37-46`).
- **Replace on edit:** a new upload replaces the old file, which is deleted after the new one is stored.
- **Web exposure:** the upload directories contain only `index.html` and no `.htaccess` (checked in `uploads/front_office/*`). Whether uploaded files can be served or executed directly depends on the web server config and on the admin-editable `filetypes` allow-list **(unverified)**.
- **Download endpoints** (`*/download/{id}`) have no permission check (see §10).

---

## 10. Quirks, bugs and risks

Severity is an indicative developer judgement (H/M/L).

| # | Sev | Location | Finding |
|---|---|---|---|
| 1 | H | `controllers/user/Visitors.php:27-32` | **IDOR**: any logged-in student or parent can download any visitor's attachment (ID proof or photo) by iterating `{id}`. There is no check that the record belongs to their `student_session_id`. |
| 2 | H | `controllers/admin/Visitors.php:116, 190, 202, 65, 291, 299` | `add`, `editvisitor`, `edit`, `download`, `getstudent` and `staffvisitor` have **no `hasPrivilege` check**. Any authenticated staff user can create or modify visitor records and download attachments. |
| 3 | H | `controllers/Welcome.php:171-181` + `config/form-builder.php:180-184` + `views/admin/frontoffice/Complaintmodalview.php:29` | The public complaint `description` has no validation or `xss_clean`, and the admin detail modal echoes it unescaped: **unauthenticated stored XSS** against front-office staff. `global_xss_filtering` and `csrf_protection` are both FALSE (`config/config.php:428,444`). |
| 4 | M | `controllers/admin/Dispatch.php:108-120` + `models/Dispatch_model.php:137-143` | `Dispatch_model::delete($id)` deletes by `id` **without a `type` filter**, so `admin/dispatch/delete/{receive_id}` deletes a *receive* record using only `postal_dispatch` delete rights, and the reverse also works. The attachment is left behind because the `dis_rec_data` type lookup returns null. |
| 5 | M | `controllers/admin/Receive.php:55` | `editreceive` checks `postal_receive` **`can_view`** instead of `can_edit`, so view-only users can edit. |
| 6 | M | `Dispatch.php:20`, `Receive.php:20`, `Complaint.php:20`, `Generalcall.php:19`, `Source.php:20`, `Reference.php:19`, `Complainttype.php:19`, `Visitorspurpose.php:19` | Adding through the `index()` POST requires only `can_view`; `can_add` is enforced only by hiding the form in the view. |
| 7 | M | `controllers/admin/Enquiry.php:273-286, 193-198, 288-298` | `change_status`, `follow_up_list` and `check_number` have no permission check. `check_number` lets any staff user look up an enquirer's name by phone number. |
| 8 | M | `controllers/admin/Receive.php` (no `details()`), `views/admin/frontoffice/receiveview.php:156` | Receive details are loaded through `admin/dispatch/details/{id}/receive`, which requires **`postal_dispatch`** view. Users with only `postal_receive` get access-denied in the modal. |
| 9 | M | `controllers/admin/Complaint.php:122-123` | Delete checks `$row['documents']`, but the column is `image`, so complaint **attachments are never deleted** (orphaned files) and PHP logs an undefined-index notice. |
| 10 | M | `controllers/install/database.sql:3871` | The "Front Office" sidebar menu permission expression uses **`phon_call_log`** (typo for `phone_call_log`). A role that has only the Phone Call Log permission may not see the Front Office top menu **(runtime effect unverified; see `helpers/menu_helper.php:456-462`)**. |
| 11 | M | `database.sql:8009-8011, 8637-8638` | `ON DELETE CASCADE` from `staff`/`classes` to `enquiry`, and from `staff`/`student_session` to `visitors_book`. Deleting a staff member **deletes every enquiry assigned to or created by them**, and deleting a class deletes its enquiries. Deleting a student session deletes that student's visitor history. |
| 12 | M | `views/admin/frontoffice/visitorview.php:50`, `complaintview.php:128`, `dispatchview.php:98`, `Generalcall.php:148-149` | Staff-entered fields are echoed without `html_escape`, and the Visitor, Complaint, Dispatch, Receive and Call forms do not use `xss_clean`. This allows stored XSS between staff users. The Enquiry forms do use `xss_clean`. |
| 13 | L | `controllers/Welcome.php:183-193` | The notification email body concatenates raw POST data as HTML, and its subject comes from the client-supplied `email_title`. |
| 14 | L | Upload handlers (§9) | Trusts the client MIME type and keeps the original filename in the stored name. There is no `.htaccess` in `uploads/front_office/` **(exploitability unverified)**. |
| 15 | L | `controllers/admin/Generalcall.php:117-124` | A leftover public `test()` action with no permission check. |
| 16 | L | `controllers/admin/Generalcall.php:43` | Reads `$_POST['follow_up_date']` directly, which raises a notice if the field is absent. Elsewhere the code uses `$this->input->post()`. |
| 17 | L | `models/Admin_model.php:238` | Dashboard enquiry count builds its WHERE with string concatenation (`"... between '" . $start_date . "' ..."`). The dates are server-generated today (`Admin.php:207-208`), so the risk is low, but the pattern is unsafe. There is no other SQL concatenation in the module models (all use Query Builder). |
| 18 | L | Naming | Permission key `setup_font_office` ("font" for "front"); method `compalaint_update` (`Complaint_Model.php:76`); view `dispacthreceviemodel.php`; POST field `pepples` for number of people (`Visitors.php:171`); lang key `complaint_by` vs `complain_by` (`Complaint.php:26` vs `:60`). |
| 19 | L | `models/Dispatch_model.php:158-160`, `Visitors_model.php:142-162` | Models set flashdata and `redirect()` themselves, which couples the model layer to HTTP. Since `delete()` redirects, `Dispatch::delete`/`Receive::delete` never return normally. |
| 20 | L | `controllers/admin/Enquiry.php:117-126` | If `$id` is empty, `$array` is undefined when echoed. This only matters if routing allows an empty segment. |
| 21 | L | Delete endpoints (Dispatch, Receive, Complaint, Generalcall, masters) | Deletion runs over GET links with JS `confirm()`. With CSRF protection off, a crafted link or image can delete records if a privileged user visits it. |
| 22 | L | `models/Enquiry_model.php:230-233` | `changeStatus` accepts any string (no check against `enquiry_status`) and is not audit-logged. |
| 23 | L | `views/admin/frontoffice/generalcallview.php` / `Generalcall::index` | The list comes from `getcalllist` (DataTables). `index()` still runs `call_list()` for all rows, which is unused if the view relies only on AJAX **(unverified)**. |
| 24 | L | `enquiry_type` table | Read in `Enquiry::details`, but nothing in the admin UI maintains it. It is a legacy table **(unverified)**. |
| 25 | L | `controllers/Welcome.php:157-168` | Rows created from the public contact_us form have no `meeting_with`, `contact`, `id_proof` or `in_time`. Non-strict mode stores `''`/`0`, so they show in the Visitor Book with blank "meeting with" fields. |

---

## 11. Views reference (`views/admin/frontoffice/`)

| View | Used by |
|---|---|
| `enquiryview.php`, `enquiryeditmodalview.php`, `follow_up_modal.php`, `followuplist.php` | Enquiry |
| `nextfollowup.php`, `nextfollowupedit.php`, `Callfollowupcreate.php`, `enquiry_typeview.php` | Not referenced by the controllers above; legacy **(unverified)** |
| `visitorview.php`, `_visitoreditview.php`, `visitormodelview.php`, `staffvisitorview.php` | Visitors |
| `generalcallview.php`, `generalcalleditview.php`, `Generalmodelview.php` | Generalcall |
| `dispatchview.php`, `dispatchedit.php`, `receiveview.php`, `receiveedit.php`, `dispacthreceviemodel.php` | Dispatch / Receive |
| `complaintview.php`, `complainteditview.php`, `Complaintmodalview.php` | Complaint |
| `visitorspurpose*`, `complainttype*`, `source*`, `reference*` | Setup masters |
| `views/user/visitor/visitorview.php` | Student/parent visitor list |

---

## 12. Suggested fixes (for backlog grooming)

1. Add `hasPrivilege` checks to every action. Use `can_add` for `index()` POSTs, `can_edit` for `editreceive`, and `can_view` for the downloads, `getcalllist`, `follow_up_list`, `check_number` and `change_status` (the last is really an edit).
2. Scope `user/visitors/download` to the logged-in student's `student_session_id`.
3. Add a `type` filter to `Dispatch_model::delete`, and add a `Receive::details()` that uses `postal_receive`.
4. Fix `Complaint::delete` to use `image`, and fix the `phon_call_log` menu typo.
5. Escape output in the views (`html_escape`) and validate the public complaint description.
6. Change the enquiry FK cascades to `SET NULL` for `assigned`/`class_id`, and turn on CSRF protection.
