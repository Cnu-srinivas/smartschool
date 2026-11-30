# 64 — File Storage, Uploads, Backup and Temp Folders

> Privacy: this page describes **folders and their purpose only**. Individual uploaded files were not opened. The counts below are for the current checkout and include the `index.html` placeholder in each folder.

## 1. How uploads are stored

### 1.1 `Media_storage` library (`application/libraries/Media_storage.php`)
Most modules upload through this library:

| Method | Behaviour |
|---|---|
| `fileupload($field, $upload_path)` (`:19`) | Moves `$_FILES[$field]` to `getFolderPath() . $upload_path . <time>-<uniqid(rand)>!<original name>`. Returns the stored file name, or `null`. The original file name, extension included, is kept after the `!`. |
| `filedownload($file, $path)` (`:37`) | Streams the file with `force_download`, using only the part of the name after `!`. |
| `fileview($file)` (`:48`) | Returns the display name, i.e. the part after `!`. |
| `getImageURL($relative)` (`:59`) | `Customlib::getBaseUrl() . $relative . img_time()` (cache-buster). |
| `filedelete($file, $path)` (`:70`) | `unlink(getFolderPath() . $path . '/' . $file)` if the file exists. |

- The base directory is `Customlib::getFolderPath()` (`libraries/Customlib.php:46-65`), which reads `sch_settings.folder_path` (General Setting → "File Upload Path") through the session. The URL base is `Customlib::getBaseUrl()`, which reads `sch_settings.base_url` (`Customlib.php:26-44`). The files can therefore sit on another path or host, **as long as they are still web-served under `base_url`**.
- **Bug:** when nobody is logged in (public site, online admission, front CMS), `getFolderPath()` writes the setting into `$base_url` instead of `$folder_path` (`Customlib.php:57-59`). The function then returns `null`, and uploads fall back to the relative path (`./uploads/...`, relative to `index.php`/FCPATH). This works on standard installs, but a custom `folder_path` is ignored for public uploads.

### 1.2 Other upload paths
- Some controllers call `move_uploaded_file()` or CI's `upload` library directly. Examples: `admin/Mailsms.php:293` (email attachments), `admin/Admin.php` (backup restore) and `Student.php:1890-1904` (legacy `doupload` of a student photo that also mistakenly updates `sch_settings.image`; see 62 §2.13).
- Generated files: barcodes and QR codes for ID cards (`Customlib::generatebarcode` / `generatestaffbarcode`, `Customlib.php:2061-2108`, which write PNGs to `uploads/{student,staff}_id_card/{barcodes,qrcode}/`). CAPTCHA images go to `backend/captcha_images/`. mPDF temp files go to `application/tmp/mpdf/`.

### 1.3 Validation and allowed types
- Allowed extensions, MIME types and maximum sizes come from table `filetypes`. It is edited in **System Settings → File Types** (`admin/admin/filetype`). There is one list for images and one for documents. Each controller has its own `handle_upload` callback that checks against this list.
- The default seed list is broad. It includes `zip`, `rar`, `7z`, `apk`, `svg`, `mdb` and `accdb`, and none of it is PHP. **Recommendation:** trim the list. Also add an `.htaccess`/web-server rule under `uploads/` that disables script execution. The repo has no `.htaccess` inside `uploads/`, only the root rewrite `.htaccess`, and each sub-folder has only an `index.html` to block directory listing.

## 2. `uploads/` inventory

| Folder | Files now (types) | Sub-folders | Written by (feature) |
|---|---|---|---|
| `accountant_images/` | 1 (html) | — | No writer found. Legacy (accountant role removed). |
| `addon_images/` | 10 (jpg) | — | Addon marketplace thumbnails that ship with the product. Referenced from the install SQL seed. |
| `admission_form/` | 1 (html) | — | Online admission application form PDF (`admin/Onlineadmission.php` → `sch_settings.online_admission_application_form`). Also read by `Welcome.php`. |
| `admit_card/` | 1 (html) | — | Admit card template images: logo, sign, background (`admin/Admitcard.php`). |
| `alumni_event_images/` | 1 (html) | — | Alumni event photos (`admin/Alumni.php`). |
| `alumni_student_images/` | 1 (html) | — | Alumni photos (`admin/Alumni.php`). |
| `book/` | 3 (2 csv, html) | — | No current writer found. **(Uncertain: probably leftover book-import CSVs.)** |
| `certificate/` | 2 (png, html) | — | Certificate template backgrounds (`admin/Certificate.php`). |
| `communicate/` | 3 (html) | `email_template_images/`, `email_attachments/` | Communicate → Email: template images and attachments (`admin/Mailsms.php`, `models/Messages_model.php`). |
| `front_office/` | 4 (html) | `visitors/`, `complaints/`, `dispatch_receive/` | Front Office attachments (`admin/Visitors.php`, `admin/Complaint.php`, `admin/Dispatch.php`, `admin/Receive.php`, `user/Visitors.php`). |
| `gallery/` | 10 (7 html, 3 png) | `media/`(+`thumb/`), `event_images/`(+`thumb/`), `youtube_video/`(+`thumb/`) | Front CMS media manager and events (`admin/front/Media.php`, `admin/front/Events.php`). |
| `homework/` | 3 (html) | `assignment/`, `daily_assignment/` | Homework attachments and student submissions (`controllers/Homework.php`, `user/Homework.php`). |
| `inventory_items/` | 1 (html) | — | Item stock attachments (`admin/Itemstock.php`, `admin/Item.php`). |
| `librarian_images/` | 2 (png, html) | — | No writer found. Legacy. |
| `marksheet/` | 1 (html) | — | Marksheet template images: header, footer, logo, sign, background (`admin/Marksheet.php`, used by `admin/Examresult.php`). |
| `notice_board_images/` | 1 (html) | — | Notice board attachments (`admin/Notification.php`, `user/Notification.php`). |
| `offline_payments/` | 1 (html) | — | Offline bank-payment receipt uploads from the student panel (`user/Offlinepayment.php`, reviewed in `admin/Offlinepayment.php`). |
| `onlinexam_images/` | 1 (html) | — | Online exam question images (`admin/Onlineexam.php`, `user/Onlineexam.php`). |
| `print_headerfooter/` | 10 (5 jpg, 5 html) | `student_receipt/`, `staff_payslip/`, `online_admission_receipt/`, `online_exam/`, `general_purpose/` | Print Header Footer header images (`admin/Print_headerfooter.php`). |
| `school_content/` | 17 (8 html, 6 png, 3 jpg) | `logo/`(+`app_logo/`), `admin_logo/`, `admin_small_logo/`, `login_image/`, `material/`(+`media/thumb/`) | School logos and backgrounds (`Schsettings.php`), Front CMS logo and favicon (`admin/Frontcms.php`), Download Center content (`admin/Content.php`, `user/Content.php`). |
| `school_expense/` | 1 (html) | — | Expense attachments (`admin/Expense.php`). |
| `school_income/` | 1 (html) | — | Income attachments (`admin/Income.php`). See the bugs in §5. |
| `staff_documents/` | 1 (html) | per-staff `<staff_id>/` created at runtime | Staff documents (resume, joining letter, other) and staff leave documents (`admin/Staff.php`, `models/Staff_model.php`, `admin/Leaverequest.php`). |
| `staff_id_card/` | 9 (5 png, 4 html) | `background/`, `logo/`, `signature/`, `barcodes/`, `qrcode/` | Staff ID card templates (`admin/Staffidcard.php`) plus generated barcodes and QR codes (`Customlib`). |
| `staff_images/` | 4 (2 jpg, png, html) | — | Staff profile photos (`admin/Staff.php`). Also used for chat avatars (`admin/Chat.php`). |
| `staff_timeline/` | 1 (html) | — | Staff timeline attachments (`admin/Timeline.php`). |
| `student_documents/` | 2 (html) | per-student `<student_id>/`, `online_admission_doc/` | Student documents (`Student.php`, `user/User.php`) and online admission documents (`Welcome.php`, `admin/Onlinestudent.php`). |
| `student_id_card/` | 10 (5 png, 5 html) | `background/`, `logo/`, `signature/`, `barcodes/`, `qrcode/` | Student ID card templates (`admin/Studentidcard.php`) plus generated barcodes and QR codes. |
| `student_images/` | 8 (4 jpg, 2 png, 2 html) | `online_admission_image/` | Student, father, mother and guardian photos (`Student.php`, `user/User.php`, `admin/Onlinestudent.php`, `Welcome.php`). Default placeholder images are included. |
| `student_leavedocuments/` | 1 (html) | — | Student leave application attachments (`user/Apply_leave.php`, `admin/Approve_leave.php`). |
| `student_timeline/` | 1 (html) | — | Student timeline attachments (`admin/Timeline.php`, `user/Timeline.php`). |
| `syllabus_attachment/` | 2 (html) | `lacture_video/` (sic) | Lesson-plan topic attachments and lecture videos (`admin/Syllabus.php`, `user/Syllabus.php`). |
| `teacher_images/` | 2 (png, html) | — | Legacy teacher photos (`admin/Teacher.php`, `user/Teacher.php`). |
| `transport_vehicle/` | 1 (jpg) | — | No writer found. Legacy or sample image. |
| `vehicle_photo/` | 1 (html) | — | Transport vehicle photos (`admin/Vehicle.php`). |
| `video_tutorial/` | 3 (html) | `youtube_video/`(+`thumb/`) | Video tutorial thumbnails (`admin/Video_tutorial.php`). |
| `no_image.png` | — | — | Global placeholder image. |

Personal data: `student_*`, `staff_*`, `offline_payments`, `front_office`, `homework` and `communicate/email_attachments` hold personal and possibly sensitive files. Everything is public by URL (the random prefix makes names hard to guess, but they are not access-controlled). Treat the whole `uploads/` tree as PII when backing up or migrating.

## 3. `backup/`

| Path | Purpose |
|---|---|
| `backup/database_backup/` | SQL dumps created from System Settings → Backup (`db_ver_<ver>_<timestamp>.sql`, `controllers/admin/Admin.php:574-592`). Also the list for "Restore" and the Download/Delete actions. Empty in this checkout. |
| `backup/temp_uploaded/` | Where an uploaded `.sql` is stored before restore (`db-<timestamp>.sql`, `Admin.php:534-536`). The files are **not deleted** afterwards. |
| `backup/_tmp/` | Empty. No code reference found. **(Uncertain: probably used by the updater or SaaS tooling.)** |
| `backup/index.html` | Blocks directory listing only. |

**Risk:** these folders sit inside the web root and have no deny rule. A dump contains every credential hash, the plain-recoverable student and parent passwords (see 63 §2), and all personal data. Recommendations:
- Add `Require all denied` (Apache) or a matching nginx `location` block for `/backup/`.
- Clear `temp_uploaded/` after each restore.
- Also note that `downloadbackup` has no RBAC check (see 62 §3.13).

## 4. `temp/` and other scratch directories

| Path | Purpose |
|---|---|
| `temp/` (project root) | Scratch space for **System Update and Addon installs**. `libraries/Auth.php:655-723` downloads the vendor zip to `./temp/<file>`, extracts it, runs `temp/<pkg>/db_import.sql`, recursively copies the package over the code base, and then deletes the temporary files. Empty in this checkout. It must be writable by PHP. |
| `application/tmp/mpdf/` | mPDF font and cache temp directory (`libraries/M_pdf.php:23`). It must be writable. |
| `backend/captcha_images/` | Generated CAPTCHA PNGs. CI's captcha helper removes files older than 300 s. |
| `application/cache/`, `application/logs/` | Standard CI cache and logs. **(Not examined in detail.)** |

## 5. Bugs and observations
- `admin/Vehicle.php:128` deletes old vehicle photos from `uploads/school_income` rather than `uploads/vehicle_photo`, so replaced vehicle photos are never removed. `admin/Notification.php:686` does the same when deleting notice attachments.
- `Schsettings::ajax_applogo` uploads to `./uploads/school_content/logo/app_logo//`. The doubled slash is harmless.
- `Customlib::getFolderPath()` ignores `folder_path` for guests (§1.1).
- Uploaded file names keep the user's original name after `!`. This is fine for display, but names with odd characters may break download links.
- Folders that must be **writable** by the web server: `uploads/**`, `backup/**`, `temp/`, `application/tmp/`, `backend/captcha_images/`, `application/language/` (Language → Add/Delete writes here) and `application/config/license.php` (rewritten by `Admin_Controller::update_ss_routine`).
