# 52 — External Integrations & APIs

Audience: developers. This file covers:
- every machine-facing or public endpoint in this code base (mobile bootstrap, biometric device, webhooks, cron, public AJAX);
- the storage layer;
- live-class addons;
- an inventory of every external service the code talks to.

Paths are relative to `application/`. **No secrets are reproduced.** Where a credential is hard-coded, only its location is given.

Related docs:
- [50-student-parent-portal.md](50-student-parent-portal.md)
- [51-communications-email-sms-push.md](51-communications-email-sms-push.md)
- [32-payment-gateways.md](32-payment-gateways.md)

---

## 1. Integration inventory

"Direction": **out** = this app calls the service; **in** = the service calls this app.

| Service | Purpose | Library / file | Config location (names only) | Direction | Auth method |
|---|---|---|---|---|---|
| SMTP server | outbound email | `libraries/Mailer.php` (PHPMailer 6, `libraries/PHPMailer/`, `third_party/PHPMailer/`) | table `email_config`: `email_type='smtp'`, `smtp_server`, `smtp_port`, `ssl_tls`, `smtp_auth`, `smtp_username`, `smtp_password`, `smtp_email` | out | SMTP AUTH (plaintext password in DB) |
| PHP `mail()` | outbound email fallback | `Mailer.php` | `email_config.email_type` = other; From = `sch_settings.email` | out | none |
| AWS SES | outbound email | `libraries/Aws_mail.php` (AWS SDK in `third_party/omnipay/vendor/aws`) | `email_config`: `email_type='aws_ses'`, `api_key`, `api_secret`, `region`, `smtp_username` (sender) | out | AWS access key and secret (plaintext in DB) |
| Clickatell | SMS | `libraries/Clickatell.php` | `sms_config` type `clickatell`: `api_id` | out | `Authorization` header token |
| Twilio | SMS | `libraries/Twilio.php` | `sms_config` type `twilio`: `api_id` (SID), `password` (token), `contact` | out | HTTP Basic |
| MSG91 | SMS (India, DLT) | `libraries/Msgnineone.php` | type `msg_nineone`: `authkey`, `senderid`; DLT id = `notification_setting.template_id` or the SMS template id | out | `authkey` header |
| SMSCountry | SMS | `libraries/Smscountry.php` | type `smscountry`: `authkey`, `api_id` (token), `senderid`, `username`, `password` | out | HTTP Basic |
| Textlocal | SMS | `libraries/Textlocalsms.php` | type `text_local`: `username`, `password` (hash), `senderid` | out | username + hash params |
| BulkSMS | SMS | `libraries/Bulk_sms_lib.php` | type `bulk_sms`: `username`, `password` | out | HTTP Basic |
| MobiReach (BD) | SMS | `libraries/Mobireach_lib.php` | type `mobireach`: `authkey`, `senderid`, `api_id` | out | credentials in GET query |
| Vonage / Nexmo | SMS | `libraries/Nexmo_lib.php` | type `nexmo`: `api_id` (key), `authkey` (secret), `senderid` | out | key/secret in POST body |
| Africa's Talking | SMS | `libraries/Africastalking_lib.php` | type `africastalking`: `username`, `api_id`, `senderid` | out | `Apikey` header |
| SMS Smart Egypt | SMS | `libraries/Smseg_lib.php` | type `smseg`: `url`, `username`, `password`, `senderid` | out | credentials in GET query |
| Custom SMS | SMS (stub you must implement) | `libraries/Customsms.php` | type `custom` (only `name`); edit the PHP class | out | n/a |
| Firebase Cloud Messaging (HTTP v1) | push to the vendor mobile apps | `libraries/Pushnotification.php` (google/auth from `third_party/omnipay/vendor/google`) | **hard-coded** project URL (`Pushnotification.php:18`); key file `third_party/firebase_notification_key.json` (secret, committed); device tokens `students.app_key`, `students.parent_app_key` | out | OAuth2 service-account JWT → bearer token |
| Smart School mobile API (separate QDOCS product) | backend for the Android/iOS apps | *not in this repo*; bootstrap via `controllers/App.php` | `sch_settings.mobile_api_url`, `admin_mobile_api_url`, `app_primary_color_code`, `app_secondary_color_code`, `admin_app_*_color_code`, `app_logo` | in (app → `/app`) | none on `/app` |
| QDOCS licence / update servers | purchase-code validation, updater, addon checks, Android app registration | `libraries/Auth.php` (`app_update`, `andapp_update`, `andapp_validate`, `addon_update_check`, `multiupdate`), `controllers/admin/Updater.php`, `Addons.php` | URLs are **encrypted constants** `DEBUG_SYSTEM_*` in `config/constants.php:17-33`, decrypted by `Enc_lib::dycrypt`; `config/license.php` (`SSLK`) | out | Envato purchase code + email + `base_url` in POST; TLS verification disabled (`CURLOPT_SSL_VERIFYPEER=0`) |
| Envato | purchase-code help links only | `views/setting/mobileapp.php` | — | — | — |
| Eminent ERP SaaS API | SaaS resource quotas (students/staff/storage) | `libraries/ResourceQuota.php` (`https://eminenterp.com/api/user/resource-quota`), `libraries/SaasValidation.php` | `config/saas-config.php` (`saas_enabled`, …); key from `session.admin.saas_key` | out | `X-API-KEY` header |
| Zoom | live classes (addon) | addon not present. Stray test method `App::zoom()` | Zoom addon settings (addon tables) | out | `App::zoom` uses a **hard-coded bearer token** (`controllers/App.php:59`) |
| Google Meet | live classes (addon) | addon not present | addon | out | — |
| Amazon S3 | file storage for the Online Course addon | `libraries/Aws3.php` | `course_model->getAwsS3Settings()`: `api_key`, `api_secret`, `region`, `bucket_name` (Online Course addon table) | out | AWS key/secret; presigned GET URLs (+30 min) |
| Google Maps JS | pickup-point map (admin) | `views/admin/pickuppoint/index.php:14` | **API key hard-coded in the view** | out (browser) | API key |
| Google Translate v2 | bulk auto-translate language phrases | `controllers/admin/Language.php:512-513` | `$apiKey = ''` hard-coded empty, so the feature is non-functional until you edit the code | out | API key in the query string |
| WhatsApp (`wa.me`) | click-to-chat buttons | `views/layout/header.php:235,310`, `views/layout/student/header.php:221,288`, front theme | `sch_settings.front_side_whatsapp*`, `admin_panel_whatsapp*`, `student_panel_whatsapp*` (`controllers/Schsettings.php::whatsappsettings`) | out (browser link) | none |
| smart-school.in | placeholder images on the student dashboard; changelog link | `views/user/dashboard.php:103…368`, `views/admin/updater/index.php:92` | — | out (browser) | — |
| Biometric attendance devices | push attendance punches | `controllers/Biometric.php` | `sch_settings.biometric` (on/off), `biometric_device` (comma list of serials) | **in** | device serial number in the JSON body |
| Instamojo webhook | payment notification | `controllers/Webhooks.php` | Instamojo `salt` (intended) | **in** | HMAC-SHA1 `mac` (broken, §5) |
| Payment gateways (about 25) | online fees and admission fees | `controllers/user/gateway/*`, `controllers/onlineadmission/*`, `controllers/gateway_ins/*`, `libraries/Paymentgateway.php`, … | `payment_settings` table | in/out | see [32-payment-gateways.md](32-payment-gateways.md) |
| Cron / scheduler | recurring jobs | `controllers/Cron.php` | `sch_settings.cron_secret_key` | **in** | secret in the URL path |
| Google Authenticator 2FA | admin and user 2FA (addon) | addon controller `gauthenticate` (not present) | module `google_authenticator` | — | — |

---

## 2. Mobile app and API

### 2.1 Finding: the real mobile API is a separate product (confirmed)
- No controller in this repo implements the student, parent or staff app API (login tokens, timetable JSON, and so on). The only JSON bootstrap is `App.php`.
- `students.app_key` and `students.parent_app_key` (FCM device tokens) are **read** here (`Mailsmsconf`, `Mailsms`, `admin/Notification`) but **never written** by any code in this repo (grep for `app_key' =>` finds only reads). That implies the separate mobile API writes them into the same database.
- The admin UI (**System Settings → Mobile App**, `Schsettings::mobileapp`/`savemobileapp`, `controllers/Schsettings.php:455-485`, view `views/setting/mobileapp.php`) asks for:
  - a "User Mobile App API URL" (`mobile_api_url`) and an "Admin Mobile App API URL" (`admin_mobile_api_url`);
  - an Envato purchase code for the Android app, validated against QDOCS servers via `Auth::andapp_validate()`/`andapp_update()`.
- Conclusion: the mobile apps discover the separately deployed API through `/app`.

### 2.2 `POST /app`: user app bootstrap (`controllers/App.php:17-44`)
- Class `App extends MY_Controller`. **No authentication.**
- Only POST is accepted; any other method gets `405 {"error":"Method Not Allowed"}`. The request body is ignored.
- Response `200 application/json`:

```json
{
  "url": "<sch_settings.mobile_api_url>",
  "site_url": "<site_url()>",
  "app_logo": "<sch_settings.app_logo>",
  "app_primary_color_code": "#......",
  "app_secondary_color_code": "#......",
  "lang_code": "<languages.short_code of default language>",
  "app_ver": "7.1.0",
  "languages": [ { "id": "...", "language": "...", "short_code": "...", "...": "..." } ]
}
```

- `app_ver` is hard-coded in `Customlib::getAppVersion()` (`libraries/Customlib.php:944-949`, "Build: 250225").
- `languages` holds the full `languages` rows for the IDs in `sch_settings.languages` (`models/Setting_model.php:104-113`).

### 2.3 `POST /app/admin`: staff app bootstrap (`App.php:76-103`)
Same shape, but `url` = `admin_mobile_api_url` and the colours come from `admin_app_primary_color_code` / `admin_app_secondary_color_code`.

### 2.4 `GET /app/zoom` (`App.php:46-74`): dev leftover, remove it
- Unauthenticated. It calls `https://api.zoom.us/v2/users?status=active&page_size=30&page_number=1` with a **hard-coded Zoom JWT bearer token** (`App.php:59`) and echoes the raw response.
- If that token is valid, anyone can list the users of the Zoom account it belongs to. It is presumably the vendor's, and most likely expired, since Zoom JWT apps are deprecated.
- **Treat the token as leaked and delete the method.**

### 2.5 `admin/api_test` (`controllers/admin/Api_test.php`)
An `Admin_Controller` dev stub that calls `ResourceQuota::getStaffLimit()`. That method does not exist in `libraries/ResourceQuota.php`, so it fatals. Remove it.

---

## 3. Biometric device API: `controllers/Biometric.php`

- **URL:** `POST /biometric` (`Biometric::index`). `Biometric extends MY_Controller`, so there is no session auth.
- **Enabled when:** `sch_settings.biometric` is truthy.
- **Auth:** the request's `serial_number` must appear in `sch_settings.biometric_device` (a comma-separated list, trimmed). This is the only credential. It is sent in the clear and is usually printed on the device.
- **Request:** a raw JSON body (read from `php://input`):

```json
{
  "serial_number": "DEVICE123",
  "user_id": "<students.admission_no or staff.employee_id>",
  "t": "2025-02-25 08:01:33"
}
```

- **Processing:**
  1. `Student_model::biometric_attendance($user_id)` (`models/Student_model.php:2104-2111`) runs a `UNION` of staff (`employee_id = user_id`) and active current-session students (`admission_no = user_id`). If an employee id and an admission number collide, the staff row wins (`row()` takes the first).
  2. **Staff:** it inserts `staff_attendance {date: date(t), staff_id, staff_attendance_type_id: '', biometric_attendence: 1, created_at: t, biometric_device_data: <raw body>}`. It is only inserted if there is no row for that date (`models/Staffattendancemodel.php:188-199`).
  3. **Student:** `Stuattendence_model::onlineattendence()` (`models/Stuattendence_model.php:73+`). The first punch of the day sets the attendance type from `student_attendence_schedules` using the **server's current time** (not `t`), stores `in_time`, and fires `mailsms('student_present_attendence')`. A second punch sets `out_time` and may recompute the type.
- **Response** (always HTTP 200 once past the method check):

| Case | Body |
|---|---|
| not POST | `400 {"status":400,"message":"Bad request."}` |
| empty or invalid JSON | `{"status":200,"message":"No Parameter Found"}` |
| inserted | `{"status":200,"message":"Attendance submitted"}` |
| no schedule configured | `{"status":200,"message":"Attendance setting not configured, or contact to admin"}` |
| already recorded | `{"status":200,"message":"Attendance already submitted"}` |
| biometric disabled, unknown serial, unknown user | **empty body** (no `else` branches) |

- **Suspected bugs** (from reading the code; not runtime-tested):
  - The UNION's column names come from the staff SELECT, and **`class_section_id` and `staff_role` are not selected**. The controller still passes `$record_data->class_section_id` (student) and `$record_data->staff_role` (staff) (`Biometric.php:51,62`). Both are undefined, so they are `null`. For students, the schedule lookup `getAttendanceTypeByClassAndSectionTime(null, time)` should then never match, which means student punches probably always return "Attendance setting not configured". Staff punches are stored with an empty attendance type.
  - The device timestamp `t` is used for `date` and `created_at`, but the attendance *type* uses server time.
  - The staff return value is `true/false`, which the controller compares with `1/2/0`, so `false` reads as "already submitted".
- **Hardening:** replace the serial check with a per-device secret or HMAC, return explicit errors, and rate-limit.

---

## 4. Cron endpoint

`GET /cron/<cron_secret_key>` runs the backup, fee reminders, event reminders and scheduled messages. The full details and quirks are in [51 §7](51-communications-email-sms-push.md#7-scheduled-messages-and-other-cron-jobs-controllerscronphp). Security notes:
- The key travels in the URL, so it lands in access logs.
- `/cron/schedulesmsemails/<anything>` runs without any key check.
- `autobackup` writes full SQL dumps into `./backup/database_backup/` under the web root.

---

## 5. Webhooks: `controllers/Webhooks.php`

- `POST /webhooks/insta_webhook`. It is registered as Instamojo's `webhook` URL when a payment request is created (`controllers/user/gateway/Instamojo.php:68`).
- `Webhooks extends CI_Controller`, not `MY_Controller`, so no models are autoloaded (`config/autoload.php:130` has an empty model list). **The first line, `$this->paymentsetting_model->insta_webhooksalt()`, therefore fatals.** Neither the model nor the method `insta_webhooksalt()` exists anywhere in the repo.
- Even if it ran, the "Credit" and "failed" branches are empty comments, and the PHP version check is wrong (`$major >= 5 and $minor >= 4` is false on PHP 8.0–8.3).
- Net effect: Instamojo webhooks always get a 500. Payment completion relies only on the browser redirect back to the gateway controller.

---

## 6. Public (unauthenticated) endpoints worth knowing

| URL | Controller | Returns / does | Concern |
|---|---|---|---|
| `POST /app`, `POST /app/admin` | `App` | mobile bootstrap JSON | information disclosure only (API URLs) |
| `GET /app/zoom` | `App` | proxies a Zoom API call with a hard-coded token | leaked credential |
| `POST /biometric` | `Biometric` | attendance ingest | weak auth (serial) |
| `POST /webhooks/insta_webhook` | `Webhooks` | fatal error | broken |
| `GET /cron/<key>`, `/cron/schedulesmsemails/x` | `Cron` | jobs | the second has no key check |
| `GET /common/parents` | `Common::parents` (`controllers/Common.php:16-36`) | **mass UPDATE** of `students.parent_id` from `users.childs` | unauthenticated write, a migration leftover |
| `POST /common/getStudentClass` (`clschg`) | `Common` (`Common.php:73-106`) | sets `session['student']['student_id']` and `current_class` to any enrolment | **impersonation**: see [50 §9.1](50-student-parent-portal.md#91-identity-switching-without-an-ownership-check-high) |
| `POST /common/getStudentSessionClasses`, `/common/getSudentSessions`, `/common/getAllSession`, `POST /common/updateSession` | `Common` | session/class pickers (HTML/JSON) | `getAllSession` lists all academic sessions to anyone |
| `GET /welcome/getSections?class_id=` | `Welcome::getSections` | sections JSON | low |
| `GET/POST /welcome/getstudentexam?admission_no=` | `Welcome` (`Welcome.php:1367-1372`) | JSON list of the student's exams **with first, middle and last name, roll no, class and section** | enumerate names by admission number, even when the public exam-result page is disabled (no `exam_result` setting check here) |
| `POST /examresult` (`admission_no`, `exam_id`) | `Welcome::examresult` | public marks lookup | admission number alone is enough (no DOB); gated in the view by `sch_settings.exam_result` |
| `POST /welcome/checkadmissionstatus` (`refno`, `student_dob`) | `Welcome` | sets `session.validlogin` for editing an online admission | brute-forceable (no captcha) |
| `POST /welcome/submitadmission` (`checkterm`, `admission_id`) | `Welcome` (`Welcome.php:1276-1306`) | marks **any** online admission as submitted and triggers the `online_admission_form_submission` email/SMS | no check against `session.validlogin`: IDOR plus notification spam |
| `GET /welcome/download/{id}` | `Welcome` | admission form PDF | — |
| `POST /welcome/loadCaptcha` | `Welcome` | captcha HTML (`guest_login_signup`) | — |
| `POST /welcome/changeCurrencyFormat` | `Welcome` | if a `student` session exists, updates `users.currency_id` for it | — |
| `GET /site/share/{enc}`, `/site/download_content/{share}/{enc}` | `Site` | public Download-Center share links (ids encrypted with `Enc_lib`) | expiry enforced by `sharecontent_model->checkvalid` |
| `GET /site/refreshCaptcha` | `Site` | new captcha image HTML | — |

Online admission and the front CMS are documented elsewhere. They are listed here only because they are public.

<a id="captcha"></a>
### 6.1 Captcha
- Library: `libraries/Captchalib.php`, built on CI's `captcha_helper`.
  - Images go to `backend/captcha_images/` (these must be writable **and** web-served). The font is `system/fonts/texb.ttf`. Each word has 6 characters and expires after 300 seconds.
  - The word is stored in `session.captchaCode` and compared case-sensitively by `check_captcha()` (`Site.php:607-615`, `Welcome.php:1218`).
- Toggle table `captcha` rows: `userlogin`, `login`, `admission`, `complain`, `contact_us`. All are disabled (0) by default. `guest_login_signup` is queried by `Welcome::loadCaptcha` but is not seeded.
- Admin UI: `admin/captcha`. `index` is limited to super-admin (`role_id 7`), but **`admin/captcha/changeStatus` has no role check**, so any logged-in staff member can switch captchas off.
- `generate_captcha()` needs GD. If it fails, `captchaCode` becomes `""` and every submission fails the `required` rule.

---

## 7. Storage

<a id="media-storage"></a>
### 7.1 `libraries/Media_storage.php`: local disk only
Despite the name, it only handles the local filesystem. The base path is `customlib->getFolderPath()`, which comes from `sch_settings.folder_path` (falling back to `FCPATH`) to support multi-branch setups.

| Method | Behaviour |
|---|---|
| `fileupload($field, $dir)` | moves `$_FILES[$field]` to `<folder_path><dir><time>-<uniqid(rand)>!<original name>` and returns the stored name. **It does not validate anything**: callers must |
| `filedownload($name, $dir)` | `file_get_contents(<folder_path><dir>/<name>)` + `force_download()` with the part after `!` as the download name. There is no path normalisation. Callers pass DB values or URI segments (for example `User::timeline_download` uses `uri->segment(4)`; `Content::download` uses `segment(7)`) |
| `fileview($name)` | the display name (the part after `!`) |
| `getImageURL($path)` | `getBaseUrl()` + path + cache buster |
| `filedelete($name, $dir)` | `unlink` if the file exists |

Main upload directories are under `uploads/`:
- `student_documents/<id>/`, `student_timeline/`, `student_leavedocuments/`, `homework/assignment/`, `onlinexam_images/`
- `communicate/email_attachments/`, `communicate/email_template_images/`, `notice_board_images/`
- `school_content/material/`, `front_office/visitors/`, `offline_payments/`, `student_images/`, `staff_*`, …

**No `.htaccess` inside `uploads/` prevents script execution.** See [50 §9.4](50-student-parent-portal.md#94-file-uploads).

### 7.2 `libraries/Aws3.php`: S3 (Online Course addon only)
- Uses the AWS SDK from `third_party/omnipay/vendor/autoload.php`.
- Settings come from `course_model->getAwsS3Settings()` (`region`, `api_key`, `api_secret`, `bucket_name`). `course_model` and its table belong to the **Online Course addon, which is not in this snapshot**, so loading `Aws3` here would fatal.
- Methods:
  - `uploadFile($key, $tmpPath)`: `putObject`
  - `generateUrl($key)`: presigned `GetObject`, valid for 30 minutes
- No core module uses it. `Media_storage` never delegates to S3.

---

## 8. Live classes (Zoom / Google Meet)

- Both are **commercial addons**. Their controllers, models and views are not in this repo. What remains are hooks:
  - Menu and permission maps: `helpers/menu_helper.php:328-334` has `gmeet_live_classes → gmeet{timetable,meeting,class_report,meeting_report,index}` and `zoom_live_classes → conference{…}`.
  - Student sidebar links `user/conference` and `user/gmeet` (`views/layout/student/header.php:417-423`). These are shown only when `module_lib->hasModule('zoom_live_classes'|'gmeet_live_classes')` and the module is active, the student permission `live_classes` / `gmeet_live_classes` is on, and `auth->addonchk('sszlc'|'ssglc')` passes.
  - Notification events `online_classes` and `online_meeting` (`config/mailsms.php`) with ready-made senders `Smsgateway::sentOnlineClassStudentSMS`, `sentOnlineMeetingStaffSMS`, `sentOnlineClassStudentNotification` and `Mailgateway::sentOnlineClassStudentMail`, `sentOnlineMeetingStaffMail`. They have no seed rows in `notification_setting`, so the addon installer presumably adds them.
- Licence gate: `Auth::addonchk()` has been neutralised with an early `return true;` (`libraries/Auth.php:888-890`). The encrypted `addon_prod`/`addon_ver` check below it is dead code. Any addon files dropped in would therefore run unlicensed. Worth knowing for compliance.
- `App::zoom()` is an unrelated leftover (§2.4).
- Addon product codes seen in code:
  - `sszlc`: Zoom live classes
  - `ssglc`: Google Meet live classes
  - `ssoclc`: Online Course
  - `ssabp`: "all bundle"

---

## 9. Security summary for this area

| Severity | Issue | Location |
|---|---|---|
| Critical | Hard-coded Zoom bearer token in an unauthenticated endpoint | `controllers/App.php:46-74` |
| Critical | Firebase service-account key committed in the web app tree | `application/third_party/firebase_notification_key.json` |
| High | Unauthenticated session impersonation via `common/getStudentClass` (likely) | `controllers/Common.php:73-106` |
| High | Unauthenticated mass UPDATE via `common/parents` | `controllers/Common.php:16-36` |
| High | Google Maps API key hard-coded in a view | `views/admin/pickuppoint/index.php:14` |
| Medium | Biometric auth is the device serial only; silent failures | `controllers/Biometric.php` |
| Medium | `welcome/getstudentexam` and `examresult` enumerate students by admission number | `controllers/Welcome.php:1321-1372` |
| Medium | `welcome/submitadmission` IDOR plus notification trigger | `controllers/Welcome.php:1276-1306` |
| Medium | Cron key in the URL; `schedulesmsemails` without a key; DB dumps under the web root | `controllers/Cron.php` |
| Medium | SMTP, SMS and AWS credentials stored in plaintext in DB tables; licence calls disable TLS verification | `email_config`, `sms_config`; `libraries/Auth.php` |
| Low | Instamojo webhook fatals | `controllers/Webhooks.php` |
| Low | `admin/api_test` fatals; `admin/captcha/changeStatus` has no role check | |
| Info | `Auth::addonchk()` always true | `libraries/Auth.php:888-890` |
