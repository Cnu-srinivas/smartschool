# 60 — Frontend UI, Layouts and Themes

Audience: developers and admins working on Smart School's UI (the build says `7.1.0`, Build 250225, per `application/libraries/Customlib.php:944-949`).
Paths are relative to the project root unless they start with `views/`, which means `application/views/`.

> Conventions: `file:line` references were accurate when this was written. **(Uncertain)** marks inferences not fully verified.

---

## 1. How pages are assembled

Smart School renders pages on the server with plain CodeIgniter 3 views. It has no SPA framework and no templating engine. Almost every admin action ends like this:

```php
$this->load->view('layout/header', $data);
$this->load->view('<module>/<page>', $data);
$this->load->view('layout/footer', $data);
```

`layout/header` is loaded this way in about 462 places. The student/parent panel uses `layout/student/header` and `layout/student/footer` in about 50 places.

| Surface | Base controller (`application/core/MY_Controller.php`) | Layout |
|---|---|---|
| Admin/staff panel (`admin/*`, `report/*`, `schsettings/*`, ...) | `Admin_Controller`: login check plus `rbac` library | `views/layout/header.php`, `sidebar.php`, `top_sidemenu.php`, `footer.php`, `theme.php` |
| Student / parent panel (`user/*`) | `Student_Controller` / `Parent_Controller` | `views/layout/student/header.php`, `footer.php` |
| Public website (Front CMS), online admission | `Front_Controller` | `views/themes/<front_theme>/layout.php` / `base_layout.php` via `load_theme()` |
| Login / reset screens | `Public_Controller` | standalone views `views/admin/login.php`, `views/userlogin.php`, `views/resetpassword.php`, `views/ufpassword.php` (use `backend/usertemplate/assets`) |
| Maintenance page | — | `views/maintenance.php` |

### 1.1 View folder inventory (`application/views`, 822 `.php` files)

| Folder | Files | Purpose |
|---|---|---|
| `admin/` | 395 | Admin module pages. There is one sub-folder per module (`admin/staff`, `admin/exam`, `admin/sidemenu`, `admin/language`, `admin/print_headerfooter`, `admin/captcha`, ...). Also contains `dashboard.php`, `backup.php`, `login.php` and `filetype.php`. |
| `user/` | 98 | Student/parent panel pages (fees, homework, online exam, timetable, ...). |
| `themes/` | 92 | Front CMS themes. See §4. |
| `reports/` | 54 | Report pages and PDF templates. See `63-reports-catalog.md`. |
| `financereports/` | 19 | Finance report pages. |
| `setting/` | 15 | System Settings sub-pages (`_settingmenu.php` is the left tab menu). |
| `student/` | 15 | Student admission, list and import. Also holds the language and currency switchers used in the student header. |
| `print/` | 12 | Fee receipt print templates, in A4 and thermal variants. |
| `attendencereports/` | 11 | Attendance reports. |
| `layout/` | 9 | Admin chrome, plus `layout/student/`. |
| `partial/` | 2 | `_session.php` and `_studentSessionClasses.php` (session/class selector fragments). |
| others | — | `errors/`, `emailconfig/`, `smsconfig/`, `onlineadmission/`, `homework/`, `session/`, `class/`, `section/`, `feetype/`, `studentfee/` and so on. |

There is also a stray file, `views/print/printStudentDetails - Copy.php`. It looks like a leftover backup copy.

---

## 2. Admin layout files

### 2.1 `views/layout/header.php` (390 lines)
- `<html <?php echo $this->customlib->getRTL(); ?>>` (line 2) outputs `dir='rtl' lang='ar'` when the session's `is_rtl` is `enabled` (`Customlib::getRTL()`, `Customlib.php:725`).
- The favicon comes from `uploads/school_content/admin_small_logo/<sch_settings.admin_small_logo>`.
- Line 15 loads `layout/theme`. That file is the **backend skin selector** (§3).
- Loads CSS and JS. See the inventory in §5.
- Lines 65-69 define global JS variables: `baseurl`, `start_week` (from settings) and `chk_validate` (the license key config item `SSLK`).
- Lines 78-90 show an "unregistered version" banner when `config/license.php` → `SSLK` is empty.
- The sidebar collapsed state is kept in `sessionStorage['sidebar-toggle-collapsed']` (lines 92-107).
- The top bar has these parts:
  - The session label (`top_sidemenu`).
  - The **currency switcher**, gated by `hasPrivilege('currency_switcher','can_view')` (line 148). It loads `views/admin/currency/currencySwitcher` and posts to `admin/currency/change_currency` (see footer.php:581).
  - The **language switcher**, gated by `language_switcher` (line 160). It calls `set_languages(lang_id)`, which requests `admin/language/user_language/<id>` (line 380).
  - A multi-branch switch icon, the calendar/to-do dropdown, chat, WhatsApp links (only when `admin_panel_whatsapp` is enabled and the current time falls in the configured window), and the user menu (profile, change password, logout).
- Line 378 loads the left sidebar with `$this->load->view('layout/sidebar')`.

### 2.2 `views/layout/sidebar.php` — dynamic sidebar
The sidebar menu is **not hard-coded**. It is built from two DB tables:

| Table | Key columns |
|---|---|
| `sidebar_menus` | `permission_group_id`, `icon`, `menu`, `activate_menu`, `lang_key`, `level` (sort order), `sidebar_display` (1 = shown in the left sidebar), `access_permissions`, `is_active` |
| `sidebar_sub_menus` | `sidebar_menu_id`, `key`, `lang_key`, `url`, `level`, `access_permissions`, `permission_group_id`, `activate_controller`, `activate_methods` (CSV), `addon_permission`, `is_active` |

The install seed (`application/controllers/install/database.sql`) creates **25 top-level menus**: Front Office, Student Information, Fees Collection, Income, Expense, Attendance, Examinations, Online Examinations, Lesson Plan, Academics, Human Resource, Communicate, Download Center, Homework, Library, Inventory, Transport, Hostel, Certificate, Front CMS, Alumni, Reports, System Settings, Annual Calendar and Student CV. It also creates **162 sub-menus**.

Rendering algorithm (`sidebar.php:21-107`):
1. `side_menu_list(1)` (`helpers/menu_helper.php:446`) calls `Sidebarmenu_model::getMenuwithSubmenus(1)` (`models/Sidebarmenu_model.php:164`). That call returns active menus with `sidebar_display=1`, ordered by `level`, and each menu carries its active sub-menus.
2. `access_permissions` is a string such as `('student', 'can_view') || ('student', 'can_add')`. `access_permission_sidebar_remove_pipe()` splits it on `||`, and `access_permission_remove_comma()` splits each part into `[category, action]`. A menu is shown if **any** of the pairs passes `$this->rbac->hasPrivilege()`.
3. The module must also be installed and active: `module_lib->hasModule(short_code)` and `hasActive(short_code)`. `short_code` comes from the `permission_group` join.
4. Sub-menus go through the same check. If `addon_permission` is set, the addon license also has to pass `auth->addonchk()`.
5. The active item is highlighted by `activate_main_menu()` and `activate_submenu()` (`menu_helper.php:401,427`). These compare the current router class and method with `activate_menu` and `activate_controller`/`activate_methods`.
6. Labels come from `$this->lang->line(lang_key)`, so each new menu needs a matching language key in every language file.

`views/layout/top_sidemenu.php` renders the "Current Session" link, which opens `#sessionModal` if the user has the `quick_session_change` privilege. It also renders a **Quick Links** mega-dropdown built from `side_menu_list(-1)`, which means all menus whatever their `sidebar_display` value.

**Admin editor:** `System Settings → Sidebar Menu` (`application/controllers/admin/Sidemenu.php`, privilege `sidebar_menu`).
- `add_menu` and `add_sub_menu` create or edit rows. The editable fields are menu, lang_key, icon, activate_menu, access_permissions, the sidebar_view flag, url, activate_controller/methods and addon_permission.
- `ajax_list_menu` renders `views/admin/sidemenu/_ajax_list_menu`.
- `menu_updateorder` and `submenu_updateorder` save drag-and-drop order with `update_batch` on `level`. `Sidebarmenu_model::update_menu_order()` also resets `sidebar_display=0` for every menu not in the posted list (`Sidebarmenu_model.php:211-221`).

**Side-effect to know about:** saving the Attendance Type setting toggles sub-menus by `key`. The keys involved are `period_attendance_by_date`, `period_attendance`, `student_attendance` and `attendance_by_date` (`application/controllers/Schsettings.php:792-805`).

### 2.3 `views/layout/footer.php` (651 lines)
- Loads the bulk of the JS plugins (§5).
- Reads the logged-in language's `short_code` (lines 10-12). It uses that code to load `backend/plugins/datepicker/locales/bootstrap-datepicker.<code>.js` (lines 72-77), and to set the FullCalendar `locale` (line 263) and the datepicker `language`.
- Line 201 builds the global JS `date_format` from the school date format.
- Contains the session-switch modal (`#sessionModal`, line 169). It posts to `admin/admin/updateSession`, which stores a `session_array` override in the PHP session (`controllers/admin/Admin.php:484`). `Setting_model::get()` then reports that session in place of the school default (`models/Setting_model.php:40-52`).
- The currency switch AJAX call is at line 581.

### 2.4 Student/parent layout
`views/layout/student/header.php` also loads `layout/theme`, follows the same RTL logic (lines 28-35) and has its own language switcher, which calls `user/user/user_language/<id>` (line 571). `layout/student/footer.php` switches currency through `user/user/change_currency`.

---

## 3. Backend (admin/student panel) skins

The admin panel **does not** use `views/themes/*`. It has five CSS skins, which `views/layout/theme.php` picks:

| `sch_settings.theme` value | CSS loaded (`views/layout/theme.php`) |
|---|---|
| `white.jpg` | `backend/dist/themes/white/skins/_all-skins.min.css`, `white/ss-main.css`, `dist/css/main.css` |
| `default.jpg` (DB default) | `dist/css/style-main.css`, `dist/themes/default/skins/_all-skins.min.css`, `default/ss-main.css` |
| `red.jpg` | `style-main.css`, `themes/red/skins/skin-red.css`, `ss-main-red.css` |
| `blue.jpg` | `style-main.css`, `themes/blue/skins/skin-darkblue.css`, `ss-main-darkblue.css` |
| `gray.jpg` | `style-main.css`, `themes/gray/skins/skin-light.css`, `ss-main-light.css` |

How the skin is chosen and applied:
1. **System Settings → Backend Theme** (`Schsettings::backendtheme`/`savebackendtheme`, `Schsettings.php:416-452`, view `views/setting/backendtheme.php`) is a radio list of the five `.jpg` names. The value is saved to `sch_settings.theme` and also copied into `$_SESSION['admin']['theme']`.
2. At login, `controllers/Site.php` copies `sch_settings.theme` into the admin or student session (e.g. `Site.php:143,549`).
3. `Customlib::getCurrentTheme()` (`Customlib.php:704-723`) removes the extension from the session value (`default.jpg` → `default`), and `theme.php` branches on the result.
4. The skin is global to the school. It is not stored per user. Students pick up a change on their next login.

---

## 4. Public website (Front CMS) themes — `views/themes/*`

There are six front-end themes, registered in `application/config/ci-blog.php:17-24` (`ci_front_themes`): `default`, `yellow`, `darkgray`, `bold_blue`, `shadow_white` and `material_pink`. Each theme folder has the same files:

```
views/themes/<theme>/
  layout.php        full page (header + slider + content + footer)
  base_layout.php   page without header/footer (e.g. forms)
  header.php  footer.php  home.php  home_slider.php  social_media.php
  pages/  admission.php, editadmission.php, online_admission_review.php,
          examresult.php, annual_calendar.php, page.php, read.php, ajax-pagination-data.php
```

Static assets live in `backend/themes/<theme>/` (`css/`, `js/`, `images/`, `fonts/`, `datepicker/`, `rtl/`). At 43 MB this is the largest asset folder.

Selection and rendering:
- **Front CMS → Setting** (`controllers/admin/Frontcms.php`) saves `front_cms_settings.theme`, along with `is_active_front_cms`, `is_active_rtl`, favicon and so on. The same form also writes `sch_settings.lang_id` (`Frontcms.php:100-102`). That column is the **school default language**, so it affects more than the public site.
- `Front_Controller` (`core/MY_Controller.php`) reads the settings row and sets `$this->theme_path = front_setting->theme`. `load_theme($content, $layout)` renders `themes/<theme>/header`, `home_slider` and `footer` into variables. It then renders the `layout` or `base_layout` of that theme, and exposes `$base_assets_url = base_url().'backend/themes/<theme>/'`.
- Front RTL is controlled separately by `front_cms_settings.is_active_rtl`. Example: `views/themes/default/layout.php:2,36-39` loads `rtl/bootstrap-rtl.min.css` and `rtl/style-rtl.css`.
- If the Front CMS is disabled, only the online-admission routes stay reachable. Everything else redirects to `site/userlogin`.

---

## 5. `backend/` asset inventory

The versions below were read from file banners. Items marked "?" had no banner.

| Folder / file | Library | Version |
|---|---|---|
| `backend/bootstrap/` | Bootstrap (CSS, JS, glyphicons) | 3.3.4 (JS banner) |
| `backend/custom/jquery.min.js` | jQuery | 2.1.1 |
| `backend/custom/jquery-2.2.4.js` | jQuery (loaded **as well**, header.php:48-49) | 2.2.4 |
| `backend/plugins/jQuery/jQuery-2.1.4.min.js` | jQuery (plugin copy) | 2.1.4 |
| `backend/custom/jquery.validate.min.js` | jQuery Validation | 1.9.0 |
| `backend/dist/js/jquery-ui.min.js` | jQuery UI | 1.11.4 |
| `backend/dist/js/app.min.js` | AdminLTE app JS | 2.3.0 |
| `backend/dist/css/AdminLTE*.css`, `skins/` | AdminLTE | 2.x |
| `backend/dist/js/moment.min.js` | Moment.js | 2.29.4 |
| `backend/dist/datatables/js/jquery.dataTables.min.js` | DataTables | 1.10.16 |
| `backend/dist/datatables/js/` | Buttons (copy/excel/csv/pdf/print/colVis), Responsive, RowReorder, JSZip 3.1.3, pdfmake 0.1.32 + `vfs_fonts.js`, `datetime-moment.js`, `ss.custom.js` (project helper) | — |
| `backend/plugins/datatables/` | older DataTables copy | 1.10.7 |
| `backend/fullcalendar/dist/` | FullCalendar + `locale-all.js` | 3.5.1 |
| `backend/fullcalendar/sweetalert2*.js`, `backend/sweet-alert/` | SweetAlert2 | ? |
| `backend/toast-alert/toastr.js` | Toastr | 2.0.1 |
| `backend/datepicker/` | bootstrap-datetimepicker (Eonasdan) | 4.15.35 |
| `backend/plugins/datepicker/` + `locales/` (51 locale files) | bootstrap-datepicker | ? |
| `backend/custom/bootstrap-datepicker.js` | bootstrap-datepicker (copy) | ? |
| `backend/plugins/daterangepicker/` | daterangepicker | 2.1.25 |
| `backend/plugins/timepicker/` | bootstrap-timepicker | ? |
| `backend/plugins/colorpicker/` | bootstrap-colorpicker | ? |
| `backend/plugins/select2/` | Select2 | 4.0.0 |
| `backend/dist/js/bootstrap-select.min.js` | bootstrap-select | 1.6.2 |
| `backend/plugins/ckeditor/` (+ `ckeditor1/`), `backend/js/ckeditor_config.js`, `ckeditor_wordcount_config.js` | CKEditor | 4.4.1 |
| `backend/plugins/bootstrap-wysihtml5/` | WYSIHTML5 | ? |
| `backend/plugins/chartjs/Chart.min.js` | Chart.js (dashboard) | 1.0.2 |
| `backend/js/Chart.min.js` | Chart.js (newer copy) | 2.8.0 |
| `backend/plugins/morris/`, `dist/js/raphael-min.js` | Morris.js / Raphael | 0.5.0 |
| `backend/plugins/{flot,sparkline,knob,jvectormap,ionslider,bootstrap-slider}` | AdminLTE demo plugins | ? |
| `backend/plugins/iCheck/` | iCheck | 1.0.1 |
| `backend/plugins/{input-mask,slimScroll,fastclick,pace}` | misc | ? |
| `backend/dist/js/{dropify,nprogress 0.2.0,hammer,jquery.mCustomScrollbar,bootstrap-filestyle}` | file input, progress bar, touch, scrollbars | — |
| `backend/dist/css/font-awesome.min.css`, `backend/dist/font-awesome-4.5.0/` | Font Awesome | 4.7.0 (CSS) / 4.5.0 folder |
| `backend/dist/css/ionicons.min.css` | Ionicons | 2.0.1 |
| `backend/calender/` | Zabuto calendar (student panel) | ? |
| `backend/multiselect/` | bootstrap multiselect | ? |
| CDN: `cdnjs.cloudflare.com/.../flag-icon-css/0.8.2` | flag icons (header.php:46) | 0.8.2 |

Project-specific JS and CSS:
- `backend/js/school-custom.js` and `school-admin-custom.js` contain generic helpers such as `modal_loader_div` and `reset_form`, plus date formatting.
- `backend/js/sstoast.js` wraps toast notifications.
- `backend/js/export_lib.js` handles table print/export.
- `backend/js/stripe-checkout*.js` and `PayChk3Ds-2.0.js` are payment helpers.
- CSS: `dist/css/custom_style.css`, `style-main.css`, `main.css`, `ss-print.css`, `idcard*.css` and `print-admit-card*.css`, the last two with RTL variants.

Other `backend/` folders:

| Folder | Purpose |
|---|---|
| `backend/rtl/` | RTL overrides: `bootstrap-rtl/css/bootstrap-rtl.min.css`, `dist/css/AdminLTE-rtl.min.css`, `admin-rtl.min.css`, `ss-rtlmain.css`, `white-rtl.css`, `skins/_all-skins-rtl.min.css`. |
| `backend/images/` | UI images (5.4 MB). |
| `backend/captcha_images/` | Generated CAPTCHA PNGs (CI `create_captcha`, expire 300 s). |
| `backend/json-files/datatable_empty.json` | Empty payload used by `emptyDatatable()` so a table renders before the first search. |
| `backend/report/SourceSansPro-Regular.ttf` | Font used by report/PDF output. **(Uncertain: no direct PHP reference found.)** |
| `backend/import/` | CSV import samples downloaded by: `Student.php:324` (`import_student_sample_file.csv`), `admin/Book.php:312` (`import_book_sample_file.csv`), `admin/Question.php:68` (`import_question_sample_file.csv`), `admin/Staff.php:1657` (`staff_csvfile.csv`) and `admin/Examgroup.php:25` (`import_marks_sample_file.csv`). |
| `backend/usertemplate/assets/` | Bootstrap, CSS, font-awesome and images for the login, reset-password and share pages (`views/userlogin.php`, `views/admin/login.php`, `views/resetpassword.php`, `views/ufpassword.php`, `views/share.php`). |
| `backend/installer_template/assets/` | CSS and fonts for the web installer (`application/controllers/install/html.php`). |
| `backend/themes/<theme>/` | Front CMS theme assets (§4). |
| `backend/pdf_style.css`, `backend/resume_pdf_style.css` | Stylesheets fed to mPDF (§8). |

---

## 6. RTL support

There are three independent switches:
1. **Per language (admin and student panels):**
   - `languages.is_rtl` (0/1) is toggled in *System Settings → Languages* (`admin/language/rtl`, `controllers/admin/Language.php:398`).
   - At login (`Site.php:99-113` for staff, `Site.php:499-512` for students and parents) the session gets `is_rtl = enabled/disabled`. The same happens when the user switches language (`Language::user_language`, `user/User::user_language`).
   - `Customlib::getRTL()` then adds `dir='rtl' lang='ar'` to `<html>`, and `layout/theme.php:4-23` loads `backend/rtl/*` CSS. The `white` skin has its own `white-rtl.css`.
2. **Front CMS:** `front_cms_settings.is_active_rtl` (§4).
3. `Customlib::get_rtl_languages($short_code)` (`Customlib.php:1966`) hard-codes the RTL list `ar, he, yi, fa, ur, ku`. **(Uncertain: no callers found in the controllers or views searched.)**

Notes:
- The student/parent login path sets `is_rtl` from `$setting_result[0]['is_rtl']`, which is the **school default language's** flag, even when the user has a personal language (`Site.php:507-512`). A student with a personal RTL language and an LTR school default may get an LTR layout until they switch language in the panel. **(Likely bug.)**
- The currency format `# ###.##` is labelled "not for RTL" (`Customlib.php:158`).

---

## 7. AJAX and DataTables patterns

### 7.1 Generic AJAX
- Controllers answer AJAX with `echo json_encode([...])`. Most use `{status:'success'|'fail', error:{field: html}, message}`. Newer code uses `{status:1|0, ...}`. Views post with `$.ajax` and show validation errors per field, taken from `error` (e.g. `views/setting/backendtheme.php:109-130`).
- **CSRF is off**: `$config['csrf_protection'] = FALSE` (`application/config/config.php:444`). `Customlib::getCSRF()` still prints a hidden token field in some forms.
- There is no global AJAX auth handling. A request with an expired session returns the login redirect HTML to the AJAX call.

### 7.2 Server-side DataTables
- **Client:** `initDatatable(selector, url, params, rm_export_btn, pageLength=100, aoColumnDefs, searching, aaSorting, dataSrc)` in `backend/dist/datatables/js/ss.custom.js:149`. It sets `serverSide:true` and POSTs to `baseurl + url` together with `params`. It also adds copy, Excel, CSV, PDF and print buttons, and excludes columns that have the `.noExport` class. `emptyDatatable()` (line 258) loads `backend/json-files/datatable_empty.json`.
- **Typical report flow** (Report → Student Report):
  1. The form posts to a `*validation` action (`Report::studentreportvalidation`, `controllers/Report.php:2038`), which validates the input and returns `{status:1, params:{...}}`.
  2. JS calls `initDatatable('student-list','report/dtstudentreportlist',response.params)` (`views/reports/studentReport.php:253`).
  3. The `dt*` action (`Report::dtstudentreportlist`, `Report.php:2070`) calls a model that ends in `$this->datatables->generate('json')`. It decodes the result, formats the rows (links, dates, currency) and echoes `{draw, recordsTotal, recordsFiltered, data}`.
- **Library** `application/libraries/Datatables.php` (804 lines):
  - It is a chainable wrapper around the CI query builder: `select`, `from`, `join`, `where`, `or_where`, `where_in`, `like`, `group_by`, `searchable`, `orderable`, `sort`, `add_column`, `edit_column`, `unset_column` and `generate()` at line 331.
  - It has two modes. Query-builder mode applies ordering, filtering and paging from the DataTables POST. Raw-query mode (`->query($sql)`) builds SQL strings.
  - About 23 controllers and models use it.
  - **Caution:** raw-query mode puts `where` values straight into SQL (`Datatables.php:368,379`). It also appends the POSTed `order[].dir` unchecked (`Datatables.php:418`). Only the search term is escaped. Treat any `where` input in raw mode as unsafe unless it is validated first.

---

## 8. PDF generation

- **Library:** `application/libraries/M_pdf.php`.
  - It loads mPDF through `application/third_party/omnipay/vendor/autoload.php`. mPDF is vendored there as `mpdf/mpdf` `dev-development`.
  - `load()` with no argument returns `new Mpdf(['tempDir'=>APPPATH.'tmp', 'mode'=>'utf-8', 'default_font'=>'roboto', margins 2mm, 'format'=>'Legal'])`. Passing an array forwards it as the config.
  - The temp dir is `application/tmp/mpdf/`.
- **Working callers:**
  - Student profile PDF: `controllers/Student.php:2648`.
  - Resume/CV: `controllers/admin/Resume.php:335` and `controllers/user/User.php:1703`.
  - Marksheet/exam results: `controllers/admin/Examresult.php:175,255`.
  - Examresult and the two resume actions read `backend/pdf_style.css` or `backend/resume_pdf_style.css` over HTTP (`file_get_contents(base_url().…)`, e.g. `Examresult.php:176`) and calls `WriteHTML($css, HEADER_CSS)` and then `WriteHTML($html, HTML_BODY)`.
- **Legacy code, probably broken:** `controllers/Report.php:21-290` (`pdfStudentFeeRecord`, `pdfByInvoiceNo`, `pdfStudentListBy*`, `transactionSearch`, `pdfExamschdule`, `marksreport`) calls `$this->m_pdf->pdf->WriteHTML(...)`. The current `M_pdf` class has no `pdf` property, so these endpoints would fatal. None of them is linked from the Reports menu.
- **Browser-side PDF:** most list and report pages export PDF on the client through DataTables Buttons plus pdfmake (§7.2).

## 9. Print header/footer and print views

- **System Settings → Print Header Footer** (`controllers/admin/Print_headerfooter.php`, privilege `print_header_footer`) edits table `print_headerfooter`. It holds one row per `print_type`: `staff_payslip`, `student_receipt`, `online_admission_receipt`, `online_exam` and `general_purpose`. Each row has a `header_image` (uploaded to `uploads/print_headerfooter/<print_type>/`) and HTML `footer_content`.
- The getters are in `Setting_model` (`get_receiptheader`, `get_receiptfooter`, `get_payslipheader`, `get_onlineexamfooter`, `get_general_purpose_header`, ...; `models/Setting_model.php:281-345`).
- Consumers include the fee receipts in `views/print/printFeesByName.php:221`, `printFeesByGroup*.php` and `printTransportFees*.php`, the payslip at `views/admin/payroll/payslipview.php`, the online exam download at `views/admin/onlineexam/_download_exam.php`, and the online admission review page in every front theme.
- **Fee receipt print templates** (`views/print/`) come in A4 variants (`printFeesByName`, `printFeesByGroup`, `printFeesByGroupArray`, `printTransportFeesByName`/`ByGroup`, `printStudentDetails`) and matching `thermalPrint*` variants for thermal printers. Which copies get printed (office, student, bank) is controlled by `sch_settings.is_duplicate_fees_invoice` and `single_page_print` (see `62-system-settings.md`).

## 10. CAPTCHA

- `application/libraries/Captchalib.php` uses CI's `captcha` helper to generate a 150×50, 6-character image into `backend/captcha_images/` (expiry 300 s) and stores the word in the session as `captchaCode`.
- `is_captcha($page)` reads table `captcha` (`Captcha_model::getStatus`). Seeded rows: `userlogin`, `login`, `admission`, `complain` and `contact_us`, all `status=0` (disabled) by default.
- **System Settings → Captcha Setting**: `controllers/admin/Captcha.php`. Access is limited to `role_id == 7` (Super Admin) in `index()`. `changeStatus()` has **no** role check.
- It is used by staff login (`Site.php:72-95`), student/parent login, and the front admission, complaint and contact forms (`Front_Controller::load_theme` sets `is_captcha` for `admission`).

## 11. Dashboard widgets

`admin/admin/dashboard` (`controllers/admin/Admin.php:49-458`, view `views/admin/dashboard.php`). Each widget needs an RBAC privilege and, in most cases, an active module:

| Widget | Privilege | Module |
|---|---|---|
| Fees awaiting payment | `fees_awaiting_payment_widegts` | fees_collection |
| Converted leads / Enquiry overview | `conveted_leads_widegts`, `enquiry_overview_widegts` | front_office |
| Staff / Student present today, Today attendance | `staff_present_today_widegts`, `student_present_today_widegts`, `today_attendance_widegts` | student_attendance |
| Staff / Student approved leave | `staff_approved_leave_widegts`, `student_approved_leave_widegts` | — |
| Fees overview | `fees_overview_widegts` | fees_collection |
| Library overview | `book_overview_widegts` | library |
| Monthly fees collection / monthly expense | `monthly_expense_widget` | income/expense |
| Fees collection & expense (monthly line chart, yearly bar chart) | `fees_collection_and_expense_monthly_chart`, `..._yearly_chart` | — |
| Income / Expense donut | `income_donut_graph`, `expense_donut_graph` | income, expense |
| Student count, student head count, staff role count | `student_count_widget`, `student_head_count_widget`, `staff_role_count_widget` | — |
| Calendar + to-do list | `calendar_to_do_list` | calendar_to_do_list |

Charts use Chart.js 1.x (`new Chart(...)` at dashboard.php:768, 808, 875, 981). Data comes from `studentfeemaster_model->getDepositAmountBetweenDate`, `studenttransportfee_model`, `expense_model->getTotalExpenseBwdate`, `studentsession_model->getTotalStudentBySession`, `role_model->count_roles` and others. The dashboard also passes `getMysqlVersion()` and `getSqlMode()`, which are shown to super admins.

## 12. Known UI-level issues and risks (summary)
- jQuery is loaded twice, 2.1.1 and 2.2.4 (header.php:48-49), and there are several duplicate copies of DataTables, Chart.js and bootstrap-datepicker.
- The license check in `Admin_Controller::check_license()` returns `true` right away (`core/MY_Controller.php`), yet the header still shows the "unregistered" banner whenever `SSLK` is empty.
- Flag icons load from an external CDN. Offline installs lose them.
- There is a stray view copy: `views/print/printStudentDetails - Copy.php`.
- The legacy `Report.php` PDF endpoints are broken (§8).
