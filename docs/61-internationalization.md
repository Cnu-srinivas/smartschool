# 61 — Internationalization (languages, RTL, date and currency formats)

## 1. Language files on disk

- Location: `application/language/<LanguageName>/`. There are **77 language folders**: Afrikaans, Albanian, Amharic, Arabic, Azerbaijan, Basque, Bengali, Bosnian, Catalan, Cebuano, Chinese, Croatia, Czech, Danish, Dutch, English, Esperanto, Estonian, Finnish, French, Galician, Georgian, German, Greek, Gujarati, Haitian, Hebrew, Hindi, Hungarian, Icelandic, Indonesian, Irish, Italian, Japanese, Javanese, Kannada, Korean, Kurdish, Lao, Latin, Latvian, Lithuanian, Macedonian, Malagasy, Malay, Malayalam, Maltese, Maori, Marathi, Mongolian, Nepali, Norwegian, Persian, Polish, Portuguese, Punjabi, Romanian, Russian, Scottish, Sinhala, Slovakian, Slovenian, Spanish, Sundanese, Swahili, Swedish, Tagalog, Tamil, Telugu, Thai, Turkish, Urdu, Uzbek, Vietnamese, Welsh, Xhosa and Yiddish.
- **The folder name must exactly match `languages.language` in the DB**, because the loader builds the path from that name.
- Each folder contains:
  - `app_files/system_lang.php`: **all** application strings in one file, as `$lang['key'] = "Text";`. The header comment is `#version 6.4.0`. English has 2,459 keys. The other languages sampled (Arabic, Hindi, French, Yiddish) have 2,457, so a few newer keys fall back to nothing in non-English languages.
  - `form_validation_lang.php`: CI validation messages.
  - `db_lang.php`: CI core DB messages.
- The DB table `languages` (install seed: 77 rows) has the columns `id, language, short_code, country_code, is_rtl (0/1), is_deleted ('yes'|'no'; 'no' = built-in, cannot be deleted), is_active`.

## 2. How strings are loaded at runtime

`MY_Controller::__construct()` (`application/core/MY_Controller.php`):
1. It works out the language **name**:
   - When an admin/staff is logged in: `$_SESSION['admin']['language']['language']`.
   - Otherwise, when a student/parent is logged in: `$_SESSION['student']['language']['language']`.
   - Otherwise: the school default from `Setting_model::getSchoolDetail()`, which is `languages.language` joined on `sch_settings.lang_id`.
2. It calls `$this->config->set_item('language', $language)`.
3. It runs `directory_map(APPPATH.'language/'.$language.'/app_files')` and loads **every** file in that folder together with `form_validation_lang`. Adding another file to `app_files/` therefore makes its keys available with no code change.

`Front_Controller` repeats the same steps, always using the school default language.

In views and controllers, strings are read with `$this->lang->line('key')`. A missing key returns `FALSE` and prints nothing, and CI logs "Could not find the language line". Sidebar menus use `sidebar_menus.lang_key` / `sidebar_sub_menus.lang_key` (see `60-frontend-ui-and-themes.md` §2.2). A new menu therefore needs a key in every `system_lang.php`.

`application/helpers/lang_helper.php` defines `set_language($lang_id)`, which updates `$_SESSION['admin']['language']` and the CI config item.

## 3. School-level and per-user language

| Level | Stored in | Set by |
|---|---|---|
| School default | `sch_settings.lang_id` | `admin/language/defoult_language/<id>` (`controllers/admin/Language.php:374`; runs a raw `UPDATE sch_settings SET lang_id`). Also written by **Front CMS → Setting** (`controllers/admin/Frontcms.php:100-102`, field `sch_lang_id`). |
| Languages offered in switchers | `sch_settings.languages` (JSON array of language ids) | `select_language` / `unselect_language` (`Language.php:357,380`) |
| Staff personal language | `staff.lang_id` | Header switcher → `admin/language/user_language/<id>` (`Language.php:48`; `Language_model::set_userlang` updates `staff`) |
| Student / parent personal language | `users.lang_id` (student and parent rows), `guest.lang_id` for guests | Student panel switcher → `user/user/user_language/<id>` (`controllers/user/User.php:717`; `Language_model::set_studentlang`) |

At login (`controllers/Site.php`), staff get their own `language_id` if it is set and the school default otherwise (lines 99-113). Students and parents get `users.lang_id`, or the school default if it is 0 (lines 499-512). The result goes into the session as `language = ['lang_id'=>..,'language'=>..]` plus `is_rtl`.

The header switchers only list languages whose ids appear in `sch_settings.languages`. `Setting_model::getSetting()` expands that JSON into `activelanguage2` (`models/Setting_model.php:94-113`). Switchers:
- Staff: `views/admin/language/languageSwitcher.php`, gated by the `language_switcher` privilege.
- Student: `views/student/languageSwitcher.php`.
- Parent: `views/student/parentlanguageSwitcher.php`.

## 4. Admin screens (System Settings → Languages)

Controller `application/controllers/admin/Language.php`, main view `views/admin/language/languageList.php`:

| Action | Endpoint | Privilege | Effect |
|---|---|---|---|
| List | `index`, `onloadlanguage` | `languages` can_view | Lists `languages` and marks the ones selected in `sch_settings.languages` |
| Add language | `create` | `languages` can_add | Validates name, short_code and country_code. Creates `application/language/<Name>/` (mode 0777) and **copies the English folder** into it (`copydirr`). Inserts the `languages` row. The new language starts out in English until someone translates the files. |
| Enable/disable in switcher | `select_language/<id>`, `unselect_language/<id>` | none beyond login | Updates the `sch_settings.languages` JSON |
| Set default | `defoult_language/<id>` | none beyond login | Sets `sch_settings.lang_id` |
| Toggle RTL | `rtl` (POST id, status) | none beyond login | Sets `languages.is_rtl`. Updates the session if it is the current language |
| Edit flag / country code | `editcountrycode` | none beyond login | Sets `languages.country_code` (drives the flag-icon CSS class) |
| Delete | `delete/<id>` | none beyond login | Refused for `is_deleted='no'` and for the current language. Otherwise removes the DB row, removes the id from `sch_settings.languages`, and **deletes the language folder's files** |

**How to translate or edit phrases:** edit `application/language/<Name>/app_files/system_lang.php` directly and deploy the file. The in-app phrase editor is legacy code, as explained next.

Legacy and dead code (for information only):
- `editlanguage`, `addPharses`, `migratelang`, `create_language_file`, `write_lang_file` and `update_520` read and write the tables `lang_keys` and `lang_pharses` (`models/Langpharses_model.php`). **Neither table exists in the install schema** (`application/controllers/install/database.sql`). Even if they did, runtime strings are loaded only from the PHP files.
- `write_lang_file()` contains a leftover `print_r(...); die;` debug block (`Language.php:424-448`).
- `application/libraries/Langconvert.php` is a Yandex Translate client used only by `Language::migratelang`. It contains a **hard-coded Yandex API key** (around `Langconvert.php:56`). The Yandex v1.5 API has been shut down, so this path does not work. The key should be removed or rotated. It is not reproduced here.

## 5. RTL

See `60-frontend-ui-and-themes.md` §6.
- The admin and student panels read the per-language flag `languages.is_rtl` → session `is_rtl` → `Customlib::getRTL()` → `<html dir='rtl'>` plus `backend/rtl/*` CSS.
- The public site uses the separate flag `front_cms_settings.is_active_rtl`.
- The ID card and admit card have their own `*-rtl.css` in `backend/dist/css/`.

## 6. Date, time and week formats

| Setting (`sch_settings`) | UI | Used by |
|---|---|---|
| `date_format` | General Setting → Date Format. Options come from `Customlib::getDateFormat()` (`Customlib.php:170`): `d-m-Y`, `d-M-Y`, `d/m/Y`, `d.m.Y`, `m-d-Y`, `m/d/Y`, `m.d.Y`, `Y/m/d` | Copied into the session at login. PHP formatting goes through `Customlib::getSchoolDateFormat()`, `dateformat()`, `dateyyyymmddTodateformat()` and `dateFormatToYYYYMMDD()` (`Customlib.php:445,951-1170`). JS uses the global `date_format`, converted to datepicker tokens in `views/layout/footer.php:201`. |
| `time_format` | **Not exposed in the UI.** Only the installer seed sets it. `12-hour` → 12h, anything else → 24h (`Customlib::getSchoolTimeFormat`, `Customlib.php:457`). | Time displays |
| `timezone` | General Setting → Timezone (`Customlib::timezone_list()`) | `Auth::set_timezone()` calls `date_default_timezone_set()` on each request (`libraries/Auth.php:134-138`) |
| `start_week` | General Setting → Start Day of Week | Stored as a day name. The session stores `date("w", ...)`, exposed as the JS `start_week` for calendars and datepickers |
| `start_month` | General Setting → Session Start Month | Academic-year calculations (attendance and finance reports, dashboard) |

Localized widgets:
- bootstrap-datepicker loads `backend/plugins/datepicker/locales/bootstrap-datepicker.<short_code>.js` when the language is not `en` (51 locale files are shipped). A language whose `short_code` has no locale file makes a 404 request, and the picker stays in English.
- FullCalendar uses `locale-all.js` with `locale: <short_code>`.

## 7. Currency

Tables: `currencies (id, name, short_name, symbol, base_price, is_active)` and `sch_settings.currency` (FK to `currencies.id`), `currency_place` and `currency_format`.

- **System Settings → Currency** (`controllers/admin/Currency.php`, privilege `currency`):
  - `changestatus` sets `currencies.is_active`. Active currencies appear in the switcher.
  - `editprice` sets `base_price`, the conversion rate relative to the base currency.
  - `editsymbol` edits the symbol.
  - `changeactive` sets the school base currency with `sch_settings.currency` (`Currency_model::update_currency`).
- **Per-user display currency:**
  - Staff use the header switcher → `admin/currency/change_currency`, which stores `staff.currency_id` and updates the session's `currency`, `currency_symbol` and `currency_base_price`.
  - Students and parents use `user/user/change_currency`, which stores it on `users`.
  - At login the user's own currency is used when it is set, and the school's otherwise (`Site.php:130-133`, `Site.php:535-539`).
- **Formatting:**
  - `currency_format` options come from `Customlib::currency_format()` (`Customlib.php:150`): `####.##`, `#,###.##`, `#,##,###.##` (Indian grouping, via `indian_money_format`), `#.###.##`, `#.###,##` and `# ###.##`. `amountFormat()` in `helpers/custom_helper.php:400` also supports `#,###.###` (3 decimals), but the UI does not offer it.
  - `currency_place` is `before_number` or `after_number` (`Customlib::getCurrencyPlace`, `getSchoolCurrencyWithPlace`).
  - Conversion: amounts are **stored in base currency** and multiplied by the session's `currency_base_price` for display (`amountFormat`, `convertBaseAmountCurrencyFormat`). User input is divided back into base currency (`convertCurrencyFormatToBaseAmount`, `custom_helper.php:425-440`).

## 8. Gotchas
- Renaming a language folder breaks that language, because loading is by `languages.language`.
- The Delete action removes files from disk. Take a backup first.
- Several language-management endpoints (`defoult_language`, `select_language`, `rtl`, `delete`, `editcountrycode`) check **no RBAC privilege**. Any logged-in staff user who knows the URL can call them. **(Security note.)**
- Students with a personal RTL language may get the LTR layout at login (`Site.php:507-512` uses the school default's `is_rtl`).
