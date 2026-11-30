# Module report: `cms` (Front CMS and the public school website)

Backend: `apps/backend/app/modules/cms/`. Tests: `apps/backend/tests/modules/cms/` (48 tests).
Frontend admin: `apps/frontend/src/features/cms/` with routes under `src/app/(admin)/admin/cms/*` and `src/app/(admin)/admin/settings/front-cms`. Messages are in the `cms` namespace.
Public website: the `src/app/(site)/` route group at `/`, plus `src/app/sitemap.ts` and `src/app/robots.ts`. Messages are in the `cmsSite` namespace.
Mocks: `src/mocks/cms-handlers.ts`.
Functional reference: `docs/45-module-front-cms-public-website.md`.

## Package layout (backend)

| File | Contents |
|---|---|
| `models.py` | The ten `cms_*` tables (listed below) |
| `schemas.py` | Admin and public Pydantic models (all prefixed `Cms…` / `PublicCms…`) |
| `validators.py` | Pure helpers: `slugify`, slug/colour checks, http(s) and site-link checks, Google Maps embed check (accepts the `<iframe>` snippet and keeps only its `src`) |
| `common.py` | Publication state (`content_state`, `live_clause`, `state_clause`), "publish now" default, slug resolution, media refs and URLs, public paths, the school's local date |
| `content_service.py` | Pages (including the `home` and `contact` system pages), news, events |
| `gallery_service.py` | Albums and their images, banners |
| `media_service.py` | Media library: upload through `files.service.save_upload`, usage check, delete |
| `menus_service.py` | Header and footer menus (two levels), link resolution, reorder |
| `site_service.py` | CMS settings, the contact-message inbox, every public endpoint, the contact form |
| `service.py` | Public function for other modules: `is_site_live(db)` |
| `routes_admin.py`, `routes_public.py`, `router.py` | Endpoints (auto-discovered) |

## Tables (new, owned by `cms`)

No Alembic revision was written (coordinator only). Tests build the schema with `create_all`.

| Table | Purpose | Key constraints |
|---|---|---|
| `cms_settings` | One row: `is_enabled` (default **false**), primary/accent colours, `favicon_media_id`, contact email/phone/address, footer text, Google Maps embed URL, SEO description, `show_apply_link`, `social_links` JSONB, `home_sections` JSONB | CHECK singleton; FK favicon → `cms_media` RESTRICT |
| `cms_media` | Media library item: `file_id` (a public `files` row), `kind` (`image`/`document`), title (also the alt text) | unique `file_id`; FK files RESTRICT; hard delete |
| `cms_pages` | Title, slug, `system_key` (`home`/`contact`), sanitised `body_html`, SEO title/description, featured image, `status` (`draft`/`published`), `publish_at` | partial unique `slug` where not deleted; unique `system_key`; soft delete |
| `cms_news` | Title, slug, summary, sanitised body, image, status, `publish_at`, `expires_at` | partial unique slug; CHECK expiry after publish; soft delete |
| `cms_events` | Title, slug, summary, sanitised body, venue, `start_date`/`end_date`, image, status, `publish_at` | partial unique slug; CHECK `end_date >= start_date`; soft delete |
| `cms_gallery_albums` | Title, slug, description, optional cover, status, `publish_at` | partial unique slug; soft delete |
| `cms_gallery_images` | An album image: media, caption, `sort_order` | unique (album_id, media_id); FKs RESTRICT |
| `cms_banners` | Home-page slide: media (required), title, caption, link URL and label, `sort_order`, `is_active`, `starts_on`/`ends_on` | CHECK date range; hard delete (presentation only) |
| `cms_menu_items` | `location` (`header`/`footer`), `parent_id` (self FK), label, `link_type` (`page`/`news`/`events`/`gallery`/`url`), `page_id` or `url`, `open_in_new_tab`, `is_active`, `sort_order` | CHECK `page_id` set iff type is page; CHECK `url` set iff type is url; FKs RESTRICT |
| `cms_contact_messages` | Contact form submission: name, email, phone, subject, message, `status` (`new`/`read`/`archived`), IP, user agent, `notified_at` | hard delete (personal data) |

Every CMS image is a `cms_media` row that wraps a `files` row with `is_public=true`. Pages and the public website use `files.service.public_url()`, which points to `/api/v1/files/public/{id}`.

## Endpoints

### Admin (`/api/v1/cms/...`)

Every mutation is audited with entity types `cms_page`, `cms_news`, `cms_event`, `cms_gallery_album`, `cms_banner`, `cms_media`, `cms_menu_item`, `cms_menu` (reorder, `entity_id` = location), `cms_settings` and `cms_contact_message`. Lists return `Page[T]`.

| Method and path | Permission | Notes |
|---|---|---|
| `GET /cms/settings`, `PUT /cms/settings` | `front_cms_setting:view` / `:edit` | Also returns `module_enabled`, `site_live`, school name and logo (branding comes from General settings) |
| `GET /cms/contact-messages[/{id}]` | `front_cms_setting:view` | Filters `status`, `q`. Sort `created_at`, `name`, `status` |
| `PATCH /cms/contact-messages/{id}`, `DELETE …` | `front_cms_setting:edit` | Mark new/read/archived; delete |
| `GET/POST /cms/pages`, `GET/PATCH/DELETE /cms/pages/{id}` | `cms_page:view/add/edit/delete` | Filter `state` (`draft`/`scheduled`/`published`/`expired`). System pages are listed first. Delete gives 409 `system_page` or `in_use` (linked from a menu) |
| `/cms/news[...]` | `cms_news:*` | Same shape, plus `expires_at` (422 `invalid_expiry`) |
| `/cms/events[...]` | `cms_event:*` | 422 `invalid_date_range` |
| `GET/POST /cms/gallery`, `GET/PATCH/DELETE /cms/gallery/{id}` | `cms_gallery:*` | Detail includes the ordered images. Delete soft-deletes the album and removes its image links; the media stay in the library |
| `POST /cms/gallery/{id}/images`, `PUT …/images/order`, `PATCH/DELETE …/images/{image_id}` | `cms_gallery:edit` | Add from the library (images only; duplicates skipped), reorder (complete list, else 422 `invalid_order`), caption, remove |
| `GET /cms/banners`, `POST`, `PATCH /{id}`, `PUT /order`, `DELETE /{id}` | `cms_banner:view` / **`add`** (create, update, reorder) / `delete` | There is no `cms_banner:edit` key (see Requests). `state` = `active`/`scheduled`/`ended`/`inactive`, using the school's local date |
| `GET /cms/media`, `POST` (multipart `file`, `kind`, `title`), `GET/PATCH /{id}`, `GET /{id}/usage`, `DELETE /{id}` | `cms_media:view` / **`add`** (upload, rename) / `delete` | Delete gives 409 `in_use` with `details.usages` while a page, news item, event, album, banner or the favicon uses it (also detects `/files/public/<id>` pasted into bodies) |
| `GET /cms/menus/link-options` | `cms_menu:view` | Pages to link to |
| `GET /cms/menus/{header|footer}` | `cms_menu:view` | Tree, with the resolved `href` (null when the page is unpublished or missing) |
| `POST /cms/menus/{location}/items` | `cms_menu:add` | 422 `page_required`, `url_required`, `invalid_page`, `invalid_parent`, `menu_too_deep` |
| `PUT /cms/menus/{location}/order` | `cms_menu:edit` | Every item once, with `parent_id`. Depth is validated |
| `PATCH /cms/menu-items/{id}`, `DELETE …` | `cms_menu:edit` / `delete` | Delete gives 409 `has_children` |

### Public (`/api/v1/public/cms/...`, no authentication)

GET responses carry `Cache-Control: public, max-age=60, stale-while-revalidate=300`. Error responses are not cached. Lists take `?page=&size=` (size at most 50).

| Method and path | Notes |
|---|---|
| `GET /site` | Always 200. `enabled` is false unless the `front_cms` module is on **and** `cms_settings.is_enabled`. Includes branding (school name, logo, favicon, locale, RTL), colours, contact details, social links, footer, map, home sections, `show_apply_link` (also requires the `online_admission` module) and both menus |
| `GET /menus` | Header and footer trees (active items with an available target only) |
| `GET /home` | Sections, the published `home` page, live banners, the 3 latest news, the 3 next events and the 6 latest albums that have images |
| `GET /pages/{slug}` | Published page (system pages included) |
| `GET /news`, `GET /news/{slug}` | Published and not expired |
| `GET /events?when=upcoming|past|all`, `GET /events/{slug}` | Upcoming means `end_date >= today` (school timezone) |
| `GET /gallery`, `GET /gallery/{slug}` | Published albums that have at least one image |
| `GET /sitemap` | Every public path with `updated_at` |
| `POST /contact` | 202. Rate limited per IP: 20 attempts per hour (429 `rate_limited`), 5 stored messages per hour. Honeypot `website` (a filled-in honeypot gets a fake 202 and nothing is stored). Length limits; unknown fields are rejected (no injected `email_title`). The message is stored, audited (actor none), and then sent with `notify_safely("cms_contact_message")` to the contact email (the school email by default), with every value autoescaped |

Content is public only when it is not deleted, has status `published` and `publish_at <= now`; news also needs `expires_at` to be empty or later than now. When the site is disabled, every endpoint except `/site` returns 404 `site_disabled`.

## Public website (Next.js `(site)` group)

- **Routes:**
  - `/` (home)
  - `/p/[slug]` (`/p/home` redirects to `/`, `/p/contact` to `/contact`)
  - `/news`, `/news/[slug]`
  - `/events` (Upcoming and Past tabs), `/events/[slug]`
  - `/gallery`, `/gallery/[album]` (lightbox)
  - `/contact` (system page text, contact details, map iframe and the form)
  - `sitemap.xml`, `robots.txt`
  - `(site)/not-found.tsx` and `(site)/error.tsx` render inside the site chrome.
- **When the site is off:** the layout fetches `/public/cms/site` and calls `redirect("/login")` when it is disabled or the API cannot be reached. So `/` keeps redirecting to the login page as before. `/login`, `/admin`, `/portal` and `/apply` are outside the group and are unaffected. `middleware.ts` was not changed and still matches only `/admin` and `/portal`.
- **Data:** server components call `features/cms/public-api.ts`, which uses `fetch(..., { next: { revalidate: 60, tags: ["cms-public"] } })`. Pages also export `revalidate = 60`. The root layout reads the locale cookie, so pages render per request; the API data is still cached for 60 seconds, so admin changes show up within about a minute. Nothing is fetched at build time (`sitemap.ts`/`robots.ts` are `force-dynamic`).
- **API base on the server:** `API_INTERNAL_URL` (optional, server only) or else `NEXT_PUBLIC_API_URL`.
- **SEO:** `generateMetadata` on every page sets the title template `%s · <school>`, description (missing ones inherit the site description), canonical URL, Open Graph tags (article type for news), favicon and `metadataBase` from the request host.
- **Accessibility and UI:**
  - skip link, landmarks and `aria-current` in the navigation;
  - desktop dropdown menus, and a mobile sheet menu;
  - a carousel that can be paused and used from the keyboard, with no autoplay when reduced motion is preferred;
  - a gallery lightbox driven by the arrow keys;
  - logical CSS (RTL-safe), with the locale switcher and theme toggle in the header.
  - Theme colours become CSS variables, and the foreground colour is chosen by WCAG contrast.
- **Content HTML** is rendered as-is because the API has already sanitised it.

## Admin frontend

- **Pages, News, Events, Gallery:** DataTable lists with a state filter, CSV export and row actions (edit, view on site, delete). Edit sheets contain:
  - title and slug;
  - the rich-text editor, reused from communications (`RichTextField`);
  - an image from the media library (`MediaPickerField`, which can also upload);
  - status and publication date (`datetime-local`);
  - SEO fields, and expiry for news.
  - Gallery has a "Manage images" sheet for adding several images, captions, reordering with buttons, and removing.
- **Banners:** a card list with up/down ordering and a form for the image, heading, caption, link and active dates.
- **Media:** a table with upload (images or documents), rename, copy link, "where used", and delete. A 409 opens the usage list.
- **Menus:** Header and Footer tabs with a two-level tree. Buttons move items up and down and indent or outdent them, saved through `PUT …/order`. The item dialog validates the link type and requires http(s) external URLs. Items whose page is unpublished are flagged.
- **System Settings → Front CMS:**
  - website on/off, the "Apply online" link, site description;
  - colours and favicon; the logo and name come from General settings;
  - home sections, contact details, map embed (with a preview), social links, footer text;
  - a **Contact messages** tab (inbox: read, mark unread, archive, reply by email, delete).
  - It warns when the `front_cms` module is switched off.

## Business rules (and legacy behaviour not ported)

| Legacy (docs/45) | Rewrite |
|---|---|
| `publish`, `publish_date` and `is_active` were never checked; everything was live (§8) | Draft, scheduled and expired content is never served. Publishing without a date publishes now |
| Slug recomputed on every save; the events slug gained `-1` on each edit (B2); no unique index | Generated once from the title (with `-2`, `-3`…). It changes only when an editor changes it. Unique among live rows (partial index). An explicit duplicate gives 409 `slug_taken` |
| Default pages deletable by URL (B1) | `home` and `contact` system pages are created automatically, cannot be deleted (409) and keep their slug (422) |
| Deleting pages and menus left orphans (§8) | A page linked from a menu cannot be deleted (409 `in_use`). A menu item with children cannot be deleted (409). Album deletion removes its image links |
| Stored XSS: raw HTML, GA snippet, footer and meta echoed raw (S5, S6) | Bodies go through the communications allowlist sanitiser. Every other field is plain text, escaped by React. No analytics or raw snippet field. The map must be a Google Maps https embed URL |
| Unvalidated favicon and media uploads, written before validation (S1, S2, S3) | `files.service.save_upload`: extension, sniffed content and size are checked before storing. Files get random names and SVG/HTML are refused. The favicon is a media-library image |
| Missing RBAC on menus and media endpoints; GET deletes; CSRF off (S4, S7) | Every endpoint has a catalog permission. Deletes are `DELETE` requests with bearer tokens |
| Menu external links accepted any URL (S11) | Only http(s) URLs. Banner links can also be site paths (`/apply`) |
| Contact form mailed every raw POST field, with the subject taken from the form; no rate limit (S8); `complain_form_email` unused (B10) | Fixed fields with length limits, honeypot, per-IP rate limits, stored for review, admin-editable `cms_contact_message` template with autoescaped values |
| Events listing showed only events running today (B3) | Upcoming (including running) and Past views |
| Unknown slugs returned HTTP 200 (B4, B5) | Real 404s |
| Home page was the first main-menu item (B7) | Dedicated `home` system page plus configurable sections |
| Two-level menu depth silently flattened (B15) | Depth is validated (422 `menu_too_deep`) |
| Saving CMS settings changed the school language (B16) | Settings never touch school settings |
| Themes (six PHP themes), sidebar widgets, cookie banner, YouTube media, complaint form | Not ported: one responsive theme with configurable colours (see gaps) |

## Edits outside my packages

- **`apps/backend/app/modules/communications/events.py`:** appended one `EventDef` (`cms_contact_message`, email by default, audience `staff`). The change is additive. `notify_safely` needs a registered event, so this was the only way to route the contact form through the editable, logged templates. I re-read the file before editing it. The alumni agent has since appended its own event after mine.
- **Sanitiser:** reused `app.modules.communications.sanitizer.sanitize_html`, which is already public. No wrapper was needed.
- **`apps/frontend/src/app/page.tsx` deleted:** it only did `redirect("/admin")`. `src/app/(site)/page.tsx` now owns `/`, and redirects to `/login` when the site is off. A logged-in user lands on `/login`, which forwards them to `/admin` or `/portal` as before.
- **New `apps/frontend/src/app/sitemap.ts` and `apps/frontend/src/app/robots.ts`:** both must live at the app root.
- **`src/config/navigation.ts`:** flipped `status` to `"ready"` for `cms_events`, `cms_gallery`, `cms_news`, `cms_media`, `cms_pages`, `cms_menus`, `cms_banners` and `front_cms_settings`.
- **`src/messages/en.json`:** added the `cms` and `cmsSite` namespaces.
- **`src/mocks/handlers.ts`:** one import and one spread (`cmsHandlers`).
- **Cross-feature import, no edit:** the admin forms import `RichTextField` from `features/communications/components/rich-text-editor`.

## Checks

- **Backend:**
  - `uv run ruff check` and `uv run ruff format --check` are clean;
  - `uv run pytest tests/modules/cms` gives 48 passed;
  - `uv run mypy app/modules/cms` is clean.
- **Frontend:**
  - `npm run test`: 25 files / 130 tests pass, including 5 CMS files (utils, schemas, contact form, menus page, pages page).
  - `npm run lint` and `npm run typecheck` are clean for the CMS files. The only errors are in other agents' in-progress files (custom-fields, homework, calendar, online-exams, system-config).
- **Manual run (API on 8117, frontend on 3117, scratch DB `test_p4_cms_run`):**
  - With the site off, `/` and `/news` redirect (307) to `/login`; `/admin` still redirects to `/login?next=/admin`; `/apply` gives 200.
  - After enabling the site and seeding content through the API, every public route renders: home with banner, news, events and gallery; pages; lists; details; contact.
  - Drafts give 404, and `/p/home` redirects to `/`.
  - `sitemap.xml` lists the published paths and `robots.txt` lists the sitemap.
  - A `<script>` in a page body is stripped.
  - The contact POST passes CORS, returns 202 and the email is logged.
  - All admin CMS routes compile.

## Remaining gaps

- **Themes:** there is one theme, with only the colours configurable. The legacy RTL toggle follows the app locale instead.
- **Not ported:** YouTube/video media items, the sidebar "latest news" widget, the cookie-consent banner, and the complaint form (complaints belong to front office).
- **Inline images:** the rich-text editor has no "insert image from the library" button; featured images and galleries cover images. Pasted `/files/public/<id>` links are still counted by the media usage check.
- **Cache delay:** published changes appear on the site after the 60-second cache. There is no on-demand `revalidateTag` hook from the admin, because that would need a Next.js route handler secret shared with the API.
- **Draft images:** media files are public by id (that is what the public site needs), so a draft's image can be fetched by anyone who knows its file id.
- **Banner "active dates"** are whole days in the school timezone; there are no times.

## Requests

1. **Permission catalog:** add `edit` to `cms_banner` and `cms_media`. Until then, updating or reordering a banner and renaming a media item require `cms_banner:add` / `cms_media:add` (documented in `routes_admin.py`). After the change, switch those dependencies to `edit` and run `npm run sync:permissions`.
2. **Optional new permission:** a dedicated `cms_contact_message` key (VED). The inbox currently uses `front_cms_setting:view` / `:edit`.
3. **docker-compose:** set `API_INTERNAL_URL: http://backend:8000/api/v1` on the `frontend` service. Server components cannot reach `localhost:8000` from inside the container, so without it the public site would treat the API as unreachable and redirect to `/login`.
4. **Alembic:** a revision for the ten `cms_*` tables (partial unique slug indexes `uq_cms_*_slug_live`, and the CHECK constraints listed above).
5. **Communications owner:** please confirm the `cms_contact_message` event, and consider showing it in Notification Settings under a "Website" group.
