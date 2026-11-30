# 04 — Addons, Updates, SaaS Quotas & Licensing

> Scope: the addon system (catalogue, upload, install, update, uninstall, registration), the core updater, the licence mechanism and where it is bypassed in this copy, and the SaaS resource-quota integration with `https://eminenterp.com/api`.
>
> This document describes the code factually. Purchase codes, tokens, keys and credentials are shown as `<redacted>`. The licence-server URLs below are stored encrypted in `application/config/constants.php` and were decoded with `Enc_lib::dycrypt()` for documentation; they are endpoints, not secrets.

---

## 1. Vendor server endpoints

`application/config/constants.php:17-33` defines Base64/AES-encrypted constants that `Auth` decrypts at call time with `Enc_lib::dycrypt()` (static key, see doc 03):

| Constant | Decrypted URL | Used by |
|---|---|---|
| `DEBUG_SYSTEM` | `https://sstrace.qdocs.in/postlic` | (no caller found) |
| `DEBUG_SYSTEM_UPDATE` | `https://sstrace.qdocs.in/postlic/verify` | `Auth::app_update()` — register core purchase code |
| `DEBUG_SYSTEM_CHECK_UPDATE` | `https://sstrace.qdocs.in/postlic/checkupdate` | `Auth::checkupdate()` |
| `DEBUG_SYSTEM_AUTO_UPDATE` | `https://sstrace.qdocs.in/postlic/versionupdate` | `Auth::autoupdate()` |
| `DEBUG_SYSTEM_APP` | `https://sstrace.qdocs.in/AppRegister/verify` | `Auth::andapp_update()` — register Android app |
| `DEBUG_SYSTEM_APP_REG` | `https://sstrace.qdocs.in/AppRegister/check_app_register` | `Auth::andapp_validate()` (stubbed) |
| `DEBUG_SYSTEM_ADDON` | `https://sstrace.qdocs.in/addon/verify` | `Auth::addon_update()` — register an addon |
| `DEBUG_SYSTEM_MBANCH` | `https://sstrace.qdocs.in/branch/verify` | `Auth::multiupdate()` — Multi Branch addon branch registration |
| `DEBUG_SYSTEM_ADD_CK` | `https://sstrace.qdocs.in/addon/update_verify` | `Auth::addon_update_check()` — verify before addon update |

All these cURL calls set `CURLOPT_SSL_VERIFYPEER = 0` and `CURLOPT_SSL_VERIFYHOST = 0` (TLS certificate verification disabled).

---

## 2. Licensing

### 2.1 Stored values — `application/config/license.php`

```php
$config['envato_market_purchase_code'] = 'valid';
$config['envato_market_username']      = 'valid';
$config['SSLK']                        = 'valid';   // "Smart School Licence Key"
$config['app_ver']                     = 0;         // Android app registered flag
// appended at runtime by addon registration:
// $config['addon_prod'] = array('<token>', ...);
// $config['addon_ver']  = array('<licence>', ...);
```

The file is loaded on every request by `MY_Controller` (`$this->config->load('license')`) and is **rewritten by the application** via `str_replace`/`file_put_contents`, so it must stay writable and its line formats must not be changed.

### 2.2 How the licence check was designed to work

1. **Registration** (`admin/admin/updatePurchaseCode` → `Auth::app_update()`, `libraries/Auth.php:320-366`): POSTs `email`, `purchase_code`, `base_url` to `/postlic/verify`. On HTTP 200 it replaces `$config['SSLK'] = ''` with `$config['SSLK'] = '<response>'` in `license.php`.
2. **Per-request validation** (`Admin_Controller::check_license()`, `application/core/MY_Controller.php:67-90`): if `SSLK` is non-empty it must match `^[A-Z0-9]{6}-[A-Z0-9]{6}-[A-Z0-9]{6}-` and contain `Aes::validchk('encrypt', base_url())` (the site URL encrypted with a hard-coded secret `<redacted>`). Otherwise `update_ss_routine()` blanks `SSLK` in `license.php`.
3. **Nag banner**: `views/layout/header.php:78-87` shows "You are using unregistered version of Smart School..." with a registration modal when `SSLK == ""`. The key is also echoed into page JavaScript as `chk_validate` (line 68).
4. **Android app**: `Auth::andapp_update()` registers and flips `app_ver` 0→1; `Auth::andapp_validate()` asks `/AppRegister/check_app_register` whether this `SSLK`+`base_url` is registered; used by `Schsettings::mobileapp()` to show the mobile-app settings state.
5. **Addons**: `Auth::addonchk($prod)` decrypts each `addon_ver[i]` with `Aes::decode($ver, addon_prod[i])`, expecting `"<product short name>!!<base_url>"`; it returns true if the product (or the bundle code `ssabp`) matches for this `base_url()`.

### 2.3 Where it is bypassed in this copy (factual)

| Location | Code | Effect |
|---|---|---|
| `application/config/license.php` | `SSLK`, purchase code, username = `'valid'` | Non-empty key → no "unregistered" banner. |
| `application/core/MY_Controller.php:69` | `return true;` as the first statement of `check_license()` | Format/URL check never runs; `update_ss_routine()` unreachable. |
| `application/libraries/Auth.php:476` | `return true;` as the first statement of `andapp_validate()` | Mobile app always treated as registered; no call to `/AppRegister/check_app_register`. |
| `application/libraries/Auth.php:890` | `return true;` as the first statement of `addonchk()` | All addon licence gates (sidebar `addon_permission`, student menu Online Course / Zoom / Gmeet, addon catalogue "Register" button) pass. |

Consequences for maintainers:
- The vendor server will likely reject `checkupdate`/`versionupdate`/`addon/update_verify` for `sslk = 'valid'`, so the built-in core updater and addon update verification should be assumed **non-functional**. Treat this codebase as self-maintained.
- The registration forms still exist and, if used, will send the entered email/purchase code and your site URL to `sstrace.qdocs.in` and **modify `license.php`**.
- Licensing is a legal matter between the operator and the vendor (Envato/CodeCanyon licence); this document only records how the code behaves.

---

## 3. Addon system

### 3.1 Data model

`addons` (`controllers/install/database.sql:23-47`):

| Column | Meaning |
|---|---|
| `product_id` | Vendor product id (CodeCanyon item id). |
| `name`, `description`, `image`, `article_link` | Catalogue display; `article_link` is the "Buy Now" URL. |
| `config_name` | Addon config file name (e.g. `zoom-config`), loaded with `$this->load->config($config_name, TRUE, TRUE)` by the catalogue to read `addon_ver`. |
| `short_name` | Licence product code (e.g. `sszlc`). |
| `directory` | Expected upload ZIP / folder name under `addons/`. |
| `current_version` | NULL = not installed; otherwise installed version. |
| `installation_by`, `unistall_by`, `uninstall_version`, `last_update` | Audit fields. |
| `addon_prod`, `addon_ver` | Licence token/licence stored after registration. |
| `current_stage` | Comment: 0 = buy, 1 = folder available, 2 = installed (the UI actually derives state from the folder and `current_version`). |
| `product_order` | Catalogue order. |

`addon_versions`: `addon_id, version, version_order, folder_path, sort_description` — the ordered upgrade path, populated from the ZIP's `addon_info.json`.

### 3.2 Addons shipped in the catalogue (seed data)

| # | Name | `product_id` | `short_name` | `directory` | `config_name` | Module code(s) referenced in base code |
|---|---|---|---|---|---|---|
| 1 | Smart School CBSE Examination | 47443722 | `sscbse` | `cbse_examination` | `cbse-config` | `cbseexam` (route `cbseexam`, `Welcome::cbseexam`, student menu) |
| 2 | Smart School Two Factor Authentication | 44278049 | `sstfa` | `two_factor_authentication` | `google-authenticate-config` | `google_authenticator` (login redirects to `gauthenticate/*`, `is_active_2fa()`) |
| 3 | Smart School Multi Branch | 44277916 | `ssmb` | `multi_branch` | `multibranch-config` | `multi_branch` (`Db_manager`, `database.php` branch groups, `Auth::multiupdate`, `branch_cookie`) |
| 4 | Smart School Behaviour Records | 44247532 | `ssbr` | `behavior_records` | `behaviour-report-config` | `behaviour_records` |
| 5 | Smart School Online Course | 33101540 | `ssoclc` | `online_course` | `onlinecourse-config` | `online_course` (route `online_course → course`, `Aws3`/`course_model`, 60+ references) |
| 6 | Smart School Zoom Live Classes | 27492043 | `sszlc` | `zoom_live_class` | `zoom-config` | `zoom_live_classes` / student `live_classes` |
| 7 | Smart School Gmeet Live Class | 28941973 | `ssglc` | `gmeet_live_class` | `gmeet-config` | `gmeet_live_classes` |
| 8 | Smart School QR Code Attendance | 50336584 | `ssqra` | `qr_code_attendance` | `qrattendance-config` | `attendence_type.for_qr_attendance`, `sch_settings.scan_code_type` |
| 9 | Smart School Quick Fees Create | 57220011 | `ssqfc` | `quick_fees_create` | `quickfees-config` | — |
| 10 | Smart School Thermal Print | 57219905 | `sstpa` | `thermal_print` | `thermalprint-config` | `thermal_print` |

**None of the addon code is present in this tree** (no `addons/` folder, no `course`, `gauthenticate`, `cbseexam` controllers, no addon config files, no `MY_Addon_*` core classes). The base code only contains integration hooks guarded by `module_lib->hasModule()`/`hasActive()`, so the app runs without them.

### 3.3 Integration hooks available to addons

- `permission_group` / `permission_category` / `permission_student` rows (module + permissions) — inserted by the addon's `db.sql`.
- `sidebar_menus` / `sidebar_sub_menus` rows with `addon_permission = '<short_name>'`.
- `application/core/MY_Addon_*.php` base classes, autoloaded by the SPL loader in `config/routes.php:3-11`.
- Routes already present: `online_course`, `cbseexam`.
- Views already check addon modules (student header, themes, dashboard).
- Files anywhere in the tree: the installer copies the addon's `install/files/` over the web root.

### 3.4 Lifecycle (`application/controllers/admin/Addons.php`, `helpers/addon_helper.php`, `models/Addons_model.php`)

UI: **System Settings → Addons** (`admin/addons`), catalogue loaded by AJAX from `admin/addons/getuploaddata` (12 per page). Button shown per addon (`views/admin/addons/_getuploaddata.php:40-95`):

| State | Condition | Buttons |
|---|---|---|
| Not uploaded | `addons/<directory>` missing | **Buy Now** (`article_link`) |
| Uploaded, not installed | folder exists, `current_version` empty | **Install** |
| Installed, newer version in `addon_versions` | `update_version` not empty | **Update** + **Uninstall** (or **Register** if `addonchk()` false — never, since stubbed) |
| Installed, up to date | | **Uninstall** |

**Upload** (`index()`, POST `file`):
1. `handle_upload`: extension `zip`, MIME in zip list, size ≤ `filetypes.file_size`, and the file name (without `.zip`) must equal an `addons.directory` value.
2. Creates `FCPATH/addons/` if missing; moves the ZIP to `./addons/<name>.zip`.
3. Extracts to `addons/temp/<folder>` and validates with `check_valid_zip`: the ZIP must contain exactly one of `installer/` or `updater/`; an `installer` ZIP is rejected if `addons/<folder>/installer` already exists; an `updater` ZIP requires it.
4. Extracts to `addons/<folder>`, reads `addons/<folder>/addon_info.json` and `Addons_model::addAddonSetupDetails()` updates `addons.name/description` and replaces `addon_versions` from `version_list[]` (`version`, `folder_path`, `sort_description`; `version_order` is set to the version string cast to int).
5. Deletes temp folder and ZIP.

Expected ZIP layout (inferred from paths used):

```
<directory>.zip
└─ addon_info.json                 {product_id, name, description, version, version_list:[{version, folder_path, sort_description}]}
└─ installer/
   ├─ install/files/...            # copied over FCPATH (web root)
   ├─ install/db/db.sql            # executed statement by statement (split on ';')
   ├─ install/backup/              # created by installer: backup_info.json + files/
   └─ uninstall/db.sql, uninstall/unistall_directory.json
└─ <version folders referenced by version_list[].folder_path>/
   ├─ install/files, install/db/db.sql, backup/, uninstall/...
```

**Install** (`POST admin/addons/install` with `addon`=directory, `product_id`): if `current_version` is empty → `installNew()`:
1. `backupDirectory()`: builds `backup_info.json` listing every target path in `install/files` and copies the current versions of those files into `install/backup/files` (rollback set).
2. `copyDirectory(install/files, FCPATH)` — overwrites core files.
3. `execute_sql(install/db/db.sql)` — naive split on `;` (breaks on semicolons inside strings), `db_debug` disabled, stops at the first failing statement (no transaction).
4. On failure: delete copied files (per `unistall_directory.json`), restore backup, run `uninstall/db.sql`.
5. On success: `addons.current_version = addon_info.json.version`, `installation_by = staff id`.

**Update** (same endpoint when `current_version` is set) → `updateVersion()`: iterates `addon_versions` with `version_order` greater than the current one (`Addons_model::getAddonVersions()`, raw SQL concatenation) and applies each version's `install/files` + `install/db/db.sql` with the same backup/rollback logic; stops at the first failure. Before calling install, the UI first posts to `admin/admin/updateAddonVerify` → `Auth::addon_update_check()`, which sends `sslk`, `purchase_code`, `base_url`, `addon`, `addon_prod`, `addon_ver` to `/addon/update_verify` and only proceeds on HTTP 200 (`status 1`).

**Uninstall** (`POST admin/addons/uninstall`): deletes files listed in `addons/<dir>/uninstall/unistall_directory.json`, runs `addons/<dir>/uninstall/db.sql`, then `updateLicense()` removes the addon's token/licence from `license.php` arrays and sets `addons.current_version`, `addon_ver`, `addon_prod` to NULL. Note the uninstall paths (`addons/<dir>/uninstall/...`) differ from the paths used for rollback during install (`addons/<dir>/installer/uninstall/...`); verify against a real addon package.

**Register** (`views/layout/addon_update.php` form → `admin/admin/updateaddon` → `Auth::addon_update()`, `Auth.php:501-643`): POSTs `email`, `sslk`, `purchase_code`, `addon_version`, `addon`, `base_url` to `/addon/verify`. On 200 it appends the returned `token` to `$config['addon_prod']` and `license` to `$config['addon_ver']` in `license.php`, and updates `addons` (`addon_ver`, `addon_prod` by `short_name`) and `sidebar_menus.is_active = 1` for `product_name`.

**Version checks**: catalogue query computes `update_version` = highest `addon_versions.version` with `version_order` above the installed one (`Addons_model::getlimitwithsearch()`); addon config files are expected to provide `addon_ver`.

### 3.5 Risks in the addon mechanism

- **Authorization**: `install()` and `uninstall()` have no permission check; `index()` checks `expense/can_view` (copy-paste). Any staff user with expense view (or any staff for install/uninstall) can execute addon installers, which copy arbitrary files into the web root and run arbitrary SQL.
- **Code execution by design**: an addon ZIP is trusted completely (files copied over core, SQL executed). There is no signature check. Only upload ZIPs from a trusted source.
- **Zip Slip**: `ZipArchive::extractTo()` is used without validating entry paths.
- **Web-exposed**: `addons/` (including ZIPs during processing and `error_log.txt`) lives in the web root with no deny rules.
- **No transaction** around addon SQL; partial failures rely on the addon's uninstall script.

---

## 4. Core updater

Covered in doc 02 §9. Summary: `admin/updater` (Super Admin only) → `Auth::checkupdate()` posts `sslk`, `site_url`, `app_version` (7.1.0) to `/postlic/checkupdate`; `Auth::autoupdate()` downloads a ZIP from `/postlic/versionupdate` into `temp/`, runs its `db_import.sql`, and recursively copies it over the web root without verification. Expect it to fail with the placeholder licence and do not use it on a customised codebase.

---

## 5. SaaS mode (resource quotas)

### 5.1 Components

| File | Role |
|---|---|
| `application/config/saas-config.php` | `$config['saas_enabled'] = true;` |
| `application/libraries/SaasValidation.php` | Facade: `getResourceLimit($resource, $insert_qty)`, `getStorageLimit($resource, $uploaded_mb)`, `updateResouceQuota($resource, $usage)`, `deleteResouceQuota($resource, $usage)`, `calculateUploadFileSize($files, $path)`. All return `TRUE` immediately when `saas_enabled` is false. |
| `application/libraries/ResourceQuota.php` | HTTP client for `https://eminenterp.com/api` (hard-coded, line 10). |
| `sch_settings.saas_key` | Tenant API key, copied into the staff session at login (`Site.php`, key `saas_key`) and read by `ResourceQuota::__construct()` from `Customlib::getLoggedInUserData()['saas_key']`. |

### 5.2 Limited resources

`ResourceQuota::$arr_resource` (lines 12-25):

| Key | `resource_id` | `resource_name` (matched against API) | Unit used by callers |
|---|---|---|---|
| `storage` | 15 | `Storage` | MB (bytes / 1024 / 1024) |
| `no_of_student` | 16 | `No of Student` | count |
| `no_of_staff` | 17 | `No of Staff` | count |

### 5.3 What is sent and received

**Read quota** — `ResourceQuota::getApplicationDetails()`:

```
GET https://eminenterp.com/api/user/resource-quota
X-API-KEY: <sch_settings.saas_key>          (<redacted>)
Content-Type: application/json
```

Expected response (inferred from `findQuota()`):

```json
{ "data": [ { "resource_name": "No of Student", "resource_limit": 500, "resource_usage": 420, ... }, ... ],
  "message": "..." }
```

`findQuota()` returns `{"status":true,"detail":<matching row>}` when HTTP 200 and a row with the expected `resource_name` exists; `{"status":false,"message":<api message>}` for non-200.

**Update usage** — `ResourceQuota::updateApplicationDetails()`:

```
POST https://eminenterp.com/api/user/resource-quota
X-API-KEY: <saas_key>
Content-Type: application/json

{"resource_id": 16, "resource_usage": 1, "action": "add" | "delete"}
```

Returns `{"status":true|false,"message":...}` based on HTTP 200.

No school data other than the API key, resource id and usage delta is sent. TLS verification is left at cURL defaults (enabled) in this class.

### 5.4 Decision logic

```php
// SaasValidation::getResourceLimit($resource, $insert_qty)
if (saas_enabled) {
    $r = json_decode(resourcequota->getResourceLimit($resource));
    if (json error)            throw new Exception(json_last_error_msg());
    if ($r->status)            return $r->detail->resource_limit >= $r->detail->resource_usage + $insert_qty;
    else                       throw new Exception($r->message);
}
return TRUE;
```

`getStorageLimit()` is identical with the uploaded size in MB. `updateResouceQuota` / `deleteResouceQuota` throw on failure.

### 5.5 Where the checks are invoked

| Place | Code | Status |
|---|---|---|
| `controllers/Student.php:15` | `$this->load->library('SaasValidation')` in constructor | Active (library is loaded on every Student controller request; constructing it makes **no** HTTP call). |
| `Student::validateStorage()` (line 348) / `validateResource()` (line 386) | Form-validation callbacks calling `getStorageLimit('storage', MB)` / `getResourceLimit('no_of_student', 1)` | Defined, but the rules that would call them are **commented out** (lines 455-462). |
| `Student::create()` line 537 | `updateResouceQuota('no_of_student', 1)` after insert | **Commented out.** |
| `controllers/admin/Staff.php:15` | loads `SaasValidation` | Active (no HTTP). |
| `Staff::validateStorage()` / `validateResource()` (lines 725 and 763, `no_of_staff`) | callbacks | Rules **commented out** (lines 400-407). |
| `controllers/admin/Api_test.php` | `$this->resourcequota->getStaffLimit()` | Calls a **non-existent method** → fatal error for any logged-in staff opening `admin/api_test`. Remove this debug controller. |

**Net effect today:** even with `saas_enabled = true`, no quota is enforced and no request is made to eminenterp.com. Student/staff creation, deletion and uploads are unaffected.

### 5.6 What would happen on failure (if the rules were re-enabled)

- Limit reached → callback returns `FALSE` with "The Resource limit has reached." / "The Storage limit has reached." → form re-rendered, record not created.
- API unreachable or non-JSON → `getApplicationDetails()` returns `['error'=>...]`, `getResourceLimit()` returns `null`, `json_decode(null)` yields a JSON syntax error → exception → callback fails with "Error: Syntax error". **The design fails closed**: an outage of eminenterp.com would block adding students/staff.
- API 200 but resource missing from `data` → `findQuota()` returns `[]` → `$result_decode->status` on an array → PHP warning/error. Handle this before enabling.
- Other bugs: `curl_error($ch)` is called after `curl_close($ch)` (lines 58-59, 167-168); students have no `saas_key` in session (undefined index if used from the student panel); usage is never decremented on delete (no `deleteResouceQuota` caller).

### 5.7 Recommendations

- If you are **not** operating the EminentERP SaaS platform, set `saas_enabled = false` and consider removing `SaasValidation`/`ResourceQuota` loads from `Student` and `Staff`, and delete `admin/Api_test.php`.
- If you are, fix the error handling (fail-open or cached limits), add usage decrement on delete, move the API URL to config, and add timeouts (`CURLOPT_TIMEOUT` is not set — a slow API would hang form submissions).

---

## 6. Other embedded third-party secrets (for rotation)

| Location | Secret | Status |
|---|---|---|
| `application/third_party/firebase_notification_key.json` | Google service-account private key for FCM project hard-coded in `Pushnotification` | Shipped in source, web-reachable without `application/.htaccess`. Replace with your own Firebase project for your own mobile app. |
| `application/controllers/App.php` (`zoom()`) | Zoom API bearer token `<redacted>` | Unauthenticated endpoint; remove. |
| `application/libraries/Langconvert.php:57` | Yandex Translate key `<redacted>` | API discontinued; remove. |
| `application/libraries/Enc_lib.php:5-6`, `application/libraries/Aes.php:81` | Static crypto keys `<redacted>` | Shared by every installation of the product; do not rely on them for secrecy. |
| `application/config/database.php` | DB credentials `<redacted>` | Keep out of version control. |
