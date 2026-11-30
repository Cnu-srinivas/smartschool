# 02 — Installation & Deployment

> Scope: server requirements, the web installer, database setup, configuration values, file permissions, cron jobs, backup/restore, migrations, the core updater and PHP 7/8 notes.
>
> All real credentials, keys and tokens are shown as `<redacted>`.

---

## 0. Before you start: the missing front controller

This source tree has **no `index.php` in the web root**. The root `.htaccess` rewrites every request to `index.php?/$1`, so nothing works until it is restored. Use the stock CodeIgniter **3.1.13** `index.php` and set:

```php
define('ENVIRONMENT', isset($_SERVER['CI_ENV']) ? $_SERVER['CI_ENV'] : 'production');
$system_path        = 'system';
$application_folder = 'application';
```

`ENVIRONMENT` is required by `application/config/database.php` (`'db_debug' => (ENVIRONMENT !== 'production')`) and by the `database.php` the installer writes.

---

## 1. Server requirements

The installer's requirement check (`application/controllers/install/requirements.php`) enforces:

| Requirement | Check | Line |
|---|---|---|
| PHP **8.1+** | `phpversion() < "8.1"` → error | 3 |
| `mysqli` extension | `extension_loaded('mysqli')` | 9 |
| `gd` extension | CAPTCHA, image resize | 15 |
| `curl` extension | licence server, SMS/payment gateways, FCM, SaaS API | 21 |
| `mbstring` extension | | 27 |
| `allow_url_fopen = On` | | 33 |
| `zip` extension | updater and addon installer (`ZipArchive`) | 39 |
| `application/config/config.php` writable | installer writes `installed = true` and `base_url` | 45 |
| `application/config/database.php` writable | installer writes DB credentials | 51 |
| `FCPATH/temp` writable | core updater | 57 |

Not checked, but needed in practice:

- **Apache with `mod_rewrite`** (or nginx with an equivalent `try_files $uri $uri/ /index.php?/$uri;`).
- **MySQL 8 / MariaDB 10.x**: the dump uses `int` without display width and `utf8mb3`/`utf8mb4` charsets and `NO_AUTO_VALUE_ON_ZERO` (`database.sql:7-15`).
- `openssl` (Enc_lib, Aes), `json`, `fileinfo` recommended.
- `mcrypt` is **not** required (the `Aes::encrypt/decrypt` methods that use it are dead code).
- Enough `upload_max_filesize` / `post_max_size` for the configured limits (`app-config.php`: images ~10 MB, files/CSV ~100 MB; backup restore accepts up to 100 MB).
- Outbound HTTPS to `sstrace.qdocs.in` (licence/updates/addons), `eminenterp.com` (SaaS, if enabled), `fcm.googleapis.com` (push), and the SMS/payment/mail providers you configure.

Note the PHP check uses string comparison (`"8.0.30" < "8.1"` is true, but e.g. `"10.0"` would compare incorrectly) — fine for current PHP versions.

---

## 2. Web installer flow

Entry: any front-site request while `config['installed'] == false` and `migration_enabled == false` redirects to `install/start` (`Front_Controller::check_installation()` in `application/core/MY_Controller.php:377-391`, duplicated in `Site::check_installation()`).

Controller: `application/controllers/install/Start.php` (extends `CI_Controller`), view `install/html.php`.

| Step | Trigger | What happens |
|---|---|---|
| 1. Requirements | GET `install/start` | `requirements.php` table; "Database Setup" button posts `requirements_success`. |
| 2. Database | POST `step=2` with `hostname`, `database`, `username`, `password` | Validates fields (password may be empty only on `localhost`/`[::1]`), tests with `mysqli_connect`, then `write_db_config()` **overwrites `application/config/database.php`** with a template (lines 132-197) that also loads `multi_branch` rows as extra DB groups when that table exists. |
| 3. Admin account | POST `step=3` with `admin_email`, `admin_password`, `admin_passwordr` | Reads `controllers/install/database.sql` and runs it with `mysqli_multi_query` (191 tables + seed data), then inserts the first staff user (`employee_id 9000`, name "Super Admin", bcrypt password via `Enc_lib::passHashEnc`) and `staff_roles` with `role_id = 7` (Super Admin). Calls `update_config_installed()` (sets `$config['installed'] = true;` and `$config['base_url'] = '<site_url()>';` via `str_replace` in `config.php`) and `update_autoload_installed()` (menu_helper.php:54-93). |
| 4. Finish | | Page tells you to delete the installer; link `install/start/delete_install_dir` recursively deletes `application/controllers/install` and redirects to `site/login`. |

After installation, if `application/controllers/install/` still exists, every front/login request dies with *"Delete the install folder from application/controllers/install"* (`MY_Controller.php:385-388`, `Site.php:38-41`).

Installer caveats:

- `update_config_installed()` only works if the lines in `config.php` are **exactly** `$config['installed'] = false;` and `$config['base_url'] = '';`. Don't reformat them.
- The installer has no CSRF/auth: anyone can run it while `installed == false`. Don't expose a fresh copy publicly before installing.
- The `Start` controller is reachable only while the `install` folder exists — deleting it is the real lock.
- The installer does not create `temp/`, `backup/*`, `uploads/*` permissions for you.

---

## 3. Manual database setup (without the web installer)

1. Create a database (utf8mb4 recommended).
2. Import `application/controllers/install/database.sql`.
3. Insert the super admin:
   ```sql
   INSERT INTO staff (employee_id, name, dob, gender, email, password, is_active)
   VALUES ('9000','Super Admin','2020-01-01','Male','admin@example.com', '<bcrypt hash>', 1);
   INSERT INTO staff_roles (staff_id, role_id) VALUES (LAST_INSERT_ID(), 7);
   ```
   Generate the hash with `php -r "echo password_hash('secret', PASSWORD_DEFAULT);"`.
4. Edit `application/config/database.php` (hostname/username/password/database = `<redacted>` in the shipped copy).
5. Edit `application/config/config.php`: `$config['base_url'] = 'https://your.host/';` and `$config['installed'] = true;`.
6. Delete `application/controllers/install/`.

---

## 4. Configuration values to set

| File | Key | Recommended value |
|---|---|---|
| `index.php` | `ENVIRONMENT` | `production` |
| `config/config.php` | `base_url` | Full URL with trailing slash. |
| | `installed` | `true` |
| | `encryption_key` | Set a random 32-byte key (currently `''`; CI Encryption library is not used by the app, but set it anyway). |
| | `log_threshold` | `1` (errors) in production; make `application/logs/` writable. |
| | `cookie_secure`, `cookie_httponly` | `TRUE` under HTTPS. |
| | `sess_save_path` | A private writable directory instead of `sys_get_temp_dir()` on shared hosts. |
| | `csrf_protection` | Currently `FALSE`. Enabling it requires every form/AJAX post to include `school_csrf_name` (`Customlib::getCSRF()` exists) and adding payment-gateway callbacks to `csrf_exclude_uris`. Test thoroughly. |
| | `proxy_ips` | Set when behind a load balancer so login logs record real IPs. |
| `config/database.php` | `hostname`, `username`, `password`, `database` | Your DB (`<redacted>` in repo). |
| `config/saas-config.php` | `saas_enabled` | `false` unless you operate the EminentERP SaaS backend (see doc 04). |
| `config/license.php` | — | Managed by the app; see doc 04. |
| Admin UI → System Settings | School name, session, timezone, currency, date format, language, email (SMTP/SES), SMS gateway, payment gateways, **cron secret key**, file types, captcha, maintenance. |

---

## 5. File permissions

Writable by the web server user (the installer suggests 755 directories owned by the web user):

| Path | Why |
|---|---|
| `application/config/config.php`, `application/config/database.php` | Installer writes them. |
| `application/config/license.php` | Written by purchase-code registration, Android-app registration, addon registration/uninstall (`Auth::app_update`, `andapp_update`, `addon_update`, `addon_helper::updateLicense`). |
| `application/language/` | Creating/editing languages writes files here (`admin/Language`). |
| `application/tmp/` | mPDF temp/fonts. |
| `application/logs/` | If logging enabled. |
| `temp/` | Core updater download/extract. |
| `backup/database_backup/`, `backup/temp_uploaded/` | DB backups and restore uploads. |
| `uploads/` and all sub-folders | All user uploads. |
| `backend/captcha_images/` | CAPTCHA images. |
| Web root (`FCPATH`) | The addon installer creates `addons/` and **copies addon files over the whole tree**; the core updater also copies files into `.`. If you lock the tree down, addon install/update will fail. |

Hardening (strongly recommended, not shipped):

```apache
# application/.htaccess  (missing in this copy)
Require all denied

# backup/.htaccess
Require all denied

# uploads/.htaccess and addons/.htaccess — do not execute scripts
<FilesMatch "\.(php|phtml|phar|php\d)$">
    Require all denied
</FilesMatch>
```

Without these, `application/controllers/install/database.sql`, `application/third_party/firebase_notification_key.json` (contains a Google service-account private key), `addons/error_log.txt`, and **database backups in `backup/database_backup/`** (predictable names `db_ver_7.1.0_YYYY-MM-DD_HH-ii-ss.sql`) may be downloadable. Also add `docs/` to the deny list if deploying it.

---

## 6. Cron jobs (`application/controllers/Cron.php`)

`Cron` extends `MY_Controller` (no login). The secret is `sch_settings.cron_secret_key`, generated from **System Settings → Backup / Restore** (`admin/admin/addCronsecretkey/<id>` → 25 random chars via `mt_rand`, `Admin.php:861-879`). The key is displayed on the backup page (`views/admin/backup.php:108-123`).

| Method | URL | Key check | What it does |
|---|---|---|---|
| `index($key)` | `/cron/<KEY>` (route `cron/(:any)` → `cron/index/$1`) | `$key != "" && cron_key == $key`, else prints "Invalid Key..." | Runs `autobackup`, `feereminder`, `eventreminder`, `schedulesmsemails` in sequence. |
| `autobackup($key)` | `/cron/autobackup/<KEY>` | Only runs if key non-empty and matches | `dbutil->backup()` (full dump with DROP + INSERT) to `./backup/database_backup/db_ver_<ver>_<datetime>.sql`. No rotation — old dumps accumulate. |
| `feereminder($key)` | `/cron/feereminder/<KEY>` | same | For each active `fees_reminder` row ("before"/"after" N days): finds fee types due on that date, computes deposit/due per student, and sends `fees_reminder` email/SMS via `Mailsmsconf`. **Bug:** transport-fee reminders use a hard-coded date `$dt = "2022-09-09"` (lines 153 and 216), so transport reminders effectively never match current dues. |
| `eventreminder($key)` | `/cron/eventreminder/<KEY>` | same | If `sch_settings.event_reminder == 'enabled'`, emails attendees of calendar events occurring in `calendar_event_reminder` days. |
| `schedulesmsemails($key)` | `/cron/schedulesmsemails/<anything>` | **No key check at all** (lines 336-389) | Sends due scheduled messages from `messages` (email via `Mailer::compose_mail`, SMS via `Smsgateway::sendSMS`) and marks them `sent = 1`. `messages_model->get_scheduledata()` selects `(minute match AND is_schedule=1) OR sent=0`, then PHP filters `schedule_date_time <= now`. Reachable by anyone with a 2-segment URL. |
| `student_attendance($key)` | `/cron/student_attendance/<KEY>` | Inverted logic: rejects only when key is non-empty **and** wrong; an empty key would pass (not reachable via URL because `/cron/student_attendance` alone hits the `cron/(:any)` route) | Inserts attendance type **4 = Absent** for every student in the current session who has no attendance row today, restricted by a hard-coded `class_section_times.time >= '11:00:00'` in `Class_section_time_model::getAttendanceNotSubmittedByTime()`. The `$time` argument is unused. |

Recommended crontab (adjust host/key; `<KEY>` = `<redacted>`):

```cron
# Daily: backup + fee reminders + event reminders + scheduled messages
0 1 * * *   curl -fsS https://school.example.com/cron/<KEY> >/dev/null
# Scheduled email/SMS: every 5 minutes (index already calls it daily; this gives timely delivery)
*/5 * * * * curl -fsS https://school.example.com/cron/schedulesmsemails/<KEY> >/dev/null
# Optional: auto-mark absentees once per day after the attendance cut-off
30 17 * * 1-6 curl -fsS https://school.example.com/cron/student_attendance/<KEY> >/dev/null
```

CLI alternative once `index.php` is restored: `php /path/index.php cron index <KEY>`.

Notes:
- Timezone: `Cron::__construct` sets `date_default_timezone_set(sch_settings.timezone)`.
- Running `/cron/<KEY>` more than once a day will send duplicate fee/event reminders (no "already sent" tracking).
- Backups accumulate forever; add an external cleanup (`find backup/database_backup -mtime +30 -delete`).

---

## 7. Backup and restore

### 7.1 Admin backup page — `admin/admin/backup` (`controllers/admin/Admin.php:518-652`)

Permission: `backup` → `can_view` (delete needs `can_delete`).

| Action (`POST backup=`) | Behaviour |
|---|---|
| `backup` | `dbutil->backup()` of all tables → `./backup/database_backup/db_ver_<app ver>_<Y-m-d_H-i-s>.sql`. (A `force_download` after `redirect()` is unreachable.) |
| `restore` + `filename` | Reads `./backup/database_backup/<filename>` line-by-line and executes statements with a **new `mysqli_connect('localhost', ...)`** using the current DB credentials. Hard-coded `localhost` means restore fails if the DB is on another host. Errors are collected but not shown. |
| `upload` + file | `handle_upload` accepts only `.sql` with MIME `application/octet-stream`, ≤ 100 MB; the file is saved to `./backup/temp_uploaded/db-<datetime>.sql` and executed the same way. |
| `downloadbackup/<file>` | Downloads a dump. **No permission check** — any logged-in staff member can download a full DB dump (`Admin.php:722-729`). |
| `dropbackup/<file>` | Deletes a dump (checks `backup/can_delete`). |

The same page manages the cron secret key (§6).

### 7.2 Folder layout

```
backup/
  database_backup/   # dumps from UI and cron
  temp_uploaded/     # uploaded .sql files for restore (not deleted after restore)
  _tmp/              # unused
  index.html
```

Only the database is backed up. **Back up `uploads/` separately** (and `application/config/`, `application/language/` if customised).

### 7.3 Recommended external backup

```bash
mysqldump --single-transaction --routines -u <user> -p <db> | gzip > /secure/ss-$(date +%F).sql.gz
tar czf /secure/ss-uploads-$(date +%F).tgz uploads application/config application/language
```

---

## 8. Migrations

- `application/migrations/` is **empty**; `config/migration.php` has `migration_enabled = FALSE`, `migration_version = 125`, table `migrations` (the table exists in `database.sql:2113`).
- `controllers/Migrate.php` (extends `CI_Controller`, **no authentication**) calls `$this->migration->current()`. With migrations disabled it only shows a CI error. If you enable migrations, protect or remove this controller.
- Schema changes are actually delivered by the vendor **updater** (`db_import.sql` inside update ZIPs, §9) and by **addon installers** (`installer/install/db/db.sql`, doc 04).
- If you maintain the codebase yourself, either (a) adopt CI migrations (set `migration_enabled TRUE`, add `NNN_description.php` files, run `/migrate` from CLI only), or (b) keep versioned SQL files in your own repo. Do not rely on the vendor updater once the code has diverged — it overwrites files.

---

## 9. Core updater (`admin/updater`)

Controller `application/controllers/admin/Updater.php`; logic in `Auth::checkupdate()` / `Auth::autoupdate()` (`application/libraries/Auth.php:645-720, 837-880`).

- Permission: `hasPrivilege('superadmin','can_view')` — there is no such permission category, so effectively **Super Admin only** (Super Admin bypasses all checks).
- **Check** (`GET admin/updater`): POSTs `sslk` (licence key from `config/license.php`, currently `'valid'`), `site_url`, `app_version` (7.1.0) to `https://sstrace.qdocs.in/postlic/checkupdate`. On 200 with `version.nxtversion` / `version.filename`, stores them in session `version`.
- **Update** (`POST admin/updater`): POSTs the same fields to `https://sstrace.qdocs.in/postlic/versionupdate`. If the response is `application/zip`:
  1. saves to `./temp/<filename>`, extracts into `./temp/`,
  2. executes `./temp/<name>/db_import.sql` statement by statement (`import_dump`),
  3. **recursively copies `./temp/<name>/*` over the web root** (`recurse_copy(..., '.')`),
  4. deletes temp files.
- There is no signature/checksum verification of the ZIP, and all cURL calls in `Auth` disable TLS verification (`CURLOPT_SSL_VERIFYPEER/VERIFYHOST = 0`). An attacker able to intercept or spoof `sstrace.qdocs.in` could push arbitrary code. With the licence key hard-coded to `'valid'` the vendor server will very likely refuse updates anyway.
- Always take a full file + DB backup before using it; local modifications are overwritten without merge.

---

## 10. PHP 7 / 8 compatibility notes

| Item | Status |
|---|---|
| Declared minimum | PHP **8.1** (installer). CI 3.1.13 officially supports PHP 8.1/8.2 with deprecation notices on 8.2+ (dynamic properties). |
| Dynamic properties | Many classes set undeclared properties (`$this->CI` in `Role`, `Module_lib`, `Rbac`, `Media_storage`; `$this->school_details`, `$this->sch_setting` in controllers). **PHP 8.2+ emits deprecation notices**; PHP 9 would break. Add `#[\AllowDynamicProperties]` or declare properties. |
| `count()` on non-countable | `MY_Controller::load_theme_form()` `count($menu_list > 0)` → `TypeError` on PHP 8 (method appears unused). |
| `mcrypt_*` | Used in `Aes::encrypt/decrypt` — fatal on PHP ≥ 7.2 if called (no callers found). |
| Undefined index/variable warnings | e.g. `Module_lib::hasActive()` on an unknown module (`$this->modules[$module]`), `Customlib::getFolderPath()` fallback; PHP 8 raises these to warnings. Keep `display_errors` off in production. |
| `json_decode(null)` | `SaasValidation` passes the result of `ResourceQuota::getResourceLimit()` (which can be `null`) to `json_decode` → deprecation on 8.1+. |
| `Version_control` library | Helper to branch on PHP version; practically unused. |
| Composer vendor | `third_party/omnipay/vendor` (mpdf 7.x/8.x, google/apiclient 2.7, omnipay 3, aws-sdk). Some of these versions are old; check PHP 8.2/8.3 support before upgrading PHP. |
| Legacy PHPMailer | `application/libraries/PHPMailer` (v5, uses `get_magic_quotes_runtime`) is not used by `Mailer` (which uses v6 in `third_party/PHPMailer/src`). Safe to remove after grep. |
| String version check | `phpversion() < "8.1"` in requirements. |

---

## 11. Deployment checklist

1. Restore `index.php`, set `ENVIRONMENT=production`.
2. Add `.htaccess` deny rules for `application/`, `backup/`, `docs/`; disable PHP execution in `uploads/` and `addons/`.
3. HTTPS; set `cookie_secure`/`cookie_httponly`.
4. Run installer, delete `application/controllers/install/`.
5. Set `saas_enabled = false` unless used.
6. Generate cron key; install crontab (§6).
7. Configure SMTP/SMS/payment gateways in the admin UI.
8. Restrict `/migrate` and `/cron/schedulesmsemails` at the web-server level if not needed publicly.
9. Set up external DB + uploads backups and backup rotation.
10. Rotate/replace embedded third-party secrets (Firebase service account, Zoom token in `App::zoom`, Yandex key) — see doc 03/04 risk lists.
