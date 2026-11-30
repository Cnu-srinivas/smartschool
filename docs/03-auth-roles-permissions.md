# 03 — Authentication, Roles & Permissions

> Scope: login flows (staff, students, parents), password reset, CAPTCHA, 2FA hooks, password storage, session structure, RBAC tables and checks, Super Admin vs Admin, module enable/disable, and login/audit logs.
>
> Secrets found in code are shown as `<redacted>`.

---

## 1. Actors and panels

| Actor | Table(s) | Login URL | Session key | Panel base controller |
|---|---|---|---|---|
| Staff (Super Admin, Admin, Teacher, Accountant, Librarian, Receptionist, custom roles) | `staff`, `staff_roles`, `roles` | `site/login` | `admin` | `Admin_Controller` (`controllers/admin/*`, most root controllers) |
| Student | `users` (`role='student'`, `user_id` → `students.id`) | `site/userlogin` | `student` | `Student_Controller` (`controllers/user/*`) |
| Parent / guardian | `users` (`role='parent'`, linked via `students.parent_id = users.id`) | `site/userlogin` | `student` (same key, `role='parent'`) | `Student_Controller` |

Teachers, accountants and librarians are **staff** and use the staff panel; the legacy `teacher/`, `accountant/`, `librarian/`, `parent/` controller folders referenced in `Auth::user_redirect()` and `routes.php` do not exist in this version.

---

## 2. Login flows

All in `application/controllers/Site.php` (`class Site extends Public_Controller`).

### 2.1 Staff — `Site::login()` (lines 46-181)

1. If already logged in → `auth->is_logged_in(true)` redirects to `admin/admin/dashboard`.
2. If the **Two-Factor Authentication addon** is installed and active (`module_lib->hasModule('google_authenticator') && hasActive(...)`) → `redirect('gauthenticate/login')` (addon controller, not in base tree).
3. CAPTCHA rule added when `captcha.name='login'` has `status=1` (§2.4).
4. Validates `username` and `password` (required, `xss_clean`).
5. `staff_model->checkLogin(['email'=>username,'password'=>password])` (`models/Staff_model.php:750-762`):
   ```php
   $record = $this->getByEmail($data['email']);            // staff.email exact match, must be unique
   if ($record && $this->enc_lib->passHashDyc($data['password'], $record->password)) {  // password_verify
       $roles = $this->staffroles_model->getStaffRoles($record->id);
       $record->roles = array($roles[0]->name => $roles[0]->role_id); // only FIRST role is used
       return $record;
   }
   ```
6. If `staff.is_active` is falsy → "account disabled".
7. Builds session `admin` (§4.1), writes a `userlog` row (`Customlib::setUserLog`), redirects to `$_SESSION['redirect_to']` (URL the user tried before login) or `admin/admin/dashboard`.

Staff log in **by email only** (no username field).

### 2.2 Students and parents — `Site::userlogin()` (lines 419-582)

1. If both `sch_settings.student_panel_login` and `parent_panel_login` are 0 → redirect to staff login.
2. Already logged in → `auth->user_redirect()`.
3. 2FA addon active → `redirect('gauthenticate/userlogin')`.
4. CAPTCHA if `captcha.name='userlogin'` is enabled.
5. `user_model->checkLogin()` (`models/User_model.php:68-115`):
   - Student lookup: `users JOIN students ON students.id = users.user_id WHERE username = ? [OR students.admission_no = ?] [OR students.mobileno = ?] [OR students.email = ?]` — the optional identifiers are enabled by `sch_settings.student_login` (JSON array: `admission_no`, `mobile_number`, `email`).
   - If not matched, parent lookup: `users JOIN students ON students.parent_id = users.id WHERE username = ? [OR guardian_phone] [OR guardian_email]` driven by `sch_settings.parent_login`.
   - **Password is compared in plain text in PHP:** `$result[0]->password == $data['password']` (line 92 and 110).
6. `users.is_active == 'yes'` required. Then:
   - student → `read_user_information($id)` (requires `students.is_active='yes'`);
   - parent → `checkLoginParent()` (re-queries with `->where('password', ...)`; because of `or_where` without grouping, SQL precedence makes this `username=X OR (phone=X AND password=Y)` — relies on step 5 having validated the password).
7. Builds session `student` (§4.2), writes `userlog` (students get their default class-section id), redirects to `user/user/choose`.
8. `user/user/choose` (`controllers/user/User.php:38+`) lets a student with multiple class enrolments (Multi Class) or a parent with several children pick one; stores `current_class` in the session. `Auth::is_logged_in_user()` forces this page until `current_class` exists.

### 2.3 Logout — `Site::logout()`

`auth->logout()` deletes the `branch_cookie` cookie, unsets `admin`, destroys the session; redirects staff to `site/login`, others to `site/userlogin`.

### 2.4 CAPTCHA

- Table `captcha` rows: `userlogin`, `login`, `admission`, `complain`, `contact_us`; all `status = 0` (off) after install. Toggled at **System Settings → Captcha** (`controllers/admin/Captcha.php`; `index()` requires `role_id == 7`, but `changeStatus()` has **no permission check**).
- `Captchalib::generate_captcha()` creates a 6-char image in `backend/captcha_images/` (5-min expiry) and stores the word in session `captchaCode`; `Site::check_captcha()` compares posted `captcha` to it. `site/refreshCaptcha` returns a new image.
- There is **no login throttling / lockout**; with CAPTCHA off by default, login is brute-forceable. Consider enabling CAPTCHA for `login`/`userlogin` and adding rate limiting.

### 2.5 Password reset

| Flow | Request | Token | Reset |
|---|---|---|---|
| Staff | `site/forgotpassword` (POST `email`) | `enc_lib->encrypt(uniqid(mt_rand()))` stored in `staff.verification_code`; link `admin/resetpassword/<code>` emailed via `mailsmsconf->mailsms('forgot_password', ...)` | `Site::admin_resetpassword($code)` → looks up staff by code, sets `password = passHashEnc(new)` and clears the code. |
| Student / parent | `site/ufpassword` (POST `username` = email, `user[]` = `student`/`parent`) | Same token scheme in `users.verification_code`; link `user/resetpassword/<role>/<code>` | `Site::resetpassword($role, $code)` → `user_model->saveNewPass()` stores the **new password in plain text**. |

Tokens have **no expiry** and are derived from `uniqid(mt_rand())` encrypted with a static key (predictability is limited but not cryptographically strong). Staff forgot-password responds differently for unknown emails ("incorrect email") → account enumeration.

### 2.6 Two-factor authentication (addon)

The base code only contains hooks:
- Login redirects to `gauthenticate/login` / `gauthenticate/userlogin` when the `google_authenticator` module exists and is active (`Site.php:54-59, 437-440`).
- `Public_Controller` treats `gauthenticate/userlogin` like `site/userlogin` for maintenance mode.
- `custom_helper::is_active_2fa()` loads `google_authenticator/gauth_model`.
- Vendor library `sonata-project/google-authenticator` is present in `third_party/omnipay/vendor`.
The controllers/models come with the **Smart School Two Factor Authentication** addon (`addons.short_name = 'sstfa'`, directory `two_factor_authentication`). See doc 04.

### 2.7 Other entry points without login

- `site/share/<key>` and `site/download_content/<share_id>/<content_id>` — shared download-center content, key decrypted with `Enc_lib::dycrypt`, validity checked by `sharecontent_model->checkvalid()`.
- `App::index` (mobile app bootstrap JSON, POST), `Biometric::index` (device attendance push, checks device serial against `sch_settings.biometric_device`), `Cron::*` (secret key, see doc 02), `Webhooks::insta_webhook`, payment gateway callbacks (`gateway_ins/*`, `onlineadmission/*`), `Migrate::index`.
- `App::zoom()` is an unauthenticated endpoint that calls the Zoom API with a **hard-coded bearer token** (`<redacted>`). Remove it.

---

## 3. Password storage

| Account type | Storage | Code |
|---|---|---|
| Staff | bcrypt (`password_hash(PASSWORD_DEFAULT)`) | `Enc_lib::passHashEnc()` / `passHashDyc()` (`libraries/Enc_lib.php:26-34`); installer, reset, change-password (`admin/admin/changepass`, which also computes an unused `md5()` of the new password). |
| Students & parents | **Plain text** in `users.password` (`varchar(50)`) | Generated by `Role::get_random_password(6,6, numbers)` using `rand()` on student creation (`controllers/Student.php:803, 824, 1241`); compared with `==` in `User_model::checkLogin()`; reset writes the raw password. Login-credential emails/SMS send it in clear text. |

`Enc_lib::encrypt()/dycrypt()` are reversible AES-256-CBC with a **static key and IV** hard-coded in the class (`<redacted>`); they are used for tokens/URLs, not for passwords.

**Recommendation:** migrate `users.password` to bcrypt (widen column to `varchar(255)`, hash on next successful login, update `checkLogin`, `checkLoginParent`, `saveNewPass`, student/parent change-password and credential-sending code).

---

## 4. Session data structures

### 4.1 `$_SESSION['admin']` (staff) — `Site.php:124-157`

```php
[
  'id' => staff.id,
  'username' => 'First Last',
  'email' => staff.email,
  'image' => staff.image,
  'roles' => ['Super Admin' => 7],          // [role name => role id], first role only
  'date_format', 'currency', 'currency_base_price', 'currency_format',
  'currency_symbol', 'currency_place', 'start_month', 'start_week',
  'school_name', 'sch_name', 'timezone', 'theme',
  'language' => ['lang_id' => .., 'language' => 'English'],
  'is_rtl' => 'enabled'|'disabled',
  'gender',
  'db_array' => ['base_url' => sch_settings.base_url, 'folder_path' => sch_settings.folder_path, 'db_group' => 'default'],
  'superadmin_restriction' => 'enabled'|'disabled',
  'saas_key' => sch_settings.saas_key,       // SaaS API key (doc 04)
  'admin_panel_whatsapp', 'admin_panel_whatsapp_mobile', 'admin_panel_whatsapp_from', 'admin_panel_whatsapp_to',
]
```

### 4.2 `$_SESSION['student']` (student or parent) — `Site.php:531-564`

```php
[
  'id' => users.id,
  'login_username' => users.username,
  'student_id' => users.user_id,            // student id (for parents: the matched user's user_id)
  'role' => 'student'|'parent',
  'username' => display name,
  'currency', 'currency_base_price', 'currency_format', 'currency_symbol', 'currency_name', 'currency_place',
  'date_format', 'start_week', 'timezone', 'sch_name', 'theme', 'image', 'gender',
  'language' => ['lang_id', 'language'], 'is_rtl',
  'db_array' => ['base_url', 'folder_path', 'db_group' => 'default'],
  'superadmin_restriction', 'admin_panel_whatsapp*' ...
]
```

### 4.3 Other keys

`current_class` (student_session selection: `session_id, class_id, section_id, student_session_id`), `session_array` (academic session override), `redirect_to` / `redirect_to_user`, `top_menu` / `sub_menu` / `subsub_menu` / `inner_menu` (sidebar state), `captchaCode`, `front_site` (currency for public site), `version` (updater), `cart` (student fee cart).

Because session values are copied at login, changes to a role, language, or school settings take effect only after re-login. `Auth::is_logged_in()` does re-check `staff.is_active` on **every** staff request, so disabling a staff account logs them out immediately.

---

## 5. RBAC model

### 5.1 Tables

| Table | Columns | Meaning |
|---|---|---|
| `roles` | `id, name, slug, is_active, is_system, is_superadmin` | Seeded: 1 Admin, 2 Teacher, 3 Accountant, 4 Librarian, 6 Receptionist, 7 **Super Admin** (`is_superadmin=1`). Custom roles can be added (`admin/roles`). |
| `staff_roles` | `staff_id, role_id, is_active` | Staff ↔ role (code uses only the first row). |
| `permission_group` | `id, name, short_code, is_active, system` | **Modules** (31 seeded: `student_information`, `fees_collection`, `income`, `expense`, `student_attendance`, `examination`, `academics`, `download_center`, `library`, `inventory`, `transport`, `hostel`, `communicate`, `reports`, `system_settings`, `front_cms`, `front_office`, `human_resource`, `homework`, `certificate`, `calendar_to_do_list`, `dashboard_and_widgets`, `online_examination`, `chat`, `multi_class`, `online_admission`, `alumni`, `lesson_plan`, `annual_calendar`, `student_cv`). Addons add rows (e.g. `online_course`, `zoom_live_classes`, `gmeet_live_classes`, `google_authenticator`, `multi_branch`, `behaviour_records`, `cbseexam`, `thermal_print`). `is_active` = module on/off; `system=1` modules cannot be disabled in the UI. |
| `permission_category` | `id, perm_group_id, name, short_code, enable_view, enable_add, enable_edit, enable_delete` | **Permission items** inside a module (≈230 rows, e.g. `student`, `collect_fees`, `backup`, `languages`). `enable_*` says which of the four actions apply (drives the role-permission grid UI). |
| `roles_permissions` | `role_id, perm_cat_id, can_view, can_add, can_edit, can_delete` | Grants per role per category. |
| `permission_student` | `short_code, system, student, parent, group_id` | Student/parent panel feature toggles (`fees`, `class_timetable`, `homework`, `download_center`, `attendance`, `examinations`, `notice_board`, `library`, `transport_routes`, `hostel_rooms`, `calendar_to_do_list`, `online_examination`, `teachers_rating`, `chat`, `multi_class`, `lesson_plan`, `syllabus_status`, `apply_leave`, `visitor_book`, `student_timeline`; addons add e.g. `online_course`, `live_classes`, `gmeet_live_classes`, `behaviour_records`, `cbseexam`). |
| `sidebar_menus`, `sidebar_sub_menus` | `permission_group_id`, `access_permissions` (expression), `addon_permission`, `activate_controller/methods`, `url`, `lang_key`, `level`, `is_active` | DB-driven staff sidebar (§6). |

### 5.2 The check — `Rbac::hasPrivilege()` (`application/libraries/Rbac.php:22-47`)

```php
public function hasPrivilege($category = null, $permission = null)
{
    $roles            = $this->CI->customlib->getStaffRole();   // {"id":7,"name":"Super Admin"} from session
    $logged_user_role = json_decode($roles)->name;
    if ($logged_user_role == 'Super Admin') {
        return true;                                          // Super Admin bypasses everything
    }
    $admin    = $this->CI->session->userdata('admin');
    $role_id  = $admin['roles'][key($admin['roles'])];
    $role_perm = $this->CI->rolepermission_model->getPermissionByRoleandCategory($role_id, trim($category));
    // SELECT roles_permissions.* JOIN permission_category WHERE role_id=? AND permission_category.short_code=?
    if ($role_perm && array_key_exists($permission, $role_perm)) {
        return ($role_perm[$permission]);                     // '1' / '0' / NULL
    }
    return false;
}
```

Notes:
- Super Admin is identified by the **role name string** `'Super Admin'` in the session, not by `roles.is_superadmin`. Renaming role 7 breaks the bypass; creating another role named "Super Admin" grants full access.
- A call with a category that does not exist (e.g. `'superadmin'`) returns `false` for everyone except Super Admin — this is the idiom used for "Super Admin only" pages (`admin/roles`, `admin/module`, `admin/updater`).
- One DB query per check; the sidebar alone performs dozens per page.
- Module on/off (`permission_group.is_active`) is **not** part of `hasPrivilege`; controllers check it separately (§7).

### 5.3 Controller pattern

```php
class Expense extends Admin_Controller            // login enforced by Admin_Controller
{
    public function index()
    {
        if (!$this->rbac->hasPrivilege('expense', 'can_view')) {
            access_denied();                       // redirect('admin/unauthorized')
        }
        $this->session->set_userdata('top_menu', 'Expenses');   // sidebar highlight
        $this->session->set_userdata('sub_menu', 'expense/index');
        ...
    }

    public function delete($id)
    {
        if (!$this->rbac->hasPrivilege('expense', 'can_delete')) {
            access_denied();
        }
        ...
    }
}
```

Views use the same call to hide buttons: `<?php if ($this->rbac->hasPrivilege('expense','can_add')) { ?> ... <?php } ?>`.

There are ~466 `hasPrivilege` calls in controllers, but **many AJAX/POST actions are unguarded** (examples below). Every new action must perform its own check; `Admin_Controller` only guarantees "some staff member is logged in".

| Endpoint | Missing check | Impact |
|---|---|---|
| `admin/roles/savecheck` (`Roles.php:111-141`) | none | **Any logged-in staff can grant any permission to any role, including their own** (privilege escalation). |
| `admin/module/changeStatus`, `changeParentStatus`, `changeStudentStatus` (`Module.php:31+`) | none | Any staff can enable/disable modules. |
| `admin/captcha/changeStatus` | none | Any staff can disable CAPTCHA. |
| `admin/userlog/delete`, `admin/audit/delete` | none | Any staff can wipe login logs and the audit trail. |
| `admin/userlog/index`, `admin/audit/index` | none | Any staff can read them. |
| `admin/admin/downloadbackup/<file>` | none | Any staff can download full DB dumps. |
| `admin/admin/addCronsecretkey/<id>` | none | Any staff can rotate the cron key. |
| `admin/addons/install`, `admin/addons/uninstall` | none (and `index` checks the unrelated `expense/can_view`) | Any staff can run addon installers (arbitrary file copy + SQL). |

`csrf_protection` is also off (`config.php:444`), so these can be triggered cross-site against a logged-in staff member.

### 5.4 Managing permissions (UI)

- **System Settings → Roles Permissions** (`admin/roles`, Super Admin only): list roles, add/edit/delete custom roles, `admin/roles/permission/<role_id>` shows a grid of `permission_group` → `permission_category` with checkboxes for enabled actions; each click posts to `savecheck` (`role_model->updatePermission()` upserts a `roles_permissions` row, setting the posted column name `action` ∈ `can_view|can_add|can_edit|can_delete`).
- Staff are assigned a role on the staff form (`staff_roles`).

---

## 6. Sidebar menu permissions

`views/layout/sidebar.php` + `helpers/menu_helper.php` + `sidebarmenu_model`:

1. `side_menu_list(1)` loads active `sidebar_menus` with their `sidebar_sub_menus`.
2. A top-level menu is shown when **any** permission in its `access_permissions` expression passes and the module is installed and active:
   ```
   ('student', 'can_view') || ('student', 'can_add') || ('student_history', 'can_view') ...
   ```
   The expression is split on `||` and `,` (`access_permission_sidebar_remove_pipe`, `access_permission_remove_comma`) and each pair is fed to `rbac->hasPrivilege()`; then `module_lib->hasModule(short_code) && hasActive(short_code)`.
3. Each submenu has its own expression, plus optional `addon_permission` (addon product short name such as `ssoclc`) checked with `auth->addonchk()` — which is **hard-wired to return `true`** (doc 04) — and module activity when `permission_group_id` is set.
4. Menus are editable at **System Settings → Sidebar Menu** (`admin/sidemenu`, permission `sidebar_menu`): order, activation, sub-menus.

Adding a new page to the sidebar = insert a `sidebar_sub_menus` row with `url`, `lang_key`, `access_permissions`, `activate_controller`, `activate_methods`.

The student panel menu is hard-coded in `views/layout/student/header.php` and gated by `studentmodule_lib->hasActive()` / `module_lib->hasActive()`.

---

## 7. Module enable / disable

| Library | Source table | API | Used for |
|---|---|---|---|
| `Module_lib` (`libraries/Module_lib.php`) | `permission_group` | `hasModule($code)` → row exists (addon installed); `hasActive($code)` → `is_active == 1` | Staff side, sidebar, dashboard widgets, login 2FA redirect, addon features. Always call `hasModule()` before `hasActive()` for addon modules: `hasActive()` on an unknown code reads an undefined array index. |
| `Studentmodule_lib` (`libraries/Studentmodule_lib.php`) | `permission_student` | `hasActive($code)` → value of the column named after the logged-in role (`student` or `parent`) | Student/parent menus and dashboard. |

UI: **System Settings → Modules** (`admin/module`, Super Admin gate on `index()` only) with three tabs: system modules (`permission_group`), student panel, parent panel (`permission_student`).

Important: disabling a module **hides menus**, but most controllers do not re-check `hasActive()`. For staff, access is still controlled by RBAC; for students/parents, disabled features remain reachable by direct URL in many `user/*` controllers (only `User.php` and some views check). Add explicit checks if module disabling is a security requirement.

---

## 8. Super Admin vs Admin

| Aspect | Super Admin (role 7) | Admin (role 1) and others |
|---|---|---|
| RBAC | `hasPrivilege()` always `true` | Per `roles_permissions`. |
| "Super Admin only" pages | Roles & permissions, Modules, Updater, Captcha settings (`role_id == 7`), anything checked with the pseudo-category `superadmin` | Denied (but see unguarded endpoints in §5.3). |
| Visibility | `sch_settings.superadmin_restriction` = `disabled` hides Super Admin staff from staff lists/searches for non-super-admins (e.g. `Staff_model::searchNameLike()` filters `roles.id != 7`). | |
| Creation | Created by the installer (`role_id = 7`). | Via Staff form. |

---

## 9. Login logs and audit

| Log | Table | Written by | UI |
|---|---|---|---|
| Login history | `userlog` (`user, role, class_section_id, ipaddress, user_agent, login_datetime`) | `Customlib::setUserLog()` after successful staff, student and parent logins (`Site.php:161, 528, 566`). Failed logins are **not** logged. | Reports → User Log (`admin/userlog`): all / staff / student / parent tabs (DataTables), bulk delete. |
| Audit trail | `logs` (`message, record_id, user_id, action, ip_address, platform, agent, time`) | `MY_Model::log()` called by models on insert/update/delete (messages like "Record updated On permission parent id 5"). | Reports → Audit Trail Report (`admin/audit`), bulk delete. |
| Addon install log | file `addons/error_log.txt` | `addon_helper::logMessage()` | none |

IP addresses come from `$this->input->ip_address()`; set `proxy_ips` when behind a proxy. Both log tables can be deleted by any staff user (no RBAC on delete) — restrict this if logs matter for compliance.

---

## 10. Security summary for this area

1. Student/parent passwords stored and compared in plain text; generated with `rand()`.
2. Several privileged endpoints lack RBAC checks — most critically `admin/roles/savecheck` (self-escalation).
3. CSRF protection disabled globally; session cookies not `HttpOnly`/`Secure`.
4. No brute-force protection; CAPTCHA off by default.
5. Reset tokens never expire; staff reset reveals whether an email exists.
6. Super Admin detection by role name string.
7. Hard-coded static key/IV in `Enc_lib`; hard-coded third-party tokens (`App::zoom`, `Langconvert`).
8. Module disabling is mostly cosmetic on the student side.
