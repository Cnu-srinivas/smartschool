# 51 — Communications: Email, SMS, Push

Audience: developers. Scope:
- the **Communicate** module (`controllers/admin/Mailsms.php`)
- email and SMS gateway configuration (`controllers/Emailconfig.php`, `controllers/Smsconfig.php`)
- event-triggered notifications (`libraries/Mailsmsconf.php`, `config/mailsms.php`, table `notification_setting`)
- the transport libraries (Mailer/PHPMailer/AWS SES, the SMS providers, Firebase push)
- scheduled delivery (`controllers/Cron.php`)

Paths are relative to `application/`. **No secrets are reproduced here.** Where the code contains credentials, the doc only notes where they are.

---

## 1. Architecture at a glance

```
                ┌─────────────────────── admin/Mailsms (manual: group / individual / class / birthday, now or scheduled)
                │                          ├─ email → Mailer::compose_mail()
                │                          ├─ sms   → Smsgateway::sendSMS()
                │                          └─ push  → Pushnotification::send()
 triggers ──────┤
                │                          ┌─ Mailgateway::* → Mailer::send_mail()/send_mail_marksheet()
                └─ business events ──► Mailsmsconf::mailsms($event, $details) ── Smsgateway::sent*SMS() → provider lib
                   (fees, attendance,      (reads notification_setting)           Smsgateway::sent*Notification() → Pushnotification
                    homework, exams,...)

 Cron  /cron/<cron_secret_key>  → autobackup, feereminder (event), eventreminder (email), schedulesmsemails (scheduled manual msgs)
```

Transport libraries:

| Channel | Library | Backend |
|---|---|---|
| Email | `libraries/Mailer.php` | PHPMailer 6 (`libraries/PHPMailer/` and `third_party/PHPMailer/`). `email_type` is `smtp`, `aws_ses` (via `libraries/Aws_mail.php`), or anything else = PHP `mail()` |
| SMS | `libraries/Smsgateway.php` | one active provider row in `sms_config`, dispatched to the per-provider libraries (§5) |
| Push | `libraries/Pushnotification.php` | Firebase Cloud Messaging HTTP v1, service-account JSON (§6) |

`libraries/QDMailer.php` is an **empty stub** (a class with an empty constructor). It is loaded by `MY_Controller` and `Front_Controller` but does nothing.

---

## 2. Communicate module: `controllers/admin/Mailsms.php`

Extends `Admin_Controller`. The constructor loads `smsgateway` and `mailsmsconf`. Loading `mailsmsconf` also loads `mailgateway`, which loads `mailer`; `mailer` then sets `$CI->mail_config` to the active `email_config` row. `$this->send_through` comes from `config/mailsms.php` (`sms`, `push`).

### 2.1 Screens (RBAC-checked)

| URL | Privilege | Purpose |
|---|---|---|
| `admin/mailsms/index` | `email_sms_log:can_view` | log of sent messages (`messages` table) |
| `admin/mailsms/schedule` | `schedule_email_sms_log:can_view` | scheduled messages |
| `admin/mailsms/compose` | `email:can_view` | Send Email form: tabs Group / Individual / Class / Today's Birthday. Also lists today's birthdays (students + staff) |
| `admin/mailsms/compose_sms` | `sms:can_view` | Send SMS form, same tabs. "Send through" is SMS and/or Mobile App (push) |
| `admin/mailsms/email_template`, `add_/edit_/update_/delete_email_template` | `email_template:*` | email templates with attachments (`uploads/communicate/email_template_images/`) |
| `admin/mailsms/sms_template`, `add_/edit_/update_/delete_sms_template` | `sms_template:*` | SMS templates |
| `admin/mailsms/edit_schedule/{id}` | `schedule_email_sms_log:can_edit` | edit a scheduled message |
| `admin/mailsms/delete_schedule` (POST `message_id`) | `schedule_email_sms_log:can_delete` | |

### 2.2 AJAX send endpoints (no individual RBAC check; `Admin_Controller` login only)

All of these return JSON: `{"status":0,"msg":"<text>"}` on success, or `{"status":1,"msg":{<field>:<error>}}` on validation failure. (Note the inverted meaning: 0 = OK.)

| Endpoint | Key POST fields | Recipients resolved from |
|---|---|---|
| `send_group` (email) | `group_title`, `group_message`, `user[]` (`student`, `parent`, or a staff role id), `group_send_by`, `send_type` (`send_now`/`schedule`), `schedule_date_time`, `template_id`, `files[]`, `template_attachment[id]` | `student_model->getStudents()` (email/`guardian_email`), `staff_model->getEmployeeByRoleID()` |
| `send_individual` (email) | `individual_title`, `individual_message`, `user_list` (JSON array of `[{category,record_id,email,guardianEmail,mobileno}]`), `individual_send_by`, `individual_send_type`, … | as posted. `guardianEmail` is passed as **CC** |
| `send_class` (email) | `class_title`, `class_message`, `class_id`, `user[]` (section ids), `send_to[]` (`student`/`parent`), `class_send_by`, `class_send_type`, … | `student_model->searchByClassSection()` |
| `send_birthday` (email) | `birthday_title`, `birthday_message`, `user[]` (email addresses), `birthday_send_by`, … | as posted. Always sent immediately |
| `send_group_sms` | `group_title`, `group_message`, `user[]`, `group_send_by[]` (`sms`, `push`), `send_type`, `group_template_id` (DLT template id), `template_id` | `student_model->get()` (incl. `app_key` / `parent_app_key`), staff by role |
| `send_individual_sms`, `send_class_sms`, `send_birthday_sms` | same pattern | |
| `update_group_schedule`, `update_individual_schedule`, `update_class_schedule`, `update_*_sms_schedule` | edit scheduled rows | |
| `test_sms` (POST `mobile`) | sends "Smart School SMS Test Successful." | see bug §8 |
| `templatedata`, `smstemplatedata`, `schedule_templatedata` (POST ids) | template/attachment loaders | |
| `get_preview`, `get_individual_preview`, `get_class_preview`, `get_birthday_preview` | recipient previews | |

Behaviour:
- **Send now:** each email goes out synchronously in the request loop via `Mailer::compose_mail()`, one SMTP session per recipient. A large group send can hit the PHP timeout.
- **Schedule:** the row is stored with `is_schedule=1, sent=0, schedule_date_time`. `Cron::schedulesmsemails` picks it up (§7).
- Every send is logged to `messages`. Attachments go to `email_attachments(message_id, attachment, attachment_name, directory)`. New uploads are stored as `uploads/communicate/email_attachments/<time><rand>.<ext>` after `multihandle_upload` validates them against the `filetypes` table (client MIME + extension).
- `messages` columns: `title, template_id, email_template_id, sms_template_id, send_through (JSON), message, send_mail, send_sms, is_group, is_individual, is_class, is_schedule, sent, schedule_date_time, group_list, user_list (JSON), send_to, schedule_class, schedule_section`.

Birthday wishes are **manual only**. `compose` lists today's birthdays (`student_model->getBirthDayStudents`, `staff_model->getBirthDayStaff`) and the admin clicks send. No cron job sends birthday greetings.

---

## 3. Email configuration: `controllers/Emailconfig.php` → table `email_config`

- URL: `emailconfig` (privilege `email_setting:can_view`).
- `email_type` values: `smtp`, `aws_ses`, or a PHP-mail option. The list comes from `customlib->getMailMethod()`.
- Config keys (names only): `email_type`, `smtp_email`, `smtp_username`, `smtp_password`, `smtp_server`, `smtp_port`, `ssl_tls` (`''`/`ssl`/`tls` from `config/mailsms.php: smtp_encryption`), `smtp_auth` (`true`/`false`), `api_key`, `api_secret`, `region` (AWS SES), `is_active`.
- There is a single row. `Emailconfig_model::add()` updates the first row, or inserts one if the table is empty.
- The SMTP password and AWS secret are stored **in plaintext** in the DB.

### 3.1 `libraries/Mailer.php`

Methods:
- `send_mail($to, $subject, $body, $FILES = [], $cc = "")`: used by `Mailgateway`. Attachments are read straight from `$_FILES['files']`.
- `compose_mail($to, $subject, $body, $attachments = [], $cc = "")`: used by Communicate and Cron. Attachments are `[{directory, attachment, attachment_name}]`.
- `send_mail_marksheet($to, $subject, $body, $fileBytes, $fileName, $cc = "")`: sends a PDF generated in memory.

Transport selection (identical in all three):
- `aws_ses`: PHPMailer builds the MIME message (`preSend`), and `Aws_mail::sendRawMail()` sends it via the SES `SendRawEmail` API.
- `smtp`: `IsSMTP()`, credentials from `email_config`, From = `smtp_username` with the school name, Reply-To = `smtp_username`.
- anything else: PHP `mail()`, From = `sch_settings.email`.

Quirks:
- `isHTML(true)` is only set in the non-SMTP branch (`Mailer.php:81,164,253`). **SMTP and SES mail is sent as `text/plain`**, even though templates are HTML (TinyMCE). Recipients may see raw tags. This has not been verified against a live server.
- The SMTP and SES `From` is `smtp_username`, not `smtp_email`, although `smtp_email` is also assigned to `$mail->From` just before `SetFrom` overwrites it.
- In `send_mail` there is no exception mode (`new PHPMailer()`), and failures just return false.

### 3.2 `libraries/Aws_mail.php`

Uses the AWS SDK from `third_party/omnipay/vendor/autoload.php` (`Aws\Ses\SesClient`). Credentials come from `email_config.api_key/api_secret/region`, and the sender is `email_config.smtp_username`. Methods: `sendMail`, `sendMailBCC`, `sendRawMail`.

Bug: `sendRawMail` catches `SesException`, which is not imported (`Aws_mail.php:128`), so SES errors propagate as uncaught `Aws\Ses\Exception\SesException`.

### 3.3 `libraries/Mailgateway.php`

One method per event (`sentRegisterMail`, `sentAddFeeMail`, `sentGroupAddFeeMail`, `sentFeeProcessingMail`, `sentExamResultMail`, `sentHomeworkStudentMail`, `sentOnlineexamStudentMail`, `sentOnlineadmission*Mail`, `sentAbsentStudentMail`, `sentPresentStudentMail`, `sendStudentLoginCredential`, `sendStaffLoginCredential`, `student_apply_leave`, `sendpdfExamMarksheet[Guardian]`, `sentPresentStaffMail`, `sentAbsentStaffMail`, `sentEventReminder`, `sendEailEventReminder`, `sentMailToAlumni`, `sentOnlineClassStudentMail`, `sentOnlineMeetingStaffMail`). Each one:
1. builds the body by replacing `{{key}}` with values from the details array (`getContent`, `Mailgateway.php:446-452`). Empty values leave the placeholder untouched;
2. sends via `Mailer`, **only if `$CI->mail_config` is non-empty**.

---

## 4. Event-triggered notifications: `Mailsmsconf` + `notification_setting`

### 4.1 How it works
`$this->mailsmsconf->mailsms($event, $details, $date = null, $extra = null, $file = null)` (`libraries/Mailsmsconf.php:25`):
1. maps the event through `config/mailsms.php['mailsms']`. Keys and values are identical, so this is effectively an allow-list;
2. `customlib->sendMailSMS($event)` (`libraries/Customlib.php:1416-1437`) returns the matching `notification_setting` row as `{mail, sms, notification, student_recipient, guardian_recipient, staff_recipient, template, template_id, subject}`;
3. if `$details` contains `student_session_id`, it resolves recipients (student email/mobile/`app_key`, guardian email/phone/`parent_app_key`) according to the recipient flags;
4. dispatches per event to Mailgateway (mail), Smsgateway (SMS) and Smsgateway `sent*Notification` (push). **Nothing is sent when `template` is empty.**

Admin UI: **System Settings → Notification Setting** (`admin/notification/setting`, privilege `notification_setting:can_view`).
- It toggles `is_mail`, `is_sms`, `is_notification` and the recipient flags.
- `gettemplate` / `savetemplate` edit `subject`, `template` and `template_id`. `template_id` is the provider-side template id, required for DLT in India (MSG91) and passed to custom providers.
- `display_*` columns control which checkboxes the UI shows.

### 4.2 All event types (`config/mailsms.php`) and their template variables

The variables are taken from `notification_setting.variables` in the install seed (`controllers/install/database.sql:2161+`). The "Channels (UI)" column shows which toggles the UI displays (`display_notification` = push, `display_sms`). Mail is available for all.

| Event key | Default recipients (student / guardian / staff) | Channels (UI) | Template variables | Triggered from |
|---|---|---|---|---|
| `student_admission` | S / G | mail, sms | `{{student_name}} {{class}} {{section}} {{admission_no}} {{roll_no}} {{admission_date}} {{mobileno}} {{email}} {{dob}} {{guardian_name}} {{guardian_relation}} {{guardian_phone}} {{father_name}} {{father_phone}} {{blood_group}} {{mother_name}} {{gender}} {{guardian_email}} {{current_session_name}}` | `Student.php:878,1271`, bulk import `Student.php:2310,2324`, `admin/Onlinestudent.php:421` |
| `exam_result` | S / G | mail, sms, push | `{{student_name}} {{exam_roll_no}} {{exam}}` | `admin/Examgroup.php:475`, `admin/Mark.php:221` |
| `fee_submission` | S / G | mail, sms, push | `{{student_name}} {{class}} {{section}} {{fine_type}} {{fine_percentage}} {{fine_amount}} {{fee_group_name}} {{type}} {{code}} {{email}} {{contact_no}} {{invoice_id}} {{sub_invoice_id}} {{due_date}} {{amount}} {{fee_amount}}` | `Studentfee.php:656,1143`, every `user/gateway/*` success handler |
| `group_fee_submission` | — | — | **no seed row.** The group case is handled inside `fee_submission` when `$details['send_type']=='group'` | — |
| `student_absent_attendence` | S / G | mail, sms, push | `{{student_name}} {{mobileno}} {{email}} {{father_name}} {{father_phone}} {{father_occupation}} {{mother_name}} {{mother_phone}} {{guardian_name}} {{guardian_phone}} {{guardian_occupation}} {{guardian_email}} {{date}} {{current_session_name}} {{time_from}} {{time_to}} {{subject_name}} {{subject_code}} {{subject_type}}` | `admin/Stuattendence.php:115`, `admin/Subjectattendence.php:122` |
| `student_present_attendence` | S / G | mail, sms, push | same as absent, plus `{{in_time}} {{admission_no}} {{period_time_from}} {{period_time_to}}` | `admin/Stuattendence.php:119`, `admin/Subjectattendence.php:126`, biometric via `Stuattendence_model.php:94` |
| `staff_present_attendence` | staff | mail, sms, push | `{{date}} {{in_time}} {{staff_name}} {{employee_id}} {{contact_no}} {{email}}` | `admin/Staffattendance.php:104` |
| `staff_absent_attendence` | staff | mail, sms, push | `{{date}} {{staff_name}} {{employee_id}} {{contact_no}} {{email}}` | `admin/Staffattendance.php:101` |
| `login_credential` | — | — | **no seed row and no dispatch branch in `Mailsmsconf::mailsms()`, so a silent no-op.** Legacy name for staff and parent credentials | `admin/Teacher.php:238`, `admin/Staff.php:1594`, `admin/Onlinestudent.php:427` |
| `student_login_credential` | S / G | mail, sms | `{{url}} {{display_name}} {{username}} {{password}} {{admission_no}}` | `Student.php:882,887,1106,1113,1274,1278`, bulk `2317,2333`, `Onlinestudent.php:424` |
| `staff_login_credential` | staff | mail, sms | `{{url}} {{first_name}} {{last_name}} {{username}} {{password}} {{employee_id}}` | `admin/Staff.php:705` |
| `fees_reminder` | S / G | mail, sms, push | `{{fee_type}} {{fee_code}} {{due_date}} {{student_name}} {{school_name}} {{fee_amount}} {{due_amount}} {{deposit_amount}}` | `Cron::feereminder` (`Cron.php:265`) |
| `fee_processing` | S / G | mail, sms, push | `{{student_name}} {{class}} {{section}} {{email}} {{contact_no}} {{transaction_id}} {{fee_amount}}` | `user/gateway/Payment.php:1088` (offline/processing payments) |
| `homework` | S / G | mail, sms, push | `{{homework_date}} {{submit_date}} {{class}} {{section}} {{subject}} {{student_name}} {{admission_no}}` | `Homework.php:389` |
| `homework_evaluation` | S / G | mail, sms, push | homework vars + `{{max_marks}} {{marks}} {{evaluation_date}}` | `Homework.php:694` |
| `online_examination_publish_exam` | S / G | mail, sms, push | `{{exam_title}} {{exam_from}} {{exam_to}} {{time_duration}} {{attempt}} {{passing_percentage}}` | `admin/Onlineexam.php:844` |
| `online_examination_publish_result` | S / G | mail, sms, push | same as above | `admin/Onlineexam.php:864` |
| `online_admission_form_submission` | S / G | mail, sms, push | `{{firstname}} {{lastname}} {{date}} {{reference_no}}` | `Welcome.php:1298` (public) |
| `online_admission_fees_submission` | S / G | mail, sms, push | `{{firstname}} {{lastname}} {{date}} {{paid_amount}} {{reference_no}}` | `controllers/onlineadmission/*` gateways |
| `online_admission_fees_processing` | S / G | mail, sms, push | same + `{{transaction_id}}` | `onlineadmission/Payfast.php`, `Payhere.php`, `Toyyibpay.php`, `Skrill.php` |
| `forgot_password` | S / G / staff | mail only | `{{school_name}} {{name}} {{username}} {{resetPassLink}}` | `Site.php:235` (staff), `Site.php:403` (student/parent) |
| `student_apply_leave` | G / staff (class teachers) | mail, sms | `{{message}} {{apply_date}} {{from_date}} {{to_date}} {{student_name}} {{class}} {{section}}`. The subject also uses `{{student_name}} {{admission_no}}` | `user/Apply_leave.php:92` (portal) |
| `email_pdf_exam_marksheet` | S / G | mail (PDF attached) | `{{student_name}} {{class}} {{section}} {{admission_no}} {{roll_no}} {{exam}} {{admit_card_roll_no}}` | `admin/Examresult.php:201` |
| `alumni_student` | — | — | no seed row. Alumni mails go through `Mailsmsconf::mailsmsalumnistudent()` with a template chosen in the UI | `admin/Alumni.php:337,346` |
| `online_classes`, `online_meeting` | — | — | no seed row. Used by the Zoom/Gmeet addons (not present). Helpers `Smsgateway::sentOnlineClassStudentSMS`, `sentOnlineMeetingStaffSMS` and `Mailgateway::sentOnlineClassStudentMail`, `sentOnlineMeetingStaffMail` exist | addon |

Calendar event reminders (`Cron::eventreminder`) do **not** use `notification_setting`. They email staff/students directly through `Mailsmsconf::sendEailEventReminder`, controlled by `sch_settings.event_reminder` and `calendar_event_reminder` (days ahead).

Substitution quirks:
- SMS (`Smsgateway::getContent`, `Smsgateway.php:2224-2241`): an **empty value is replaced by the key name itself**. For example, an empty `{{roll_no}}` becomes the literal text `roll_no`.
- Mail (`Mailgateway::getContent`): an empty value leaves `{{roll_no}}` in the text.
- For `msg_nineone`, every value is truncated to 29 characters (DLT variable limit).

---

## 5. SMS gateways

### 5.1 Configuration: `controllers/Smsconfig.php` → table `sms_config`

- URL: `smsconfig` (only `index` checks `sms_setting:can_view`). The per-provider save endpoints are only protected by admin login.
- There is one row per `type`. Saving with status `enabled` calls `changeStatus($type)`, which disables the others. `Smsconfig_model::getActiveSMS()` returns the first row with `is_active='enabled'`.
- Column names used: `type, name, username, password, api_id, authkey, senderid, contact, url, is_active`. Credentials are stored in plaintext.

| `type` | Save endpoint (POST fields) | Library | Endpoint called | Auth | Column mapping in `Smsgateway::sendSMS` |
|---|---|---|---|---|---|
| `clickatell` | `smsconfig/clickatell` (`clickatell_user, clickatell_password, clickatell_api_id, clickatell_status`) | `Clickatell.php` | `https://platform.clickatell.com` REST `/messages` | `Authorization: <api token>` | `api_id` → apiToken (username and password are stored but unused) |
| `twilio` | `smsconfig/twilio` (`twilio_account_sid, twilio_auth_token, twilio_sender_phone_number`) | `Twilio.php` (legacy 2010 REST helper + TwiML classes) | `https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json` | HTTP Basic sid:token | `api_id` = SID, `password` = token, `contact` = From. `mode` is hard-coded to `'sandbox'`, which only forces From = `contact` |
| `msg_nineone` | `smsconfig/msgnineone` (`authkey, senderid`) | `Msgnineone.php` | `https://api.msg91.com/api/v2/sendsms` (JSON) | header `authkey` | `template_id` → `DLT_TE_ID`; `country` hard-coded `91`; `$this->route` is undefined (sent as null). TLS verification disabled |
| `smscountry` | `smsconfig/smscountry` (`smscountry, smscountrypassword, smscountrysenderid, smscountryauthKey, smscountryauthtoken`) | `Smscountry.php` | `https://restapi.smscountry.com/v0.1/Accounts/{authKey}/SMSes/` | Basic authKey:authToken | the JSON body is built by string concatenation, so a `"` in the message breaks it. `DRNotifyUrl` is the placeholder `https://www.domainname.com/notifyurl` |
| `text_local` | `smsconfig/textlocal` (`text_local, text_localpassword, text_localsenderid`) | `Textlocalsms.php` | `https://api.textlocal.in/send/` | username + hash (the `password` column) | TLS verification disabled |
| `bulk_sms` | `smsconfig/bulk_sms` (`bulk_sms_user_name, bulk_sms_user_password`) | `Bulk_sms_lib.php` | `https://api.bulksms.com/v1/messages` | Basic user:pass | called with `array($to)`, so `to` is sent as a JSON array. Always returns true |
| `mobireach` | `smsconfig/mobireach` (`mobireach_auth_key, mobireach_sender_id, mobireach_route_id`) | `Mobireach_lib.php` | `https://api.mobireach.com.bd/SendTextMessage?Username=…&Password=…&From=…` (GET) | credentials in the query string | **odd mapping:** `authkey` → Username, `senderid` → Password, `api_id` (route) → From. Called with `array($to)` → `rawurlencode(array)`, a TypeError on PHP 8 (`Smsgateway.php:128`, `Mobireach_lib.php:31`) |
| `nexmo` | `smsconfig/nexmo` (`nexmo_api_key, nexmo_api_secret, nexmo_registered_phone_number`) | `Nexmo_lib.php` | `https://rest.nexmo.com/sms/json` (form POST) | `api_key`/`api_secret` in the body | the `to` value is not URL-encoded |
| `africastalking` | `smsconfig/africastalking` (`africastalking_username, africastalking_apikey, africastalking_short_code`) | `Africastalking_lib.php` | `https://api.africastalking.com/version1/messaging` | header `Apikey` | |
| `smseg` | `smsconfig/smseg` (`smseg_username, smseg_password, smseg_sender_id, smseg_type`) | `Smseg_lib.php` | `url` column (UI options `https://smssmartegypt.com/sms/api/?` or `.../InterAPI?`) + query string (GET) | username/password in the query string | **`print_r($response)` writes the provider response into the HTTP output** (`Smseg_lib.php:26`), which corrupts JSON responses of AJAX callers |
| `custom` | `smsconfig/custom` (`name, custom_status`) | `Customsms.php` | placeholder `https://yourapiurl.com` + query string | properties `AUTH_KEY`, `senderId`, `routeId` are blank | **template for self-implementation.** You must edit `Customsms.php` to use it. `AUTH_KEY` is not even declared |

### 5.2 `Smsgateway` structure
`libraries/Smsgateway.php` (~3100 lines) contains `sendSMS($to, $detail, $template_id, $template='')` plus about 20 event-specific senders (`sentRegisterSMS`, `sentAddFeeSMS`, `sentAbsentStudentSMS`, …). **Each one repeats the whole provider `if/elseif` switch.** Adding or fixing a provider means editing about 20 blocks. A refactor candidate: route every sender through `sendSMS()`.

`sendSMS` semantics:
- If `$template != ''`, the message is `getContent($detail, $template)`. Otherwise the message is `$detail` itself.
- It always returns `true`. Provider errors are swallowed; no delivery status is stored.

The same library hosts the push helpers `sentNotification`, `sentAddFeeNotification`, `sentFeeProcessingNotification`, `sentHomeworkStudentNotification`, `sentOnlineexamStudentNotification`, `sentOnlineClassStudentNotification`, `sentExamResultNotification`, `sentAbsentStudentNotification` and `sentPresentStudentNotification`.

---

## 6. Push notifications (Firebase): `libraries/Pushnotification.php`

- Loaded globally by `MY_Controller` (`core/MY_Controller.php:22`).
- API: `send($token, ['title'=>…,'body'=>…], $action)`. It sends one device token per call and POSTs a **data-only** message `{message:{token, data:{title, body}}}` to FCM HTTP v1.
- Auth: an OAuth2 access token is fetched on every call using `Google\Auth\Credentials\ServiceAccountCredentials` (from `third_party/omnipay/vendor`) with scope `https://www.googleapis.com/auth/firebase.messaging`.
- Credentials file: `application/third_party/firebase_notification_key.json` (a service-account key). **It is a secret and ships with the code. It is not reproduced here.** Rotate it and move it out of the web tree (or at least deny HTTP access to `application/`).
- The FCM project id is **hard-coded** in `$fcmUrl` (`Pushnotification.php:18`), together with a comment naming the Android package id. Both point to QDOCS' own Firebase project for its published mobile app. In other words, **push only works with the vendor's mobile app**, unless you rebuild the app and change both the URL and the key file.
- Device tokens: `students.app_key` (student app) and `students.parent_app_key` (parent app). **Nothing in this code base writes these columns.** They are populated by the separate mobile API product (see [52](52-integrations-and-apis.md#mobile-app--api)). Staff have no push tokens here (`'app_key' => ''` for staff in `Mailsms::send_group_sms`).
- Failure mode: on a cURL error the library calls **`die(...)`** with the cURL info (`Pushnotification.php:71-75`). That aborts the whole request, for example a fee payment callback, halfway through. The token is re-fetched for every message, so there is no caching.
- `$action` is accepted but never sent.

Where push is used:
- Communicate SMS screens (send through `push`)
- the notice board (`admin/Notification.php:425,622`)
- the `Smsgateway::sent*Notification` helpers called by `Mailsmsconf` when `notification_setting.is_notification = 1`

---

## 7. Scheduled messages and other cron jobs: `controllers/Cron.php`

Route `config/routes.php:30`: `cron/(:any)` → `cron/index/$1`. The URL to call is therefore:

```
GET https://<school>/cron/<sch_settings.cron_secret_key>
```

`index($key)` runs these in order: `autobackup`, `feereminder`, `eventreminder`, `schedulesmsemails`. A wrong or missing key prints `Invalid Key or Direct access is not allowed`.

| Method | What it does | Notes |
|---|---|---|
| `autobackup` | CI dbutil dump → `./backup/database_backup/db_ver_<ver>_<ts>.sql` | full DB dump including plaintext passwords and credentials, stored inside the web root. Make sure `backup/` is not web-accessible |
| `feereminder` | for each active `fees_reminder` rule ("before"/"after" N days), finds students with dues on that date and fires `mailsms('fees_reminder')` per student | **Bug:** the transport-fee part uses the hard-coded date `$dt="2022-09-09"` (`Cron.php:153,222`) instead of `$date`, so transport reminders never fire, or fire for 2022 dues |
| `eventreminder` | emails calendar events N days ahead | |
| `schedulesmsemails` | `messages_model->get_scheduledata(now)` → for each message with `schedule_date_time <= now`, re-resolves each `user_list` entry (student/parent/staff) to its current email and phone, sends email (`compose_mail` with stored attachments) and/or SMS, then sets `sent=1` | see quirks below |
| `student_attendance($key)` | marks every student of class-sections whose attendance was not submitted by the configured time as **absent** (type 4) | not called by `index`. Reached as `/cron/student_attendance/<key>` |

Quirks:
- **`schedulesmsemails($key)` never checks the key.** `/cron/schedulesmsemails/anything` has two segments, so the `(:any)` route does not match and CI calls the method directly. It is unauthenticated, but it can only flush messages that are already due.
- `get_scheduledata()` builds `WHERE <minute = now> AND is_schedule=1 OR sent=0` (`models/Messages_model.php:412`). Because of the OR, it selects every unsent row. That is harmless, and even useful for catch-up, because PHP re-filters with `schedule_date_time <= now`. There is no locking, so overlapping cron runs can double-send.
- Scheduled SMS calls `sendSMS($phone, $message, $title)`: the **title is passed as the DLT template id** (`Cron.php:378`).
- Scheduled **push is not supported.** `send_through` is ignored and only `send_mail` and `send_sms` are honoured.
- `student_attendance($key)`: the guard is `if ($key != "" && $key != cron_key) reject`. An **empty key passes the guard.** It is currently only reachable with a non-empty segment, because `/cron/student_attendance` alone is rewritten to `index('student_attendance')`, but the check is fragile.

Suggested crontab: `*/1 * * * * curl -s https://<host>/cron/<key> >/dev/null`. Scheduled messages are matched per minute.

---

## 8. Bugs and quirks in the Communicate code

- `Mailsms::edit($id)` and `Mailsms::delete($id)` (`Mailsms.php:192-229`) are copy-paste leftovers from the vehicle module. **`GET admin/mailsms/delete/{id}` deletes a `vehicles` row**, with no RBAC check.
- `Mailsms::test_sms()` calls `sendSMS($mobile, 'Smart School SMS Test Successful.')` with 2 arguments, but the signature requires 3 (`$template_id` has no default) (`Mailsms.php:1312` vs `Smsgateway.php:39`). On PHP ≥ 7.1 this is an `ArgumentCountError`, so the "Test SMS" button on the SMS settings page fails.
- In the email send handlers, the `sms` branch calls `sendSMS($mobile, "", $message)` (`Mailsms.php:336,467,646,1257`). Here `$detail` is `""` and the message lands in `$template_id`, so the SMS body is **empty**. Those branches are effectively unreachable from the email UI, but they are wrong.
- `send_birthday_sms` push uses `$user_push_sms_value['app-key']` (hyphen, `Mailsms.php:879-880`), so **birthday push never sends**.
- `Mailsms::email_template_download($doc)` (`Mailsms.php:1528-1536`) reads `./uploads/communicate/email_template_images/<$doc>` straight from the URI segment, with no DB lookup and no normalisation. CI's URI character filter limits it to the same directory in practice, but it is still an unchecked path.
- Communicate attachments keep the client extension (`<time><rand>.<ext>` in `uploads/communicate/email_attachments/`). `multihandle_upload` validates them against the `filetypes` table, but that check uses the client-declared MIME type.
- The "send now" path is synchronous and has no rate limiting or queue.
- The SMS provider result is ignored (`return true`), and the message log does not record per-recipient delivery.
- `Smsgateway`, `Mailgateway` and `Mailsmsconf` load a large set of models in their constructors, and `MY_Controller` loads `Smsgateway` on **every request**.

---

## 9. Config and settings reference (names only)

- `config/mailsms.php`: `mailsms` (event keys), `smtp_encryption`, `smtp_auth`, `attendence` (attendance type ids: present 1, late_with_excuse 2, late 3, absent 4, holiday 5, half_day 6, half_day_second_shift 8), `send_through` (`sms`, `push`), plus unrelated lists (`bloodgroup`, `question_type`, …).
- Tables: `email_config`, `sms_config`, `notification_setting`, `messages`, `email_attachments`, `email_template`, `email_template_attachment`, `sms_template`, `fees_reminder`.
- `sch_settings`: `cron_secret_key`, `event_reminder`, `calendar_event_reminder`, `email` (From for PHP mail), `name`.
- Files: `third_party/firebase_notification_key.json` (secret, present in the repo).
