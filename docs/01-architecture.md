# 01 — Architecture & Platform

> Scope: how the Smart School (QDOCS) codebase is put together: directory layout, request lifecycle, routing, base controllers, helpers, libraries, configuration, sessions, logging, errors, maintenance mode, i18n, custom fields/form builder and media storage.
>
> Codebase facts: CodeIgniter **3.1.13** (`system/core/CodeIgniter.php:59`), app version **7.1.0** (hard-coded in `Customlib::getAppVersion()`, `application/libraries/Customlib.php:944-949`, build comment `250225`), DB dump header "Smart School DB version 7.1.0, 191 tables" (`application/controllers/install/database.sql:1-5`).
>
> All credentials, keys and tokens found in the source are **redacted** in this document as `<redacted>`.

---

## 1. Directory layout

### 1.1 Top level

| Path | Purpose |
|---|---|
| `.htaccess` | Apache rewrite: every request that is not an existing file/dir is rewritten to `index.php?/$1` (see §2.1). |
| `index.php` | **MISSING in this copy.** The CI front controller is not present at the web root (see §2.1). It must be restored before the app can run. |
| `application/` | All application code (MVC, config, language packs, third-party vendor code). 234 MB, mostly `third_party/omnipay/vendor` and language packs. |
| `system/` | Stock CodeIgniter 3.1.13 framework. Protected by `system/.htaccess` (`Require all denied`). Do not modify. |
| `backend/` | Public static assets for the admin/student panels and front-site themes: `bootstrap/`, `dist/` (AdminLTE CSS, DataTables, Font Awesome), `js/`, `plugins/`, `fullcalendar/`, `datepicker/`, `sweet-alert/`, `toast-alert/`, `rtl/` (RTL stylesheets), `themes/<theme>/` (front CMS theme assets: `default`, `yellow`, `darkgray`, `bold_blue`, `shadow_white`, `material_pink`), `captcha_images/` (generated CAPTCHA PNGs — must be writable), `import/` (sample CSV files for student/staff/book/marks/question import), `installer_template/` (assets used by the web installer), `usertemplate/`, `report/`, `json-files/`, `pdf_style.css`, `resume_pdf_style.css`. |
| `uploads/` | User-uploaded media, one folder per feature (`student_images/`, `staff_documents/`, `homework/`, `school_content/`, `gallery/`, `certificate/`, `admit_card/`, `marksheet/`, `offline_payments/`, `addon_images/`, `print_headerfooter/`, `video_tutorial/`, ...). All must be writable. Served directly by the web server. |
| `backup/` | `database_backup/` (SQL dumps produced by the admin Backup page and by cron), `temp_uploaded/` (SQL files uploaded for restore), `_tmp/` (unused by code found). Contains only an `index.html` — **no deny rule** (see 02 doc, §Backup). |
| `temp/` | Scratch area used by the core updater (`Auth::autoupdate()` downloads and extracts update ZIPs here). Must be writable (checked by installer). |
| `addons/` | Not present yet; **created at runtime** by `admin/Addons::index()` at `FCPATH/addons/` when an addon ZIP is uploaded (`application/controllers/admin/Addons.php:30-37`). Also holds `addons/error_log.txt` (addon install log). |
| `docs/` | This documentation. |

### 1.2 `application/` subfolders

| Folder | Contents |
|---|---|
| `config/` | 27 config files (table in §8). Three of them are **rewritten at runtime** by the app: `config.php` (installer), `database.php` (installer), `license.php` (licence/addon registration). |
| `controllers/` | 26 root controllers (e.g. `Site.php` login, `Welcome.php` front site, `Student.php`, `Cron.php`, `Migrate.php`, `Schsettings.php`, `Webhooks.php`, `App.php`, `Biometric.php`), plus sub-directories: `admin/` (108 staff-panel controllers, incl. `admin/front/` 7 Front-CMS controllers), `user/` (26 student/parent-panel controllers, `user/gateway/` 25 fee payment gateway controllers), `onlineadmission/` (25 gateway controllers for online-admission fee payment), `gateway_ins/` (6 gateway IPN/return handlers), `install/` (web installer: `Start.php`, `html.php`, `requirements.php`, `database.sql`). |
| `core/` | `MY_Controller.php` (all base controller classes, §4) and `MY_Model.php` (audit logging base model). |
| `helpers/` | 8 custom helpers (§5). |
| `hooks/` | `maintenance_hook.php` (IP-based offline mode, §12). |
| `language/` | 77 language packs (`Afrikaans` ... `Yiddish`), each with `app_files/system_lang.php` (~2,470 keys), `db_lang.php`, `form_validation_lang.php` (§13). |
| `libraries/` | 61 custom libraries + `PHPMailer/` (legacy v5), `Paytm_lib/`, `Zend/` (barcode) (§6). |
| `logs/` | CI log directory (empty; logging is disabled, §11). |
| `migrations/` | **Empty.** CI migrations are not used (§ see 02 doc). |
| `models/` | 152 models, most extend `MY_Model` for audit logging. |
| `third_party/` | `omnipay/` (a Composer vendor tree: omnipay, stripe, mpdf, google/apiclient, aws, firebase/php-jwt, sonata-project/google-authenticator, guzzle, phpseclib ...; see `third_party/composer.json`), `PHPMailer/src` (v6, used by `Mailer`), `billplz/`, `midtrans/`, `pesapal/`, `Encoding.php`, `firebase_notification_key.json` (FCM service-account key — contains a private key, see risks). |
| `tmp/` | `mpdf/ttfontdata` — mPDF temp/font cache (`M_pdf` uses `tempDir => application/tmp`). Must be writable. |
| `views/` | Views per module: `admin/` (104 sub-folders), `user/` (student/parent panel), `layout/` (header/footer/sidebar for staff, `layout/student/` for students), `themes/<theme>/` (front CMS templates), `errors/`, `install` pages live in controllers/install. Also `maintenance.php`, `unauthorized.php`, `userlogin.php`, `resetpassword.php`, `ufpassword.php`, `share.php`. |

---

## 2. Request lifecycle

### 2.1 Web server entry (`.htaccess`) and the missing front controller

```apache
# /.htaccess
RewriteEngine On
RewriteCond %{REQUEST_FILENAME} !-f
RewriteCond %{REQUEST_FILENAME} !-d
RewriteRule ^(.*)$ index.php?/$1 [L]
```

- `config['index_page'] = ''` and `uri_protocol = 'REQUEST_URI'` (`application/config/config.php:40,57`), so URLs are clean (`/site/login`).
- **The front controller `index.php` does not exist in this source tree** (verified: no `index.php` outside `views/`). All requests will 404/500 until it is restored. It should be the stock CI 3.1.13 `index.php` with:
  - `define('ENVIRONMENT', ...)` — referenced by `config/database.php` (`'db_debug' => (ENVIRONMENT !== 'production')`) and the installer's generated `database.php`.
  - `$system_path = 'system';` and `$application_folder = 'application';`
  - Code also relies on `FCPATH` (web root) for `temp/`, `backup/`, `addons/`, `backend/captcha_images/`.
- There is also **no `application/.htaccess`** (stock CI ships one with `Deny from all`). As a result `application/` is web-reachable; PHP files are mostly guarded by `defined('BASEPATH')`, but non-PHP files (e.g. `application/controllers/install/database.sql`, `application/third_party/firebase_notification_key.json`, `application/logs/*` if enabled, `addons/error_log.txt`) could be downloadable. Add deny rules (see 02 doc).

### 2.2 Framework boot sequence (CI 3 standard)

1. `index.php` → `system/core/CodeIgniter.php` loads `config/constants.php`, `config/config.php`.
2. **Hooks**: `pre_system` hook `Maintenance_hook::offline_check` is registered in `config/hooks.php`, **but `$config['enable_hooks'] = FALSE`** (`config.php:105`) so it never runs (§12).
3. Router parses the URI using `config/routes.php` (which also registers an SPL autoloader for `MY_Addon_*` classes, §3).
4. Controller class is loaded (subclass prefix `MY_`, `config.php:119`, so `application/core/MY_Controller.php` is auto-included and defines all base classes).
5. **Autoload** (`config/autoload.php`): libraries `email, session, form_validation, upload, pagination, Customlib`; helpers `url, file, menu, security, cookie`. The `database` library is **not** autoloaded — it is loaded by `Db_manager` in `MY_Controller` (§4.1), `Auth::__construct()`, `Front_Controller`, etc.
6. Base controller constructor runs (auth, licence stub, language load, see §4).
7. Controller method runs; views are typically rendered as `layout/header` + `<module view>` + `layout/footer`.

### 2.3 Typical staff request

```
GET /admin/staff/index
 └─ .htaccess → index.php?/admin/staff/index
 └─ Router → controllers/admin/Staff.php :: index()
 └─ Staff extends Admin_Controller
      └─ MY_Controller::__construct()
           ├─ Db_manager: $this->db = load->database(session admin.db_array.db_group | 'default')
           ├─ loads ~120 models, helpers (language, directory, customfield, custom, mime)
           ├─ loads libraries Role, Smsgateway, QDMailer, Adler32, Aes, auth, module_lib, pushnotification, jsonlib, version_control
           └─ picks language (session admin.language / student.language / sch_settings.language) and loads every file in language/<lang>/app_files
      └─ Admin_Controller::__construct()
           ├─ $this->auth->is_logged_in()  → redirect to site/login if no 'admin' session or staff.is_active != 1
           ├─ $this->check_license()       → returns true immediately (stubbed, see doc 04)
           ├─ loads rbac library, app-config, ci-blog, custom_filed-config
 └─ index(): if (!$this->rbac->hasPrivilege('staff','can_view')) access_denied();
```

Note the heavy constructor: every request instantiates ~120 models regardless of use (`application/core/MY_Controller.php:19-20`). This is a known performance cost; lazy loading would be a worthwhile refactor.

---

## 3. Routing (`application/config/routes.php`)

| Route | Target | Notes |
|---|---|---|
| `default_controller` | `welcome/index` | Front CMS home (or redirect to login if CMS disabled). |
| `user/resetpassword/([a-z]+)/(:any)` | `site/resetpassword/$1/$2` | Student/parent password reset link (`$1` = role). |
| `admin/resetpassword/(:any)` | `site/admin_resetpassword/$1` | Staff password reset link. |
| `admin/unauthorized` | `admin/admin/unauthorized` | Target of `access_denied()`. |
| `parent/unauthorized`, `teacher/unauthorized`, `accountant/unauthorized`, `librarian/unauthorized` | `parent/parents/...`, `teacher/teacher/...`, ... | **Dead routes**: no `parent/`, `teacher/`, `accountant/`, `librarian/` controller folders exist in this tree (legacy from older versions). |
| `student/unauthorized` | `user/user/unauthorized` | |
| `404_override` | `welcome/show_404` | |
| `translate_uri_dashes` | `FALSE` | |
| `cron/(:any)` | `cron/index/$1` | So `/cron/<KEY>` runs all standard jobs. Because `(:any)` = `[^/]+`, `/cron/<method>/<KEY>` falls through to normal routing (`Cron::<method>(<KEY>)`). |
| `page/(:any)` | `welcome/page/$1` | Front CMS pages by slug. |
| `read/(:any)` | `welcome/read/$1` | Front CMS news/event reading. |
| `online_admission` | `welcome/admission` | |
| `examresult` | `welcome/examresult` | Public exam result lookup. |
| `frontend` | `welcome` | |
| `cbseexam` | `welcome/cbseexam` | CBSE addon public result. |
| `online_course` | `course` | Online Course addon (controller not present in base tree). |
| `annual_calendar` | `welcome/annual_calendar` | |

Everything else uses CI's default `directory/controller/method/args` mapping, e.g. `admin/admin/dashboard`, `user/user/dashboard`, `studentfee/addfee`.

**Addon autoloader** (top of `routes.php`, lines 3-11): an `spl_autoload_register` callback includes `application/core/<Class>.php` for any class name starting with `MY_Addon_`. No such files exist in the base tree; addon installers drop them in.

---

## 4. Core classes (`application/core/`)

### 4.1 `MY_Controller.php` — base controllers

All classes live in one file.

| Class | Extends | Used by | What the constructor does |
|---|---|---|---|
| `MY_Controller` | `CI_Controller` | `Cron`, `App`, `Biometric` directly; parent of all below except `Front_Controller` | Loads `Db_manager` (selects DB connection), `license` config, helpers `language, directory, customfield, custom, mime`, ~120 models, libraries `Role, Smsgateway, QDMailer, Adler32, Aes, auth, module_lib, pushnotification, jsonlib, version_control`. Determines the UI language (admin session → student session → `sch_settings`) and loads every `language/<lang>/app_files/*.php` + `form_validation_lang` (lines 25-46). Defines `THEMES_DIR='themes'` and `BASE_URI`. |
| `Admin_Controller` | `MY_Controller` | 131 staff-panel controllers | `auth->is_logged_in()`; `check_license()` (stubbed to `return true;` at line 69); loads `rbac`, configs `app-config`, `ci-blog`, `custom_filed-config`. |
| `Student_Controller` | `MY_Controller` | 26 `user/*` controllers | If `sch_settings.maintenance_mode` → render `views/maintenance.php` and exit. Loads `studentmodule_lib`, `cart`, `app-config`; `auth->is_logged_in_user('student')` (forces class selection via `user/user/choose`). If **fee lock** is on (`check_lock_enabled()` in `custom_helper.php:68`) and the student has overdue fees beyond the grace period, every page except fee payment pages redirects to `user/user/fees` (lines 128-154). |
| `Studentgateway_Controller` | `MY_Controller` | 25 `user/gateway/*` payment controllers | Same auth as student, no maintenance/fee-lock checks. |
| `Public_Controller` | `MY_Controller` | `Site`, `Common` | No auth. Only for `site/userlogin` (and `gauthenticate/userlogin`) shows the maintenance page if maintenance mode is on. Note: staff login `site/login` stays reachable during maintenance by design. |
| `OnlineAdmission_Controller` | `MY_Controller` | 25 `onlineadmission/*` gateway controllers | No auth; loads `custom` helper. |
| `Parent_Controller` | `MY_Controller` | **No subclasses** in this tree | Would load `parentmodule_lib`, which **does not exist** in `libraries/`. Dead code. Parents actually use `Student_Controller` with `role = parent`. |
| `Front_Controller` | `CI_Controller` (not MY_Controller) | `Welcome` and `gateway_ins/*` | `check_installation()` (redirect to `install/start` if `config['installed']` is false and migrations disabled; if installed but `controllers/install` still exists it prints "Delete the install folder..." and dies). Loads DB, front models, school settings, maintenance check, Front CMS setting (`frontcms_setting_model->get()`), decides whether front CMS or only online admission is exposed, loads language. Provides `load_theme($view, $layout)` which renders `views/themes/<theme>/{header,home_slider,footer,layout|base_layout}`. |

`load_theme_form()` (lines 347-375) contains `count($menu_list > 0)` — passing a bool to `count()` throws `TypeError` on PHP 8. It appears unused (no callers found) but should be fixed or removed.

### 4.2 `MY_Model.php` — audit trail

`MY_Model::log($message, $record_id, $action)` inserts into the `logs` table (`message, user_id` (staff id), `record_id, ip_address, platform, agent, action, time`). Models call it after insert/update/delete using constants from `config/constants.php:106-109` (`INSERT_RECORD_CONSTANT`, `UPDATE_RECORD_CONSTANT`, `DELETE_RECORD_CONSTANT`, `IMPORT_RECORD_CONSTANT`). Viewed in `admin/audit`. See doc 03 §9.

---

## 5. Helpers (`application/helpers/`)

| Helper | Loaded | Key functions |
|---|---|---|
| `menu_helper.php` | autoload | `access_denied()` → `redirect('admin/unauthorized')`; `activate_menu`, `set_Topmenu/Submenu/SubSubmenu` (sidebar highlighting via session keys `top_menu`, `sub_menu`, `subsub_menu`); `main_menu_array()`, `activate_main_menu()`, `activate_submenu()`; `side_menu_list()` (DB-driven sidebar via `sidebarmenu_model`); `access_permission_sidebar_remove_pipe()` / `access_permission_remove_comma()` (parse sidebar permission expressions, doc 03 §6); installer helpers `update_config_installed()`, `update_autoload_installed()`, `delete_dir()`, `admin_url()`. |
| `custom_helper.php` | MY_Controller | `is_active_2fa()` (loads addon model `google_authenticator/gauth_model`), `is_subAttendence()`, `get_currency_list()`, `check_lock_enabled()` (student fee lock), `amountFormat()`, `convertBaseAmountCurrencyFormat()`, `convertCurrencyFormatToBaseAmount()` (multi-currency), `isJSON()`, `IsNullOrEmptyString()`, `img_time()` (cache-buster `?<time>`), `array_insert()`, `getIP()`, `getLocation()`, `getAgentDetail()`, date/session helpers. **Caution:** it defines `random_string()` returning `strtotime('Y-m-d H:i:s')` (i.e. `false`), which shadows CI's `string_helper::random_string()` because it is loaded first. |
| `customfield_helper.php` | MY_Controller | Custom-field rendering: `display_custom_fields($belongs_to, $rel_id)`, `render_*_field()` per type, `get_custom_field_value()`, `get_custom_table_values()`, `get_custom_fields()`, online-admission and student-profile-edit variants (§14). |
| `addon_helper.php` | `admin/Addons` | Addon installer utilities: `logMessage()` (→ `addons/error_log.txt`), `read_json()`, `execute_sql()`, `copyDirectory()`, `getDirectoryStructure()`, `createBackUpFiles()`, `deleteCopiedFiles()`, `updateLicense()` (doc 04). |
| `lang_helper.php` | on demand | `set_language($lang_id)` — switches the admin session language. |
| `csv_helper.php` | on demand | `array_to_csv()`, `query_to_csv()`. |
| `json_output_helper.php` | on demand | `json_output($status, $response)`. |
| `mime_helper.php` | MY_Controller | `find_file_type($mime)` — reverse lookup in `config/mimes.php`. |

---

## 6. Libraries (`application/libraries/`)

| Library | Purpose |
|---|---|
| `Auth` | Session checks (`logged_in`, `is_logged_in`, `is_logged_in_user`, `user_redirect`, `logout`), timezone init, and all **licence / update server calls** (`app_update`, `andapp_update`, `andapp_validate`, `addon_update`, `addon_update_check`, `multiupdate`, `checkupdate`, `autoupdate`, `import_dump`, `addonchk`). See docs 03 and 04. |
| `Rbac` | `hasPrivilege($category, $perm)` role-permission check; `module_permission()`. Doc 03. |
| `Role` | Sets login prefixes on the CI instance (`std`, `parent`, `teacher` ...) and `get_random_password()` (uses `rand()`, not cryptographically secure). |
| `Module_lib` | Loads `permission_group` rows → `hasActive($short_code)`, `hasModule($short_code)` (module enable/disable for staff side). |
| `Studentmodule_lib` | Loads `permission_student` rows → per-role (student/parent) `hasActive()`. |
| `Enc_lib` | `passHashEnc()` / `passHashDyc()` (bcrypt via `password_hash`/`password_verify`) for staff passwords; `encrypt()` / `dycrypt()` AES-256-CBC with **static hard-coded key and IV** (`<redacted>`) used for tokens, share links and decoding the licence-server URLs. |
| `Aes` | `validchk()` (AES-256-CBC with a hard-coded secret `<redacted>`, used by the disabled licence check), `encode()/decode()` (addon licence tokens), and legacy `encrypt()/decrypt()` using **`mcrypt_*` (removed in PHP 7.2)** — would fatal if called; no callers found. |
| `Adler32` | Adler-32 checksum (CCAvenue legacy gateway). |
| `Customlib` | Autoloaded "god" utility (2,300+ lines): session accessors (`getLoggedInUserData`, `getStaffID`, `getStaffRole`, `getUsersID`, `getUserRole`), school settings (currency, date/time formats, timezone), `getBaseUrl()` / `getFolderPath()` (per-branch URL/folder, used by media storage), `setUserLog()` (login log), `getAppVersion()` (7.1.0), date conversions, dropdown lists, barcode generation, CSRF helper `getCSRF()`. |
| `Db_manager` | Chooses DB connection group from `session admin.db_array.db_group` (multi-branch support), else `default`. Loaded first by `MY_Controller`. |
| `Media_storage` | Local file upload/download/delete abstraction (§15). |
| `Aws3` | Amazon S3 client (upload + presigned URLs). Depends on `course_model` (Online Course addon); not usable in the base install (§15). |
| `Aws_mail` | Amazon SES mail sending (used by `Mailer` when `email_type == aws_ses`). |
| `Mailer` | Composes and sends email via PHPMailer v6 (`third_party/PHPMailer/src`) with SMTP / sendmail / AWS SES based on the active `email_config` row. |
| `QDMailer` | Empty placeholder class. |
| `Mailgateway` | Builds templated emails (login credentials, fee receipts, etc.). |
| `Mailsmsconf` | Central notification dispatcher: `mailsms($event, $data)` maps events from `config/mailsms.php` to email/SMS/push templates. |
| `Smsgateway` | Central SMS dispatcher (3,000+ lines) selecting the configured provider. |
| SMS providers | `Africastalking_lib`, `Bulk_sms_lib`, `Clickatell`, `Customsms` (extension point for a custom gateway), `Mobireach_lib`, `Msgnineone` (MSG91), `Nexmo_lib`, `Smscountry`, `Smseg_lib`, `Textlocalsms`, `Twilio`. |
| `Pushnotification` | Firebase Cloud Messaging HTTP v1 sender using a service-account JSON at `application/third_party/firebase_notification_key.json` and a hard-coded FCM project. |
| Payment libs | `Paymentgateway`, `Paypal_lib`, `Paypal_payment` (omnipay), `Stripe_payment`, `Twocheckout_payment`, `Billplz_lib`, `Midtrans_lib`, `Mpesa_lib`, `Paymongo`, `Pesapal_lib`, `Walkingm_lib`, `Ccavenue_crypto`, `Paytm_lib/`. Used by `user/gateway/*`, `onlineadmission/*`, `gateway_ins/*`. |
| `Captchalib` | Generates image CAPTCHA (CI captcha helper, files in `backend/captcha_images/`, word in session `captchaCode`) and `is_captcha($page)` reading the `captcha` table. |
| `Form_builder` | Third-party Bootstrap form builder (Tyler Wall, MIT, v0.9.4) used for Front-CMS shortcode forms (§14). |
| `MY_Form_validation` | Empty extension of `CI_Form_validation` (hook point for custom rules). |
| `Datatables` | Server-side DataTables query helper. |
| `Ajax_pagination` | AJAX pagination (extends CI pagination behaviour). |
| `CSVReader` | CSV import parser with UTF-8 handling. |
| `Encoding_lib` | Wraps `third_party/Encoding.php` `toUTF8()`. |
| `ImageResize` | Image resize and video thumbnail generation. |
| `M_pdf` | mPDF factory (`load()`), temp dir `application/tmp`, Legal page, Roboto font. |
| `QR_Code` | QR code generation. |
| `Zend` | Loader for bundled Zend Framework 1 `Zend_Barcode`. |
| `Slug` | URL slug generator (Front CMS). |
| `Jsonlib` | `output($status, $array)` JSON response helper. |
| `Langconvert` | Machine translation of language files via the **Yandex Translate v1.5 API** (discontinued) with a hard-coded API key `<redacted>`. Used only by `admin/Language::migratelang()`. |
| `Version_control` | PHP version helpers `higher_version_8()`, `below_version_8()` (loaded everywhere, essentially unused). |
| `SaasValidation`, `ResourceQuota` | SaaS quota checks against `https://eminenterp.com/api` (currently not wired in; doc 04). |

---

## 7. Database access

- Driver `mysqli`, `char_set utf8`, `dbcollat utf8_general_ci`, `query_builder TRUE`, `save_queries TRUE` (`config/database.php:74-97`). Credentials: `<redacted>`.
- The installer **overwrites** `database.php` with a template that also iterates the `multi_branch` table (Multi Branch addon) to add `branch_<id>` connection groups (`controllers/install/Start.php:127-207`). The copy currently in the tree is the plain CI format without that loop.
- `Db_manager` swaps `$this->db` per request based on `session['admin']['db_array']['db_group']`, set to `'default'` at login (`Site.php:147-149`). The Multi Branch addon changes this.
- Most models use Query Builder; some raw SQL with concatenation exists (e.g. `Module_model::getPermissionByModulename()`, `Addons_model::getAddonVersions()`), so review input sources when touching them.

---

## 8. Configuration files (`application/config/`)

| File | Purpose / notable values |
|---|---|
| `config.php` | CI main config. `base_url = ''` (filled by installer), `index_page = ''`, `language = 'english'`, `enable_hooks = FALSE`, `subclass_prefix = 'MY_'`, `composer_autoload = FALSE`, `log_threshold = 0`, `encryption_key = ''`, sessions (§10), cookies (`cookie_secure FALSE`, `cookie_httponly FALSE`, `SameSite Lax`), `global_xss_filtering FALSE`, **`csrf_protection FALSE`** (token name `school_csrf_name`), custom keys `routine_session`, `routine_update`, and **`installed = false`** (line 519; installer flips it). |
| `database.php` | DB connection (§7). |
| `autoload.php` | §2.2. |
| `routes.php` | §3. |
| `constants.php` | CI constants plus **obfuscated licence-server endpoints** `DEBUG_SYSTEM*` (Enc_lib-encrypted URLs; decoded list in doc 04) and record-log message constants. |
| `ss-constants.php` | Duplicates `INSERT/UPDATE/DELETE_RECORD_CONSTANT` (not autoloaded). |
| `hooks.php` | Registers `pre_system` maintenance hook (inactive because hooks disabled). |
| `maintenance_config.php` | `maintenance_mode = FALSE`, `maintenance_ips = ['0.0.0.0','1.1.1.1']` — used only by the hook. |
| `license.php` | Licence values `envato_market_purchase_code`, `envato_market_username`, `SSLK` all hard-coded to `'valid'`, `app_ver = 0`; addon tokens `addon_prod`/`addon_ver` get appended here at runtime (doc 04). |
| `saas-config.php` | `saas_enabled = true` (doc 04). |
| `migration.php` | `migration_enabled = FALSE`, `migration_version = 125`, sequential, path `application/migrations/` (empty). |
| `app-config.php` | `adm_digit_length`, exam grading types, upload validation rules `image_validate`, `csv_validate`, `file_validate` (allowed MIME types/extensions, max sizes ~10 MB images / ~100 MB files). DB table `filetypes` (admin → File Types) overrides some of these at runtime. |
| `ci-blog.php` | Front CMS: content slugs (`page/`, `read/`, `events`, `notice`, `gallery`, `banner`), home slug, available themes, balance-master labels, course URL. |
| `custom_filed-config.php` | Custom field types (input, number, textarea, select, multiselect, checkbox, date_picker, date_picker_time, colorpicker, link) and target tables (`students`, `staff`). |
| `form-builder.php` | Front CMS shortcode forms `contact_us` and `complain` (fields + validation), CAPTCHA injected when enabled. |
| `front_office.php` | `meeting_with` options. |
| `mailsms.php` | Notification event keys (`student_admission`, `fee_submission`, `forgot_password`, `fees_reminder`, `online_classes`, ...), SMTP encryption/auth options, and `perm_category` used by `Rbac`. |
| `payroll.php` | Staff attendance codes, contract types, leave status, marital status, payroll status, payment modes, enquiry status, report search periods. |
| `thumbnail.php` | Thumbnail generation defaults (200px, `thumb_` prefix). |
| `doctypes.php`, `foreign_chars.php`, `mimes.php`, `smileys.php`, `user_agents.php`, `profiler.php`, `memcached.php` | Stock CI files (memcached config is unused). |

---

## 9. Sessions

`config/config.php:372-379`:

| Setting | Value | Note |
|---|---|---|
| `sess_driver` | `files` | |
| `sess_save_path` | `sys_get_temp_dir()` | Shared system temp; on shared hosting consider a private path. |
| `sess_cookie_name` | `ci_session` | |
| `sess_expiration` | `7200` (2 h) | |
| `sess_time_to_update` | `300` | Session ID is regenerated every 5 min. No explicit `sess_regenerate()` at login. |
| `sess_match_ip` | `FALSE` | |
| `sess_samesite` / `cookie_samesite` | `Lax` | |
| `cookie_httponly`, `cookie_secure` | `FALSE` | Should be `TRUE` in production (HTTPS). |

Session keys used by the app: `admin` (staff), `student` (students **and** parents), `current_class`, `session_array`, `top_menu`/`sub_menu`/`subsub_menu`/`inner_menu`, `redirect_to` / `redirect_to_user`, `captchaCode`, `front_site`, `version` (updater), `cart`. Full structures in doc 03 §4.

---

## 10. Caching

- No CI cache driver is used (`$this->load->driver('cache')` / `output->cache()` never called).
- DB query cache is off (`cache_on FALSE`).
- `memcached.php` exists but is unused.
- Browser cache-busting for images uses `img_time()` (`?<unix time>`), which disables caching of uploaded images entirely.

---

## 11. Logging

| Mechanism | Where | Notes |
|---|---|---|
| CI log | `log_threshold = 0` (off), path `application/logs/` | Only 7 `log_message()` calls in app code. Enable by setting threshold 1-4 and making `application/logs/` writable. |
| Audit trail | `logs` table via `MY_Model::log()` | CRUD messages with staff id, IP, UA. UI: `admin/audit`. |
| Login log | `userlog` table via `Customlib::setUserLog()` | Written on successful staff/student/parent login. UI: `admin/userlog`. |
| Addon installer log | `FCPATH/addons/error_log.txt` via `logMessage()` | Plain text, web-reachable. |

---

## 12. Error handling

- `SHOW_DEBUG_BACKTRACE = TRUE` (`config/constants.php:15`); PHP error display depends on `ENVIRONMENT` in the (missing) `index.php`. Use `production` in live deployments.
- `db_debug = (ENVIRONMENT !== 'production')`.
- Error views: `views/errors/html/*` and `views/errors/cli/*` (stock CI plus `error_404system.php`), `views/errors/error_message.php`.
- 404s route to `welcome/show_404` (`404_override`). `School::show_404()` also exists.
- Permission failures: `access_denied()` → `admin/unauthorized` (view `unauthorized.php`).
- JSON endpoints generally return `{"status":..., "error":..., "message":...}` built by hand.

---

## 13. Maintenance mode

There are two independent mechanisms:

1. **Database flag (active)** — `sch_settings.maintenance_mode`, toggled in *System Settings → Maintenance* (`Schsettings.php:820-831`, view `views/setting/maintenance.php`). Checked in `Student_Controller` (all student/parent pages), `Public_Controller` (only `site/userlogin`), and `Front_Controller` (front site). When on, `views/maintenance.php` is rendered. **Staff panel (`Admin_Controller`) and `site/login` are not blocked**, so staff can keep working.
2. **Hook + file config (inactive)** — `hooks/maintenance_hook.php` checks `config/maintenance_config.php` (`maintenance_mode`, IP whitelist) at `pre_system`. It only runs if `enable_hooks` is set to `TRUE` in `config.php`. Blocks everyone except whitelisted IPs.

---

## 14. Multi-language mechanism

- **Packs**: `application/language/<Name>/` for 77 languages. Each has `app_files/system_lang.php` (all UI strings as `$lang['key'] = "..."`), `db_lang.php`, `form_validation_lang.php`.
- **Selection** (`MY_Controller.php:25-46`): `session admin.language.language` → `session student.language.language` → `sch_settings` default language (`languages` table joined to `sch_settings.lang_id`). All files in `app_files/` are loaded on every request. `Front_Controller` uses the school default.
- **Usage**: `$this->lang->line('key')` in controllers/views; `lang('key')` inside config files (e.g. `payroll.php`).
- **RTL**: `languages.is_rtl` → session `is_rtl = enabled|disabled`; views then include `backend/rtl/` CSS.
- **Admin management** (`admin/Language.php`): list/enable languages, set default, per-user language (`user_language`), create a new language by copying `language/English` (`create()`), edit phrases (`addPharses`), and `migratelang()` which calls `Langconvert::yandexTranslate()` (Yandex API v1.5 — discontinued; treat as broken). `update_520()` references Google Translate v2 with an empty API key.
- **Case sensitivity**: packs are named `English`, `Hindi`, ...; `config['language'] = 'english'` is only a fallback. On case-sensitive filesystems ensure `languages.language` values match folder names exactly.
- To add a phrase: add `$lang['my_key'] = "..."` to `English/app_files/system_lang.php` **and** every other pack you ship (missing keys return `FALSE`/empty).

---

## 15. Custom fields and form builder

### 15.1 Custom fields (students / staff)

- Tables: `custom_fields` (`name, belong_to, type, bs_column, validation, field_values, show_table, visible_on_table, weight, is_active`) and `custom_field_values` (`belong_table_id, custom_field_id, field_value`). Online admission uses parallel `onlineadmission_custom_field_value` functions.
- Admin UI: `admin/customfield` (permission `custom_fields`), with drag-order (`updateorder`).
- Types from `config/custom_filed-config.php`; targets `students`, `staff`.
- Rendering: `display_custom_fields('students', $id)` in create/edit views emits inputs named `custom_fields[<belong_to>][<field_id>]`.
- Saving pattern (e.g. `Student::create()`): read `custom_fields[students]`, implode multi-values with `,`, then `customfield_model->insertRecord($array, $insert_id)` / `updateRecord()`.
- Visibility of *system* fields (e.g. hide "blood group") is controlled separately by `admin/systemfield` → columns on `sch_settings`.

### 15.2 Front CMS form builder

A CMS page whose description contains `[form-builder:contact_us]` or `[form-builder:complain]` gets the form defined in `config/form-builder.php`; `Welcome::page()` sets validation rules from the config and on submit stores a visitor enquiry or complaint (`controllers/Welcome.php:126-175`). CAPTCHA is inserted when enabled for `contact_us` / `complain`.

---

## 16. Media storage abstraction

`application/libraries/Media_storage.php` — **local filesystem only**:

| Method | Behaviour |
|---|---|
| `fileupload($field, $path)` | Moves `$_FILES[$field]` to `Customlib::getFolderPath() . $path . <time>-<uniqid>!<original name>`; returns the stored name. |
| `filedownload($name, $path)` | Reads `folder_path/$path/$name` and `force_download()` with the original name (text after `!`). |
| `fileview($name)` | Returns the original name. |
| `getImageURL($name)` | `Customlib::getBaseUrl() . $name . img_time()`. |
| `filedelete($name, $path)` | Unlinks the file. |

- `folder_path` / `base_url` come from `sch_settings` (set per branch by the Multi Branch addon) and are cached in session `db_array`. Empty `folder_path` means relative to the web root.
- The library does **not** validate type/size itself; each controller does (typically `handle_upload` callbacks using `filetype_model` limits and `app-config` MIME lists).
- `Customlib::getFolderPath()` has a bug in its fallback branch (assigns `$base_url` instead of `$folder_path`, `Customlib.php:57-60`), which yields an undefined variable when called without a session; works only because the result is compared to `""`.
- **S3**: `Aws3` (S3Client from `third_party/omnipay/vendor/aws`) exists for the Online Course addon (credentials from `course_model->getAwsS3Settings()`), providing `uploadFile()` and 30-minute presigned `generateUrl()`. There is no switch to send general uploads to S3.
- Uploads are served directly from `uploads/`; there is no `.htaccess` disabling script execution there. Add one (see 02 doc).

---

## 17. Extension guidance

- New staff page: controller in `controllers/admin/` extending `Admin_Controller`, check `rbac->hasPrivilege('<perm_category.short_code>', 'can_view|can_add|can_edit|can_delete')` in every action (including AJAX/POST actions), add a `permission_category` row and a `sidebar_sub_menus` row (doc 03).
- New student page: controller in `controllers/user/` extending `Student_Controller`, gate on `studentmodule_lib->hasActive('<permission_student.short_code>')`.
- New model: extend `MY_Model` and call `$this->log(...)` for auditability.
- New strings: add keys to language packs.
- New config: add a file in `config/` and `$this->config->load('name')` where needed; avoid editing files the app rewrites at runtime (`config.php`, `database.php`, `license.php`) with complex formatting, because the installer and licence code patch them with `str_replace`.
