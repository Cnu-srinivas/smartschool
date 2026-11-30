# 45 — Module: Front CMS & Public Website

> Scope: the public school website (the "front site") and the admin-side **Front CMS** that manages it:
> settings, themes, pages, menus, news (notices), events, gallery, banners and the media manager.
> Online admission, exam result lookup, CBSE exam lookup and online courses are only summarised here
> and have their own module documents.
>
> Codebase: Smart School (QDOCS), CodeIgniter 3.1.13. All paths are relative to `application/` unless stated.
> Line numbers refer to the source tree at the time of writing. Items marked **(unverified)** were
> inferred from the code and not tested on a running instance.

---

## 1. Purpose

The Front CMS lets school staff publish a public marketing/information website without touching code:

- a home page with a banner carousel;
- free-form CMS pages (About, Contact, Complain, and so on) edited in CKEditor, with SEO meta fields;
- listing pages that automatically show **News**, **Events** or **Gallery** items;
- detail pages ("read") for each news, event and gallery item;
- two navigation menus (main header menu and footer menu), each allowing one level of sub-menus;
- a sidebar with a "Latest News" ticker and a "Complain" link;
- a contact form and a complaint form, whose submissions are stored in Front Office and emailed;
- six ready-made visual themes, an RTL mode, a logo, favicon, footer text, social links, analytics code and a cookie banner.

The same public controller (`Welcome`) also serves the **online admission**, **exam result**, **CBSE exam** and
**annual calendar** pages. Those pages still work when the CMS is switched off, as long as online admission is enabled (see section 9).

---

## 2. Architecture

### 2.1 Request flow

```mermaid
flowchart LR
    B[Browser] -->|GET /, /page/slug, /read/slug| R[config/routes.php]
    R -->|default_controller welcome/index<br/>page/(:any) welcome/page<br/>read/(:any) welcome/read<br/>404_override welcome/show_404| W[controllers/Welcome.php]
    W -->|extends| FC[Front_Controller<br/>core/MY_Controller.php:222]
    FC -->|install check, maintenance mode,<br/>front_cms_settings, CMS on/off gate,<br/>language load| W
    W -->|models| M[(cms_page_model<br/>cms_program_model<br/>cms_menu_model / cms_menuitems_model<br/>frontcms_setting_model)]
    M --> DB[(front_cms_* tables)]
    W -->|load_theme content, layout| LT[Front_Controller::load_theme<br/>MY_Controller.php:309]
    LT -->|header.php, home_slider.php, footer.php| TV[views/themes/THEME/]
    LT -->|content view, e.g. home or pages/page| TV
    LT -->|layout.php when layout=true<br/>base_layout.php when layout=false| HTML[HTML response]
    TV -. assets .-> AS[backend/themes/THEME/css, js, images, fonts, rtl, datepicker]
```

### 2.2 What `Front_Controller::__construct` does (core/MY_Controller.php:232-306)

| Step | Behaviour | Lines |
|---|---|---|
| 1 | `check_installation()`: if not installed, redirect to `install/start`. If `controllers/install` still exists, the site stops with "Delete the install folder" | 377-391 |
| 2 | Loads the DB, the SMS/mail libraries and the CMS models | 238-241 |
| 3 | `setting_model->getSchoolDetail()`, `customlib->initFrontSession()` | 247-248 |
| 4 | **Maintenance mode**: when `sch_settings.maintenance_mode` is set, it echoes `views/maintenance.php` and exits | 249-252 |
| 5 | Loads the `front_cms_settings` row. If there is no row, it redirects to `site/userlogin` | 254-260 |
| 6 | Sets config `front_layout` = `is_active_front_cms` | 262-268 |
| 7 | CMS **off** and online admission **off**: redirects to `site/userlogin` | 270-271 |
| 8 | CMS **off** and online admission **on**: only a whitelist of `welcome/*` admission methods and `checkout/*` is reachable. Everything else goes to `site/userlogin` | 274-287 |
| 9 | `theme_path` = `front_cms_settings.theme` | 292 |
| 10 | Loads every language file in `language/<lang>/app_files/` and `config/ci-blog.php` | 293-306 |

### 2.3 `load_theme($content, $layout = true)` (MY_Controller.php:309-345)

1. Builds `$main_menus` from the menu whose slug is `main-menu` and `$footer_menus` from `bottom-menu`, using `cms_menuitems_model->getMenus()`.
2. Renders `themes/<theme>/header.php`, `home_slider.php` and `footer.php` into `$header`, `$slider` and `$footer`.
3. Sets `$base_assets_url = base_url() . 'backend/themes/<theme>/'`.
4. Renders `themes/<theme>/<content>.php` into `$content`, then outputs either `layout.php` (the full site chrome) or `base_layout.php` (minimal chrome, used when the CMS is disabled and only admission or exam pages are served).

`load_theme_form()` (MY_Controller.php:347-374) is a near-copy of `load_theme`. It uses `BASE_URI` for assets and has the `count()` bug listed in section 12. The `Welcome` controller does not call it (unverified for add-on modules).

### 2.4 Caching

The module does **no caching**: there is no `$this->output->cache()` and no query cache. Every public hit runs several queries: settings, both menus, the latest 5 notices (in the `Welcome` constructor, line 29) and the page itself.

---

## 3. Features by role

| Role | Capabilities |
|---|---|
| Super Admin / staff with RBAC group **Front CMS** (`permission_group` id 16) | Manage pages, menus, news, events, gallery, banner images and the media manager, within the per-action privileges in section 4 |
| Staff with **Front CMS Setting** (`front_cms_setting`, group 15, System Settings) | Turn the site on or off, pick the theme, RTL, sidebar, logo/favicon, contact email, analytics, footer, social links, cookie consent, and the school language |
| Anonymous visitor | Browse the home page, pages, news, events and gallery. Submit the contact and complaint forms. Use online admission, exam result, CBSE exam and annual calendar (if enabled) |
| Logged-in student/guest (online course add-on) | Same as anonymous, plus cart, currency switcher and course pages (see the online course doc) |

Seeded privilege matrix (`controllers/install/database.sql:2587-2595`, columns view/add/edit/delete):

| Key | Name | View | Add | Edit | Delete |
|---|---|---|---|---|---|
| `front_cms_setting` | Front CMS Setting | 1 | 0 | 1 | 0 |
| `menus` | Menus | 1 | 1 | 0 | 1 |
| `media_manager` | Media Manager | 1 | 1 | 0 | 1 |
| `banner_images` | Banner Images | 1 | 1 | 0 | 1 |
| `pages` | Pages | 1 | 1 | 1 | 1 |
| `gallery` | Gallery | 1 | 1 | 1 | 1 |
| `event` | Event | 1 | 1 | 1 | 1 |
| `notice` | News | 1 | 1 | 1 | 1 |

---

## 4. Admin URL reference

All admin controllers extend `Admin_Controller`, so a logged-in staff session is required (`auth->is_logged_in()`, MY_Controller.php:59). "None" in the permission column means that no RBAC check exists beyond being logged in.

| URL (controller/method) | Purpose | Permission checked |
|---|---|---|
| `admin/frontcms` (`Frontcms::index`, GET and POST) | View and save CMS settings, upload logo/favicon, set school language | `front_cms_setting` **can_view only**, even for the save (Frontcms.php:21) |
| `admin/front/page` (`Page::index`) | List pages | `pages` can_view |
| `admin/front/page/create` | Create page (title, CKEditor body, meta, feature image, sidebar, content type) | `pages` can_add |
| `admin/front/page/edit/{slug}` | Edit page. The slug is regenerated from the title | `pages` can_edit |
| `admin/front/page/delete/{slug}` (GET) | Delete page | `pages` can_delete |
| `admin/front/menus` (`Menus::index`, GET and POST) | List menus and create a menu (unique name) | `menus` can_view |
| `admin/front/menus/additem/{menuSlug}` | Add a menu item and list items with drag-and-drop ordering | **None** (Menus.php:55) |
| `admin/front/menus/edititem/{itemSlug}/{menuSlug}` | Edit a menu item | `menus` can_add |
| `admin/front/menus/updateMenu` (AJAX POST `order[]`) | Save nesting and order (weight, parent_id) | `menus` can_view |
| `admin/front/menus/deleteMenuItem` (AJAX POST `id`) | Delete a menu item | **None** (Menus.php:202) |
| `admin/front/menus/delete/{slug}` (GET) | Delete a menu (items are not deleted) | `menus` can_delete |
| `admin/front/menus/delete_image` | Stub that always returns "deleted" | None |
| `admin/front/notice[/create|/edit/{slug}|/delete/{slug}]` | News CRUD | `notice` view/add/edit/delete |
| `admin/front/events[/create|/edit/{slug}|/delete/{slug}]` | Events CRUD (start/end date, venue) | `event` view/add/edit/delete |
| `admin/front/events/ajaxupload`, `delete_image`, `enableFeatured` | Legacy event photo upload and featured flag | **None** (Events.php:86-148) |
| `admin/front/gallery[/create|/edit/{slug}|/delete/{slug}]` | Gallery CRUD. Images are picked from the media manager | `gallery` view/add/edit/delete |
| `admin/front/banner` | List banner images | `banner_images` can_view |
| `admin/front/banner/add` (AJAX POST `content_id`) | Attach a media item to the banner | `banner_images` can_add |
| `admin/front/banner/remove` (AJAX POST `content_id`) | Detach a banner item | `banner_images` can_delete |
| `admin/front/media` | Media manager UI | `media_manager` can_view |
| `admin/front/media/getMedia` | Media picker modal (used from page, gallery and banner forms) | None |
| `admin/front/media/getPage/{n}?keyword=&file_type=&is_gallery=` | Paged media grid (30 per page) as JSON | None |
| `admin/front/media/addImage` (POST `files[]`) | Upload files | `media_manager` can_add |
| `admin/front/media/addVideo` (POST `video_url` or `file[]`) | Add a YouTube video (oEmbed) or a file | `media_manager` can_add |
| `admin/front/media/deleteItem` (POST `record_id`) | Delete a media item | `media_manager` can_delete |

Delete actions are plain GET links. CSRF protection is globally **off** (`config/config.php:444`, `csrf_protection = FALSE`), so any of these state-changing URLs can be triggered cross-site against a logged-in admin.

---

## 5. Public URL reference

| URL | Route to | What it renders | Notes |
|---|---|---|---|
| `/` or `/frontend` | `welcome/index` | Home: banner slider plus the body of the **first main-menu item's page** | See 7.3 |
| `/page/{slug}` | `welcome/page/{slug}` | CMS page. It may embed a form (`[form-builder:contact_us]` / `[form-builder:complain]`) or a News/Events/Gallery listing | Unknown slug renders the `404-page` page with HTTP 200. A page with `is_homepage=1` redirects to `/frontend` |
| POST `/page/{slug}` | same | Contact or complaint form submission | Section 10 |
| POST `/welcome/ajaxPaginationData` | | Next listing page (12 per page) for `page_content_type` | Unauthenticated, read-only |
| `/read/{slug}` | `welcome/read/{slug}` | News, event or gallery detail with media grid and lightbox | No 404 handling |
| any unknown URL | `welcome/show_404` (404_override) | Staff/student session: `errors/error_message`. Otherwise, if CMS on: redirect to `page/404-page` | |
| `/welcome/setsitecookies` | | Sets `sitecookies=1` for 30 days (cookie banner accept) | |
| `/online_admission` | `welcome/admission` | Online admission form. Also `editonlineadmission`, `online_admission_review`, `submitadmission`, `checkadmissionstatus`, `getSections` | See the Online Admission doc |
| `/examresult` | `welcome/examresult` | Exam result lookup by admission no + exam | See the Examination doc. `welcome/getstudentexam?admission_no=` returns the exam list and student name/class JSON without authentication (Welcome.php:1367-1372) |
| `/cbseexam` | `welcome/cbseexam` | CBSE exam result lookup | See the CBSE doc |
| `/annual_calendar` | `welcome/annual_calendar` | Holiday/vacation calendar (holiday_model) | |
| `/online_course` | `course` | Online course storefront (add-on) | See the Online Course doc |
| `/welcome/download/{id}` | | Downloads the online admission application form PDF | |
| `/welcome/loadCaptcha`, `/welcome/changeCurrencyFormat` | | Captcha refresh and course currency switcher | |

---

## 6. Controller → model → table mapping

| Controller | Model(s) | Table(s) |
|---|---|---|
| `admin/Frontcms` | `Frontcms_setting_model`, `Setting_model` (lang_id) | `front_cms_settings`, `sch_settings` |
| `admin/front/Page` | `Cms_page_model`, `Cms_page_content_model` | `front_cms_pages`, `front_cms_page_contents` |
| `admin/front/Menus` | `Cms_menu_model`, `Cms_menuitems_model`, `Cms_page_model` | `front_cms_menus`, `front_cms_menu_items` (+ join `front_cms_pages`) |
| `admin/front/Notice`, `Events`, `Gallery` | `Cms_program_model` | `front_cms_programs` (`type` = `notice` / `events` / `gallery`), `front_cms_program_photos` |
| `admin/front/Banner` | `Cms_program_model` | one `front_cms_programs` row with `type='banner'` (auto-created, title "Banner Images") + `front_cms_program_photos` |
| `admin/front/Media` | `Cms_media_model`, `Filetype_model` | `front_cms_media_gallery`, `filetypes` |
| `Welcome` (public) | all of the above + `Visitors_model`, `Complaint_Model` | + `visitors_book`, `complaint` (front office), email via `Mailer` |

Every table in this section appears in `controllers/install/database.sql:1327-1521`. The only indexes are primary keys plus `menu_id`, `page_id` and `program_id`. **No unique index on any `slug`** (database.sql:5784-5830), so the application alone enforces uniqueness.

Key columns:

| Table | Notable columns |
|---|---|
| `front_cms_settings` (single row, id 1) | `theme`, `is_active_front_cms`, `is_active_rtl`, `is_active_sidebar`, `sidebar_options` (JSON array: `news`, `complain`), `logo`, `fav_icon`, `contact_us_email`, `complain_form_email`, `google_analytics`, `footer_text`, `cookie_consent`, `whatsapp_url`, `fb_url`, `twitter_url`, `youtube_url`, `google_plus`, `instagram_url`, `pinterest_url`, `linkedin_url` |
| `front_cms_pages` | `page_type` (`default` for seeded pages, `manual` otherwise), `is_homepage`, `title`, `slug`, `url` (`page/<slug>`), `type` (`page`), `meta_title`, `meta_keyword`, `meta_description`, `feature_image`, `description` (HTML, longtext), `sidebar`, `publish` (unused) |
| `front_cms_page_contents` | `page_id`, `content_type` (`events` / `notice` / `gallery`). At most one per page in practice |
| `front_cms_programs` | `type`, `slug`, `url` (`read/<slug>`), `title`, `date` (news), `event_start`, `event_end`, `event_venue`, `description`, meta fields, `feature_image`, `sidebar` |
| `front_cms_program_photos` | `program_id`, `media_gallery_id` (link table between programs and media) |
| `front_cms_media_gallery` | `image` (original name), `img_name` (stored name), `dir_path`, `thumb_path`, `thumb_name`, `file_type` (MIME, or `video` for YouTube), `file_size`, `vid_url`, `vid_title` |
| `front_cms_menus` | `menu`, `slug`. Seeded `main-menu` (id 1) and `bottom-menu` (id 2) |
| `front_cms_menu_items` | `menu_id`, `menu` (label), `page_id`, `parent_id`, `weight`, `ext_url` (flag), `ext_url_link`, `open_new_tab`, `slug` |

---

## 7. Content model

### 7.1 Three kinds of content

| Concept | Stored in | Public URL | Edited via | Purpose |
|---|---|---|---|---|
| **Page** | `front_cms_pages` | `/page/{slug}` | Pages | Static content. It can optionally act as a listing of one "program" type |
| **Program** (news, event, gallery, banner) | `front_cms_programs` + `front_cms_program_photos` | `/read/{slug}` | News / Events / Gallery / Banner | Dated, repeatable items. Gallery and banner items point to media records |
| **Menu / Menu item** | `front_cms_menus`, `front_cms_menu_items` | none (navigation) | Menus | Navigation. An item links to a page (`page_id`, resolved at render time to `front_cms_pages.url`) or to an external URL |
| **Media** | `front_cms_media_gallery` | direct file URL under `uploads/gallery/...` | Media Manager | Shared asset library (images, docs, YouTube) used by pages, gallery and banner |

### 7.2 Page "content type" (listing pages)

When you create or edit a page you pick **Standard**, **Events**, **News** or **Gallery** (`Customlib::getPageContentCategory`, Customlib.php:435-443). Anything other than Standard stores one row in `front_cms_page_contents`. On the public side, `Welcome::page` (Welcome.php:95-122):

- reads the first content type;
- lists `front_cms_programs` of that type, newest `created_at` first, 12 per page, with AJAX pagination (`welcome/ajaxPaginationData`);
- for **events** on the first page, shows only events **currently running** (`event_start <= today <= event_end`, Cms_program_model.php:40-43). Upcoming and past events do not appear. The AJAX pages 2+ do not apply this filter (Welcome.php:216, 225), so page counts and contents are inconsistent.

### 7.3 How the home page is assembled

`Welcome::index` (Welcome.php:50-76):

1. Loads the `main-menu` items, takes the **first item** (lowest parent/weight) and uses its `page_slug` as the home page. The `is_homepage` flag is **not** used to pick the home page. It is only used to redirect `/page/home` to `/frontend` (line 87).
2. `$page` = that page. `home.php` echoes `$page['description']` raw. `darkgray/home.php` is **empty (0 bytes)**, so the darkgray theme never shows home page body content.
3. `$banner_images` = media linked to the `type='banner'` program. `home_slider.php` renders them as a Bootstrap carousel (4 s interval).
4. `$banner_notices` = the latest 5 news (Welcome constructor, line 29). Some themes show them in the slider area as a ticker (darkgray, material_pink, shadow_white, yellow `home_slider.php`). All themes show them in the sidebar when the "news" sidebar option is on.
5. `page_side_bar` = the global `is_active_sidebar` setting. On other pages the per-page `sidebar` flag is used instead.
6. If the online course add-on exists, the course settings are loaded for the header.

The home page does **not** automatically list latest events or gallery. To show them, add a menu item to a listing page.

### 7.4 Sidebar widgets

Rendered in `layout.php` when `$page_side_bar` is truthy (default theme lines 233-280):

| Option (`sidebar_options` JSON) | Widget |
|---|---|
| `news` | "Latest News" ticker from `$banner_notices` (5 latest), linking to `read/{slug}` |
| `complain` | Link to `page/complain` (hard-coded slug) |

### 7.5 SEO

- Every page and program has `meta_title`, `meta_keyword` and `meta_description`. `layout.php` emits `<title>` = `title` plus `<meta name="title|keywords|description">` (default/layout.php:6-9).
- For `examresult` and `annual_calendar`, the controller builds a static `$page` array with fixed meta values.
- There are no canonical tags, sitemap, Open Graph tags, or `robots` meta. Unknown slugs return **HTTP 200** (soft 404) via the `404-page` content. `show_404` issues a refresh redirect.
- Changing a page/news/event title **changes its slug and URL** (see 8), which breaks inbound links. There is no redirect from old slugs.
- `google_analytics` (free text, normally the GA `<script>` snippet) is echoed raw in `<head>` of every layout.

### 7.6 Menus

- Only two menus are rendered: slug `main-menu` (header) and `bottom-menu` (footer). Other menus you create are stored but never displayed unless a theme is customised.
- Nesting is limited to **two levels**. `Menus::updateMenu` (Menus.php:165-188) flattens the nestable JSON to parent/child and ignores grandchildren. `weight` is a running counter.
- A parent item that has children renders as a dropdown toggle (`href="#"`), so its own link is not clickable (default/header.php:76-78).
- An external link item stores `ext_url=1` and `ext_url_link`. If the link ends with `online_admission`, `examresult`, `online_course` or `cbseexam`, `page_slug` is set so the "active" highlight works (Cms_menuitems_model.php:151-163).
- The seeded "Contact Us" menu item points to `page_id 76`, but the seeded contact page has `id 4` (database.sql:1393 vs 1428). On a fresh install this link resolves to an empty URL (unverified on live data).

---

## 8. Business rules

| Rule | Where | Notes |
|---|---|---|
| Slug generated from the title (`url_title`, lower-case, dashes, accented chars converted). If taken, `-1`, `-2`, … are appended | `libraries/Slug.php:100-166` | Checked per table (`front_cms_pages`, `front_cms_programs`, `front_cms_menus`, `front_cms_menu_items`), not across tables. There is no DB unique index |
| Slug **recomputed on every edit** | Page.php:137, Notice.php:123, Gallery.php:156, Menus.php:158 | Renaming a page renames its URL. Menu links survive because they join on `page_id`. Hard-coded links (`page/complain`, `page/404-page`, `page/contact-us`, `page/cookie-policy`) break |
| Events edit calls `create_uri($data)` **without the record id** | Events.php:188 (correct call commented at 191) | Every save of an event finds its own slug "taken" and appends `-1`. The URL changes on each edit |
| Reserved/system pages: `home` (is_homepage), `complain`, `404-page`, `contact-us` (`page_type='default'`) | database.sql:1424-1428 | The **Delete** button is hidden for `page_type='default'` only in the view (views/admin/front/pages/index.php:99). `Page::delete` does not check it (Page.php:145-153), so `GET admin/front/page/delete/home` deletes the home page |
| Menu name must be unique | `Cms_menu_model::valid_check_exists` | Only on create |
| Deleting a menu does not delete its items. Deleting a page does not delete its `front_cms_page_contents` or menu items pointing to it | Cms_menu_model.php:96-100, Cms_page_model.php:94-115 | Orphans remain. Orphaned menu items render with an empty URL |
| Deleting a news/event/gallery item does not delete `front_cms_program_photos` rows | Cms_program_model.php:300-322 | Orphan link rows |
| Program `type` is enforced on delete (`removeBySlug($slug, 'notice'|'events'|'gallery')`) | | Prevents deleting another type by slug |
| `publish`, `publish_date`, `is_active` columns exist but are **never checked** on the public side | Welcome.php / models | Everything saved is live immediately. The seeded 404 page has `publish=0` and is still shown |
| Banner: one hidden `front_cms_programs` row of `type='banner'`, created automatically on the first banner add | Cms_program_model.php:324-349 | It is reachable at `read/` + its (NULL) slug: unverified |
| Saving CMS settings also overwrites `sch_settings.lang_id` with the language selected on that form | Frontcms.php:100-102 | Changes the whole school's default language |
| Logo: jpg/jpeg/png, client MIME gif/jpeg/png, ≤ 200 KB | Frontcms.php:139-166 | Extension check is case-sensitive (`.PNG` rejected). GIF MIME passes but the `.gif` extension fails. **Favicon is not validated at all** |
| Media upload allowed types come from **System Settings → File Types** (`filetypes` table: image/file extensions, MIME list, max size) | Media.php:128-166, 423-457 | |
| YouTube: the URL is validated by calling `https://www.youtube.com/oembed?url=...`. The thumbnail is downloaded into `uploads/gallery/youtube_video/` | Media.php:360-417, ImageResize.php:139-163 | SSL verification is disabled when downloading the thumbnail |

Storage folders:

| Content | Folder |
|---|---|
| Logo, favicon | `uploads/school_content/logo/` |
| Media library files and thumbnails (200×200 or 200×130) | `uploads/gallery/media/`, `uploads/gallery/media/thumb/` |
| YouTube thumbnails | `uploads/gallery/youtube_video/`, `.../thumb/` |
| Legacy event photos | `uploads/gallery/event_images/` |
| Default listing image | `uploads/gallery/gallery_default.png` |

Stored names follow the pattern `time()-uniqid(rand())!<original name>`. `Media_storage::fileview` strips everything up to `!` for display. With multi-tenant `folder_path` set in the admin session, `customlib->getFolderPath()` is prefixed (Customlib.php:46-65).

---

## 9. Behaviour when Front CMS is disabled

| `is_active_front_cms` | `online_admission` | Result for anonymous visitor |
|---|---|---|
| 1 | any | Full public site with `layout.php` |
| 0 | 0 | Every `Welcome` URL (including `/`) redirects to `site/userlogin`. The site becomes the login page |
| 0 | 1 | Only `welcome/admission`, `editonlineadmission`, `online_admission_review`, `getSections`, `submitadmission`, `checkadmissionstatus` and `checkout/index|successinvoice|paymentfailed` are allowed, and they render with `base_layout.php` (no menus). Everything else, including `examresult`, `annual_calendar` and `/`, redirects to login |
| (no settings row) | — | Redirect to `site/userlogin` |

`examresult`, `cbseexam` and `annual_calendar` pass `front_layout` to `load_theme`, so they use `base_layout.php` when the CMS is off. That only matters if the whitelist is changed, because today they are redirected first.

Maintenance mode (`sch_settings.maintenance_mode`) takes precedence over all of the above and shows `views/maintenance.php`.

---

## 10. Notifications: contact and complaint forms

The body of the page includes the shortcode `[form-builder:contact_us]` or `[form-builder:complain]`. `Welcome::page` (Welcome.php:124-198) then:

1. extracts the form name (`Customlib::getFormString`) and loads the field definition from `config/form-builder.php`, which covers name, email, subject/contact_no and description, plus a captcha when enabled in the captcha settings for `contact_us` / `complain`;
2. applies the validation rules from that config (`trim|required|xss_clean`, `valid_email`, `callback_check_captcha`);
3. on success:
   - `contact_us` → inserts a **Visitor Book** row (`source='Online'`, `purpose=subject`, note suffixed "(Sent from online front site)");
   - `complain` → inserts a **Complaint** row (`complaint_type='General'`, `source='Online'`);
   - emails **all posted fields** as `Key: value<br/>` to `front_cms_settings.contact_us_email` with subject = the posted hidden field `email_title` (lines 184-194). The configured `complain_form_email` is **never used** anywhere in the code, and complaints also go to `contact_us_email`;
   - sets flash message `success_message` and redirects back to `page/{slug}`.

The visitor gets no auto-reply. `mail_response` in form-builder config is read but not sent (line 155).

---

## 11. Theme customisation guide (developers)

### 11.1 Anatomy of a theme

```
application/views/themes/<theme>/
├── layout.php          full page: <head> (meta, favicon, CSS, RTL CSS, GA), top bar (social, email/phone,
│                       login/cart), $header, $slider, $content (+ sidebar), $footer, JS includes
├── base_layout.php     minimal chrome, used when front CMS is disabled (admission/exam pages)
├── header.php          logo + main menu (uses $main_menus, $active_menu)
├── home_slider.php     banner carousel ($banner_images), some themes also include news ticker
├── footer.php          footer menu ($footer_menus), footer_text, social links, cookie consent, JS
├── social_media.php    icons from front_setting *_url fields
├── home.php            home page body ($page['description'])
└── pages/
    ├── page.php                   CMS page + form-builder replacement + listing
    ├── ajax-pagination-data.php   listing page 2..n
    ├── read.php                   news/event/gallery detail
    ├── admission.php, editadmission.php, online_admission_review.php, (material_pink: payment.php)
    ├── examresult.php, annual_calendar.php
backend/themes/<theme>/  css/ js/ images/ fonts/ rtl/ datepicker/
backend/images/front_theme/theme_<theme>.jpg   preview image shown in admin settings
```

Note: `cbseexam` loads `pages/cbseexam`, which none of the six core themes contain. It presumably ships with the CBSE add-on (unverified).

### 11.2 Variables available to theme views

`$front_setting` (settings row object), `$school_setting` (school details), `$main_menus`, `$footer_menus`, `$page` (array), `$page_side_bar`, `$active_menu`, `$banner_images`, `$banner_notices`, `$base_assets_url`, `$setting_data`, `$is_captcha`, `$layout_type`, `$featured_image` (read pages), `$page_content_type`, `$page_form`, `$form`, `$form_name`, and `$course_setting` (with the online course add-on).

### 11.3 Adding a new theme

1. Copy `views/themes/default` to `views/themes/<new>` and `backend/themes/default` to `backend/themes/<new>`.
2. Add `'<new>' => 'theme_<new>.jpg'` to `$config['ci_front_themes']` in `config/ci-blog.php`, and put the preview in `backend/images/front_theme/`.
3. In the copied `layout.php`, fix the hard-coded partial path `$this->view('/themes/default/social_media')`. Existing themes hard-code paths: shadow_white, yellow and material_pink all load **darkgray's** `social_media.php` (e.g. yellow/layout.php:57), so editing their own copy has no effect.
4. Select the theme in **System Settings → Front CMS**.

The theme name is taken from `front_cms_settings.theme` and concatenated into view paths without a whitelist (MY_Controller.php:292, 330-344). Always choose it through the admin radio list.

### 11.4 Output escaping conventions

Theme views echo almost everything raw: titles, descriptions, menu labels, meta, footer text and GA. Treat all CMS fields as trusted HTML authored by staff. If you give CMS privileges to less-trusted users, add `html_escape()` in the views.

---

## 12. Quirks, bugs and security observations

Severity is the author's estimate. "Admin" means any logged-in staff account, since RBAC is missing on several endpoints.

### 12.1 Security

| # | Issue | Evidence | Severity |
|---|---|---|---|
| S1 | **Unvalidated favicon upload.** Only `logo` has a validation callback. `fav_icon` goes straight to `media_storage->fileupload`, which keeps the original extension, into web-reachable `uploads/school_content/logo/`. A `.php` file uploaded there could execute unless the web server blocks PHP in `uploads/` (no `.htaccess` found in `uploads/`). The save also requires only `can_view` | Frontcms.php:21, 37, 87-97; Media_storage.php:19-35 | High |
| S2 | **Media upload writes files before validating.** `ImageResize::resize` `move_uploaded_file`s every file (original extension kept) into `uploads/gallery/media/`. Extension/MIME/size checks run afterwards and only skip the DB insert, so rejected files stay on disk. `$validation` is also reset to 1 per file, so only the last file's result counts | Media.php:139-166; ImageResize.php:56-72 | High |
| S3 | **Legacy `events/ajaxupload` has no RBAC and no validation.** It calls `resize()` with 3 args, but the signature takes 1, so `dir_path` is empty and files land in the folder path root (application web root when `folder_path` is empty) (unverified at runtime). The DB insert then fails on non-existent columns | Events.php:113-148; schema database.sql:1479-1485 | High |
| S4 | **CSRF disabled globally** and deletes are GET links (`page/delete`, `menus/delete`, `notice/delete`, …) | config/config.php:444 | Medium |
| S5 | **Stored XSS by design.** Page, news and event `description` is saved with XSS filtering off (`post('description', false)` + `htmlspecialchars_decode`) and echoed raw on public pages. `google_analytics`, `footer_text`, `cookie_consent` and meta fields are also raw | Page.php:66,120; Notice.php:69; Events.php:66; home.php; pages/read.php:10; layout.php:6-9,48 | Medium (staff-authored) |
| S6 | Stored XSS in the admin media grid: `vid_url` and file names are concatenated into HTML attributes unescaped | Media.php:251-278 | Low-Medium |
| S7 | Missing RBAC: `menus/additem`, `menus/deleteMenuItem`, `events/delete_image`, `events/enableFeatured`, `media/getPage`, `media/getMedia` | Menus.php:55, 202; Events.php:86-111; Media.php:33-95 | Medium |
| S8 | **Contact form email injection.** The mail subject comes from the posted hidden `email_title`, and the body concatenates every POST key and value (no escaping) into HTML mail to the school. An attacker can send arbitrary HTML/links "from the school site". There is no rate limit when captcha is off | Welcome.php:184-194 | Medium |
| S9 | Unauthenticated `welcome/getstudentexam?admission_no=` returns student names, roll no, class/section and exams for any admission number (enumerable) | Welcome.php:1367-1372; Examstudent_model.php:174-180 | Medium |
| S10 | YouTube URL concatenated into the oEmbed URL without `urlencode`. The thumbnail is fetched with SSL verification disabled | Media.php:361; ImageResize.php:147-158 | Low |
| S11 | Menu external links accept any URL (open redirect/phishing link via menu). Whether `xss_clean` strips `javascript:` here is unverified | Menus.php:92-94 | Low |

### 12.2 Functional bugs

| # | Issue | Evidence |
|---|---|---|
| B1 | Default pages can be deleted via URL. Protection exists only in the view | Page.php:145-153; views/admin/front/pages/index.php:99 |
| B2 | Event slug changes on every edit (`create_uri` without id) | Events.php:188 |
| B3 | Events listing shows only events running today. AJAX pages 2+ show all events | Cms_program_model.php:40-43; Welcome.php:106, 216 |
| B4 | `page()` with an unknown slug uses `$page['is_homepage']` / `$page['description']` on `false`: PHP warnings, then renders the 404 page with HTTP 200 | Welcome.php:80-87, 124 |
| B5 | `read()` with an unknown slug renders an empty page (no 404) | Welcome.php:231-246 |
| B6 | `load_theme_form()` calls `count($menu_list > 0)` (count of a bool), which throws a TypeError on PHP 8. `load_theme()` `count($menu_list)` fails too if `main-menu` / `bottom-menu` were deleted (getBySlug returns null) | MY_Controller.php:318, 322, 355, 359 |
| B7 | `Welcome::index` crashes or shows nothing if the main menu has no items (home is derived from the first item) | Welcome.php:52-60 |
| B8 | `enableFeatured` updates column `featured_img`, which is not in `front_cms_program_photos` (SQL error). Legacy `addImage` inserts non-existent columns | Cms_program_model.php:59-75, 251-256 |
| B9 | Media delete removes `thumb/<img_name>` but thumbnails are stored as `<unique>thumb_<name>`, so thumbnails are never deleted. YouTube thumbnails (different folder) are never deleted either | Media.php:106-112 |
| B10 | `complain_form_email` setting is never used. Complaints are emailed to `contact_us_email` | Welcome.php:192-194 |
| B11 | News ticker month label is computed but not echoed (missing `echo`) | themes/default/layout.php:257 |
| B12 | `darkgray/home.php` is empty, so home page content is invisible in that theme | views/themes/darkgray/home.php |
| B13 | Themes share darkgray's `social_media.php` via hard-coded paths | shadow_white/layout.php:87, yellow/layout.php:57, material_pink/layout.php:107 |
| B14 | Seed menu item "Contact Us" references `page_id 76` (the contact page is id 4) | database.sql:1393, 1428 |
| B15 | Menus nest only 2 levels. Deeper levels in the drag-and-drop UI are silently flattened or ignored | Menus.php:173-185 |
| B16 | Frontcms settings form silently changes the school's default language (`sch_settings.lang_id`) | Frontcms.php:100-102 |
| B17 | `Customlib::getFolderPath()` guest branch assigns `$base_url` instead of `$folder_path` (undefined variable, returns null) | Customlib.php:56-58 |
| B18 | `Frontcms::handle_upload` uses undefined `$error .=` | Frontcms.php:146 |
| B19 | Footer cookie banner links to `page/cookie-policy`, which is not seeded (it resolves to the 404 page unless created) | themes/default/footer.php:4 |
| B20 | `Welcomes` controller (`welcomes/show`) is a leftover stub that loads `welcome_message` | controllers/Welcomes.php |

---

## 13. Operational tips for functional consultants

- **Change the home page**: drag the desired page to the **first position** of the Main Menu. Do not rely on the "home" page title or flag.
- **Show news, events or a gallery**: create a page with content type News/Events/Gallery (the body can be short intro text), then add it to a menu.
- **Upcoming events will not show** on the Events listing until their start date (B3). Consider setting the start date to the announcement date.
- **Do not rename** the `complain`, `contact-us` or `404-page` pages, because the slugs are referenced in code.
- Before go-live, set **Contact Us Email**, enable captcha for contact/complain forms (System Settings → Captcha), and set up the cookie-policy page if the cookie banner is used.
- The public site needs the `install` controller folder removed. Otherwise every front request dies with "Delete the install folder…" (MY_Controller.php:384-388).
- Give **Front CMS Setting** only to fully trusted administrators (S1, S5).
