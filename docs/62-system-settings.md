# 62 — System Settings

This page covers the **System Settings** menu (`sidebar_menus.id=27`). It lists every page in it, the controller behind each page, and the DB columns each page writes. The biggest part is a field-by-field map of `sch_settings`.

## 1. Menu → controller map

Source: the `sidebar_sub_menus` seed rows for menu 27 in `application/controllers/install/database.sql`.

| # | Menu item | URL | Controller | Privilege checked |
|---|---|---|---|---|
| 1 | General Setting | `schsettings` | `application/controllers/Schsettings.php` | `general_setting` can_view (only on `index()`) |
| 2 | Session Setting | `sessions` | `controllers/Sessions.php` | `session_setting` view/add/edit/delete |
| 3 | Notification Setting | `admin/notification/setting` | `controllers/admin/Notification.php` | `notification_setting` |
| 4 | SMS Setting | `smsconfig` | `controllers/Smsconfig.php` | `sms_setting` |
| 5 | Email Setting | `emailconfig` | `controllers/Emailconfig.php` | `email_setting` |
| 6 | Payment Methods | `admin/paymentsettings` | `controllers/admin/Paymentsettings.php` | `payment_methods` |
| 7 | Print Header Footer | `admin/print_headerfooter` | `controllers/admin/Print_headerfooter.php` | `print_header_footer` |
| 8 | Front CMS Setting | `admin/frontcms` | `controllers/admin/Frontcms.php` | `front_cms_setting` |
| 9 | Roles Permissions | `admin/roles` | `controllers/admin/Roles.php` | `superadmin` |
| 10 | Backup / Restore | `admin/admin/backup` | `controllers/admin/Admin.php::backup` | `backup` |
| 11 | Languages | `admin/language` | `controllers/admin/Language.php` | `languages` (index/create only) |
| 12 | Currency | `admin/currency` | `controllers/admin/Currency.php` | `currency` |
| 13 | Users | `admin/users` | `controllers/admin/Users.php` | `user_status` |
| 13 | Addons | `admin/addons` | `controllers/admin/Addons.php` | `superadmin` |
| 14 | Modules | `admin/module` | `controllers/admin/Module.php` | `superadmin` |
| 15 | Custom Fields | `admin/customfield` | `controllers/admin/Customfield.php` | `custom_fields` |
| 16 | Captcha Setting | `admin/captcha` | `controllers/admin/Captcha.php` | `role_id == 7` in `index()` only |
| 17 | System Fields | `admin/systemfield` | `controllers/admin/Systemfield.php` | `system_fields` |
| 18 | Student Profile Update | `student/profilesetting` | `controllers/Student.php` | `student_profile_update` |
| 19 | Online Admission | `admin/onlineadmission/admissionsetting` | `controllers/admin/Onlineadmission.php` | `online_admission` |
| 20 | File Types | `admin/admin/filetype` | `controllers/admin/Admin.php::filetype` | menu: `superadmin`; controller checks `fees_type` can_view (copy-paste oddity, `Admin.php:905`) |
| 21 | Sidebar Menu | `admin/sidemenu` | `controllers/admin/Sidemenu.php` | `sidebar_menu` |
| 22 | System Update | `admin/updater` | `controllers/admin/Updater.php` | `superadmin` |

> **Security note (applies throughout):** Most controllers check RBAC only in `index()`. The AJAX save endpoints only require a logged-in staff session, because `Admin_Controller` calls `auth->is_logged_in()`. Examples:
> - Every `Schsettings::save*`, `generalsetting` and `ajax_edit*` action.
> - `Language::defoult_language`, `rtl` and `delete`.
> - `Captcha::changeStatus`.
> - `Module::changeStatus`.
> - `Currency::changeactive` and `editprice`.
>
> Any staff account can call these endpoints directly.

## 2. `sch_settings` — the settings row

This is a single-row table (`id=1`) with 180+ columns. The schema is in `install/database.sql:3558`.
- **Read** through `Setting_model::get()` (a subset, returned as an array, with an optional session override), `getSetting()` (almost all columns, returned as an object) and `getSchoolDetail()` (`models/Setting_model.php`). All three `JOIN sessions`, `languages` and `currencies`, so an invalid `session_id`, `lang_id` or `currency` makes them return no row.
- **Written** through `Setting_model::add($data)`, which updates by `id` and writes an audit log entry via `MY_Model::log`.
- Some values are also **cached in the PHP session** at login (`controllers/Site.php:120-160` for staff, `:530-560` for students): date_format, currency, currency_place, currency_format, start_week, timezone, theme, language, is_rtl, superadmin_restriction, base_url/folder_path and WhatsApp settings. Users see changes to these only after they log in again. The exception is where the save action also patches the session, as `generalsetting` and `savebackendtheme` do.

### 2.1 General Setting — `schsettings/index` → POST `schsettings/generalsetting`
View `views/setting/settingList.php`. Controller: `Schsettings.php:229-295`.

| UI field (POST name) | Column | Notes |
|---|---|---|
| School Name (`sch_name`) | `name` | required |
| School Code (`sch_dise_code`) | `dise_code` | the "DISE code" |
| Address (`sch_address`) | `address` | required |
| Phone (`sch_phone`) | `phone` | required |
| Email (`sch_email`) | `email` | required |
| Session (`sch_session_id`) | `session_id` | school's **current academic session** |
| Session Start Month (`sch_start_month`) | `start_month` | |
| Date Format (`sch_date_format`) | `date_format` | see 61 §6 |
| Timezone (`sch_timezone`) | `timezone` | |
| Start Day of Week (`sch_start_week`) | `start_week` | |
| Currency Format (`currency_format`) | `currency_format` | see 61 §7 |
| Currency Symbol Place (`currency_place`) | `currency_place` | `before_number`/`after_number` |
| Base URL (`base_url`) | `base_url` | Used by `Customlib::getBaseUrl()` to build upload URLs. Blank falls back to `base_url()`. |
| File Upload Path (`folder_path`) | `folder_path` | Used by `Media_storage::fileupload()` as the prefix for the upload destination. Blank falls back to `FCPATH`. See 64. |

A wrong `base_url` or `folder_path` breaks every image and upload on the site.

### 2.2 Logo — `schsettings/logo`
View `views/setting/logo.php`. Each logo upload is its own AJAX endpoint:

| Upload | Endpoint | Column | Folder |
|---|---|---|---|
| Print logo | `ajax_editlogo` (`Schsettings.php:54`) | `image` | `uploads/school_content/logo/` |
| Admin logo | `ajax_editadmin_adminlogo` (`:119`) | `admin_logo` | `uploads/school_content/admin_logo/` |
| Admin small logo / favicon | `ajax_editadmin_smalllogo` (`:87`) | `admin_small_logo` | `uploads/school_content/admin_small_logo/` |
| Mobile app logo | `ajax_applogo` (`:297`) | `app_logo` | `uploads/school_content/logo/app_logo/` |

The view also references `schsettings/ajax_schedit` (`logo.php:304`), and that method **does not exist** in the controller (dead code).

### 2.3 Login Page Background — `schsettings/login_page_background` → `add_admin_login_background`
`logo_type=admin_logo` → `admin_login_page_background`. Any other value → `user_login_page_background`. Files go to `uploads/school_content/login_image/` (`Schsettings.php:853-895`).

### 2.4 Backend Theme — `schsettings/backendtheme` → `savebackendtheme`
`theme` ∈ {`white.jpg`, `default.jpg`, `red.jpg`, `blue.jpg`, `gray.jpg`}. See 60 §3.

### 2.5 Mobile App — `schsettings/mobileapp` → `savemobileapp` (`:470`)
`mobile_api_url`, `app_primary_color_code`, `app_secondary_color_code` (student/parent app); `admin_mobile_api_url`, `admin_app_primary_color_code`, `admin_app_secondary_color_code` (staff app).

### 2.6 Student / Guardian Panel — `schsettings/studentguardianpanel` → `studentguardian` (`:501`)

| UI | Column |
|---|---|
| Student Panel Login (checkbox) | `student_panel_login` (0/1) |
| Parent Panel Login (checkbox) | `parent_panel_login` (0/1) |
| Additional student username options (`student_login[]`: `admission_no`, `mobile_number`, `email`) | `student_login` (JSON) |
| Additional parent username options (`parent_login[]`: `mobile_number`, `email`) | `parent_login` (JSON) |
| Allow student to add timeline | `student_timeline` (`enabled`/`disabled`) |

### 2.7 Fees — `schsettings/fees` → `savefees` (`:544`)

| UI | Column |
|---|---|
| Offline Bank Payment in Student Panel | `is_offline_fee_payment` (0/1) |
| Offline Bank Payment Instruction | `offline_bank_payment_instruction` |
| Lock Student Panel If Fees Remaining | `is_student_feature_lock` (0/1). While locked, `Student_Controller` redirects everything to `user/user/fees` (`core/MY_Controller.php`, `check_lock_enabled()`). |
| Fees Payment Grace Period (days) | `lock_grace_period` |
| Print Fees Receipt For (`is_duplicate_fees_invoice[]`: 0=Office, 1=Student, 2=Bank copy) | `is_duplicate_fees_invoice` (CSV) |
| Single Page Fees Print | `single_page_print` |
| Carry Forward Fees Due Days | `fee_due_days` |
| Collect Fees in Back Date | `collect_back_date_fees` |
| Fees Discount (apply discount on collection) | `fees_discount` |

### 2.8 ID Auto Generation — `schsettings/idautogeneration` → `saveidautogeneration` (`:603`)
`adm_auto_insert`, `adm_prefix`, `adm_start_from`, `adm_no_digit`; `staffid_auto_insert`, `staffid_prefix`, `staffid_start_from`, `staffid_no_digit`.

When the prefix, start or digits change, `adm_update_status` / `staffid_update_status` is reset to 0. It goes back to 1 after the next admission (`models/Student_model.php:1035-1041`, `models/Onlinestudent_model.php:255-264`). The digit counts are validated against the start value (`check_admission_digit`, `check_staff_id_digit`).

### 2.9 Attendance Type — `schsettings/attendancetype` → `saveattendancetype` (`:776`) and `savestaffsetting` (`:897`)

| UI | Column / table |
|---|---|
| Attendance type: Day-wise (0) / Period-wise (1) | `attendence_type`. It **also toggles sidebar sub-menus** by key (`student_attendance`, `attendance_by_date` ↔ `period_attendance`, `period_attendance_by_date`). |
| Biometric attendance | `biometric` (0/1) |
| Devices (comma-separated serials) | `biometric_device` |
| Low attendance limit (%) | `low_attendance_limit` |
| Staff attendance schedule per role (entry time from/to, total hours) | table `staff_attendence_schedules` (`StaffAttendaceSetting_model`) |
| Student attendance schedule per class-section / class section times | tables `student_attendence_schedules` and `class_section_times` |

Bug: `savestaffsetting` builds each row with `'role_id' => $class_section`. That variable is left over from the validation loop, so it holds the **last row's** role id rather than the current row's `$role_id` (`Schsettings.php:942`). **Verify this before relying on per-role schedules.**

### 2.10 WhatsApp Settings — `schsettings/whatsappsettings` → `savewhatsappsettings` (`:968`)
There are three channels. Each has an enabled flag (0/1), a mobile number and an optional from/to time window (validated by `time_check`):
- `front_side_whatsapp`, `front_side_whatsapp_mobile`, `front_side_whatsapp_from`, `front_side_whatsapp_to`
- `admin_panel_whatsapp`, `admin_panel_whatsapp_mobile`, `admin_panel_whatsapp_from`, `admin_panel_whatsapp_to`
- `student_panel_whatsapp`, `student_panel_whatsapp_mobile`, `student_panel_whatsapp_from`, `student_panel_whatsapp_to`

### 2.11 Maintenance — `schsettings/maintenance` → `save_maintenance` (`:818`)
Column: `maintenance_mode` (0/1). How it is enforced (`core/MY_Controller.php`):
- `Student_Controller`, `Front_Controller` and `Public_Controller` (the latter only for `site/userlogin`) render `views/maintenance.php` and `exit`.
- The **admin panel stays reachable**, so staff can still log in and turn it off.
- There is a second, **inactive** mechanism: `application/hooks/maintenance_hook.php` together with `config/maintenance_config.php` (`maintenance_mode=FALSE`, IP allow-list). It is not used because `$config['enable_hooks'] = FALSE` (`config/config.php:105`).

### 2.12 Miscellaneous — `schsettings/miscellaneous` → `savemiscellaneous` (`:388`)

| UI | Column |
|---|---|
| Teacher Restricted Mode (class teacher sees only own classes) | `class_teacher` (`yes`/`no`) |
| Superadmin Visibility | `superadmin_restriction` (`enabled`/`disabled`) |
| Online Exam: show "My Question" | `my_question` (0/1) |
| Exam Result on front site | `exam_result` (0/1) |
| Download Admit Card (student panel) | `download_admit_card` (0/1) |
| Scan code type on ID cards | `scan_code_type` (`barcode`/`qrcode`) |
| Event reminder | `event_reminder` (`enabled`/`disabled`) plus `calendar_event_reminder` (days before; saved as 0 when disabled) |
| Staff notification email | `staff_notification_email` |

### 2.13 Columns written outside the Schsettings pages

| Column(s) | Written by |
|---|---|
| `lang_id` | `admin/language/defoult_language` (raw UPDATE) and Front CMS Setting (`Frontcms.php:100-102`) |
| `languages` (JSON) | `admin/language/select_language` / `unselect_language` |
| `currency` | `admin/currency/changeactive` (`Currency_model::update_currency`) |
| `online_admission`, `online_admission_payment`, `online_admission_amount`, `online_admission_instruction`, `online_admission_conditions`, `online_admission_application_form` | `admin/onlineadmission/admissionsetting` (`controllers/admin/Onlineadmission.php:55-105`; the form PDF is stored in `uploads/admission_form/`) |
| `student_profile_edit` | `student/profilesetting` (`controllers/Student.php:2158-2165`) |
| `student_resume_download` | `admin/resume/enable_download_setting` (`controllers/admin/Resume.php:403-409`) |
| `cron_secret_key` | `admin/admin/addCronsecretkey/<id>`, button on the Backup page (`Admin.php:873`). This is a random 25-character key used by `controllers/Cron.php`. |
| System Fields toggles (71 columns). Student: `is_blood_group`, `is_student_house`, `roll_no`, `category`, `religion`, `cast`, `mobile_no`, `student_email`, `admission_date`, `lastname`, `middlename`, `student_photo`, `student_height`, `student_weight`, `measurement_date`, `father_*`, `mother_*`, `guardian_*`, `current_address`, `permanent_address`, `route_list`, `hostel_id`, `bank_account_no`, `ifsc_code`, `bank_name`, `national_identification_no`, `local_identification_no`, `rte`, `previous_school_details`, `student_note`, `upload_documents`, `student_barcode`. Staff: `staff_designation`, `staff_department`, `staff_last_name`, `staff_father_name`, `staff_mother_name`, `staff_date_of_joining`, `staff_phone`, `staff_emergency_contact`, `staff_marital_status`, `staff_photo`, `staff_current_address`, `staff_permanent_address`, `staff_qualification`, `staff_work_experience`, `staff_note`, `staff_epf_no`, `staff_basic_salary`, `staff_contract_type`, `staff_work_shift`, `staff_work_location`, `staff_leaves`, `staff_account_details`, `staff_social_media`, `staff_upload_documents`, `staff_barcode` | `admin/systemfield/changeStatus` (`Systemfield.php`, one `if` per field; `setting_model->add` at `:503`). Turning a field off also disables it in the online admission form (`onlinestudent_model->addformfields`) and in the student profile edit list (`student_edit_field_model`). |
| `image` | Normally written by Logo → print logo (§2.2). **Legacy bug:** `Student::doupload($id)` (`controllers/Student.php:1890-1904`) saves a *student* photo as `uploads/student_images/<id>.jpg` and then calls `setting_model->add(['id'=>$id,'image'=>...])`. For student id 1 this would overwrite the school print logo. It is probably unreachable from the current UI. |
| `time_format`, `is_rtl`, `currency_symbol`, `is_active`, `saas_key` | Not writable from the UI. They are installer or SaaS values. `currency_symbol` has in practice been superseded by `currencies.symbol`. |

## 3. Other settings pages

### 3.1 Sessions — `controllers/Sessions.php`
Plain CRUD on `sessions (id, session e.g. "2024-25", is_active)`.
- The **school's current session** is `sch_settings.session_id`, set in General Setting.
- Each user can temporarily view another session through the header "Current Session" modal → `admin/admin/updateSession`. This stores `session_array` in the PHP session, and `Setting_model::get()` then uses it in place of the school default (privilege `quick_session_change`).

### 3.2 Roles & Permissions — `controllers/admin/Roles.php`
- Tables: `roles (name, is_system, is_superadmin, is_active)`, `permission_group` (modules), `permission_category` (features, with `enable_view/add/edit/delete`) and `roles_permissions (role_id, perm_cat_id, can_*)`.
- `permission/<role_id>` shows the permission matrix, and `savecheck` saves it.
- `Rbac::hasPrivilege()` returns `true` whenever the logged-in role **name** is `Super Admin` (`libraries/Rbac.php:22-29`). Every other role is checked against `roles_permissions`.

### 3.3 Modules — `controllers/admin/Module.php` (view `views/setting/permission.php`)
- `changeStatus` sets `permission_group.is_active`, which enables or disables a whole module for staff. The sidebar and dashboard hide inactive modules through `module_lib->hasActive()`.
- `changeStudentStatus` and `changeParentStatus` toggle the same per module for the student and parent panels (`Module_model`).

### 3.4 Custom Fields — `controllers/admin/Customfield.php`
- Table `custom_fields (name, belong_to [students|staff], type, bs_column, validation, field_values, show_table, visible_on_table, weight, is_active)`. `updateorder` changes the weight.
- Values live in `custom_field_values`. The list of field types comes from `config/custom_filed-config.php`.

### 3.5 System Fields — `controllers/admin/Systemfield.php`
Toggles which built-in student and staff fields are shown in forms, lists and reports (see §2.13).

### 3.6 Print Header Footer — see 60 §9.

### 3.7 Captcha — see 60 §10. Table `captcha (name, status)` covers the forms `userlogin`, `login`, `admission`, `complain` and `contact_us`.

### 3.8 Sidebar Menu — see 60 §2.2.

### 3.9 Users — `controllers/admin/Users.php`
Lists students, parents and staff, and enables or disables logins:
- `changeStatus` sets `users.is_active` for students and parents.
- For staff, it sets `staff.is_active` through `staff_model->update`.

### 3.10 Adminuser — `controllers/admin/Adminuser.php` (legacy)
Maintains an `admin` table through `Admin_model`. **That table is not in the install schema**, the controller is not in the menu and it performs no RBAC checks. It looks like dead code from an early version. Consider removing it.

### 3.11 Email / SMS / Notification / Payment (brief — see their own docs)
- **Email Setting** (`Emailconfig.php`) → table `email_config (email_type [sendmail|smtp|aws_ses per `Customlib::getMailMethod()`], smtp_server, smtp_port, smtp_username, smtp_password, ssl_tls, smtp_auth, api_key, api_secret, region, is_active)`. Credentials are stored in plain text.
- **SMS Setting** (`Smsconfig.php`) has one action per gateway: clickatell, twilio, custom, msgnineone, smscountry, textlocal, bulk_sms, mobireach, nexmo, africastalking and smseg. They write to table `sms_config (type, name, api_id, authkey, senderid, username, url, password, is_active)`.
- **Notification Setting** (`admin/notification/setting`) writes table `notification_setting`, one row per event `type`. Each row has mail, SMS and push toggles, recipient flags (student, guardian, staff), subject, `template_id` (DLT) and the template text.
- **Payment Methods** (`Paymentsettings.php`) has one action per gateway: paypal, stripe, payu, twocheckout, ccavenue, paystack, instamojo, razorpay, paytm, midtrans, pesapal, ipayafrica, flutterwave, jazzcash, billplz, sslcommerz, walkingm, mollie, cashfree, payfast, toyyibPay, skrill, payhere and onepay. They write table `payment_settings`. `setting` picks the active gateway, and `payment_gateway_config` sets the processing-fee `charge_type`/`charge_value`.

### 3.12 File Types — `admin/admin/filetype` → `addfiletype` (`Admin.php:903-955`)
- Table `filetypes` (one row) holds the upload whitelist: `file_extension`, `file_mime`, `file_size`, `image_extension`, `image_mime` and `image_size` (bytes).
- The upload validators in many controllers check against it.
- The seed list includes `apk`, `svg`, `zip`, `rar`, `7z` and `mdb`. Consider trimming it. See 64.

### 3.13 Backup / Restore — `admin/admin/backup` (`Admin.php:518-652`, view `views/admin/backup.php`)

| Action | How |
|---|---|
| Create backup | POST `backup=backup`. Runs CI `dbutil->backup()` (txt format, DROP and INSERT statements) and writes `./backup/database_backup/db_ver_<appversion>_<Y-m-d_H-i-s>.sql`. |
| List backups | Scans `./backup/database_backup/`. |
| Download | `admin/admin/downloadbackup/<file>` (`:722`). **No RBAC check.** |
| Delete | `admin/admin/dropbackup/<file>` (`:731`). Needs `backup` can_delete. |
| Restore from list | POST `backup=restore` with `filename`. The file is read line by line, and each statement ending in `;` runs through a fresh `mysqli_connect('localhost', ...)`. The host is **hard-coded to `localhost`**, errors are collected but never shown, and `filename` is not sanitized. |
| Upload and restore | POST `backup=upload` with a `.sql` file. It must be `application/octet-stream` and smaller than 100 MB (`handle_upload`, `:833`). The file is saved to `./backup/temp_uploaded/db-<ts>.sql` and executed the same way. |
| Cron secret key | `addCronsecretkey` (§2.13). |

Operational advice:
- The restore does not wrap the statements in a transaction. A failure part-way through leaves a partly restored DB.
- Backups contain every password hash and all personal data. **Nothing stops the web server from serving `backup/database_backup/*.sql`** apart from the file name being hard to guess (there is only an `index.html`, no `.htaccess`). Add a deny rule or move backups outside the web root.

### 3.14 System Update and Addons
- `Updater.php` (`checkup`) and `Addons.php` download vendor packages into `./temp/`, unzip them, copy them over the code base and import `db_import.sql` (`libraries/Auth.php:655-723`).
- Only super admins should have access. Take a full file and DB backup first.
