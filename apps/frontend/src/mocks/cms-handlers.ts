/**
 * MSW handlers for the Front CMS admin pages (apps/backend/app/modules/cms) and the public
 * contact form. The public website itself is rendered by server components that call the
 * real API, so only the client-side public call (contact form) is mocked here.
 */
import { http } from "msw";

import type {
  CmsAlbum,
  CmsBanner,
  CmsContactMessage,
  CmsContentState,
  CmsEvent,
  CmsMedia,
  CmsMediaRef,
  CmsMenuItem,
  CmsMenuLocation,
  CmsNews,
  CmsPage,
  CmsSettings,
} from "@/features/cms/schemas";

import {
  API,
  apiError,
  body,
  daysFromToday,
  idParam,
  isoNow,
  json,
  newId,
  noContent,
  notFound,
  paginate,
  route,
  scoped,
} from "./module-kit";

const PNG_DATA =
  "data:image/svg+xml;utf8," +
  encodeURIComponent(
    '<svg xmlns="http://www.w3.org/2000/svg" width="400" height="300"><rect width="400" height="300" fill="#93c5fd"/></svg>',
  );

function state(
  status: string,
  publishAt: string | null,
  expiresAt?: string | null,
): CmsContentState {
  const now = new Date().toISOString();
  if (status === "draft") return "draft";
  if (publishAt && publishAt > now) return "scheduled";
  if (expiresAt && expiresAt <= now) return "expired";
  return "published";
}

function slugify(value: string): string {
  return (
    value
      .normalize("NFKD")
      .replace(/[^\w\s-]/g, "")
      .toLowerCase()
      .trim()
      .replace(/[\s_-]+/g, "-")
      .replace(/^-+|-+$/g, "") || `item-${newId()}`
  );
}

function mediaRow(id: number, title: string): CmsMedia {
  return {
    id,
    file_id: id + 1000,
    kind: "image",
    title,
    url: PNG_DATA,
    original_name: `${slugify(title)}.png`,
    content_type: "image/png",
    size_bytes: 24_576,
    created_at: isoNow(),
    updated_at: isoNow(),
  };
}

const ref = (m: CmsMedia | undefined): CmsMediaRef | null =>
  m ? { id: m.id, kind: m.kind, title: m.title, url: m.url } : null;

const cms = scoped(() => {
  const media: CmsMedia[] = [
    mediaRow(1, "Campus"),
    mediaRow(2, "Sports day"),
    mediaRow(3, "Library"),
  ];
  const now = isoNow();
  const pages: CmsPage[] = [
    {
      id: 1,
      title: "Home",
      slug: "home",
      system_key: "home",
      status: "published",
      state: "published",
      publish_at: now,
      public_path: "/",
      featured_media: null,
      featured_media_id: null,
      body_html: "<p>Welcome to our school.</p>",
      seo_title: null,
      seo_description: null,
      created_at: now,
      updated_at: now,
    },
    {
      id: 2,
      title: "Contact us",
      slug: "contact",
      system_key: "contact",
      status: "published",
      state: "published",
      publish_at: now,
      public_path: "/contact",
      featured_media: null,
      featured_media_id: null,
      body_html: "<p>We would love to hear from you.</p>",
      seo_title: null,
      seo_description: null,
      created_at: now,
      updated_at: now,
    },
    {
      id: 3,
      title: "About us",
      slug: "about-us",
      system_key: null,
      status: "published",
      state: "published",
      publish_at: now,
      public_path: "/p/about-us",
      featured_media: ref(media[0]),
      featured_media_id: 1,
      body_html: "<p>Founded in 1990.</p>",
      seo_title: null,
      seo_description: null,
      created_at: now,
      updated_at: now,
    },
  ];
  const news: CmsNews[] = [
    {
      id: 1,
      title: "Admissions open",
      slug: "admissions-open",
      summary: "Apply before the end of the month.",
      status: "published",
      state: "published",
      publish_at: now,
      expires_at: null,
      image: ref(media[0]),
      image_media_id: 1,
      body_html: "<p>Admissions for next year are open.</p>",
      public_path: "/news/admissions-open",
      created_at: now,
      updated_at: now,
    },
  ];
  const events: CmsEvent[] = [
    {
      id: 1,
      title: "Sports day",
      slug: "sports-day",
      summary: null,
      venue: "Main ground",
      start_date: daysFromToday(10),
      end_date: daysFromToday(10),
      status: "published",
      state: "published",
      publish_at: now,
      image: ref(media[1]),
      image_media_id: 2,
      body_html: "<p>Everyone is welcome.</p>",
      public_path: "/events/sports-day",
      created_at: now,
      updated_at: now,
    },
  ];
  const albums: CmsAlbum[] = [
    {
      id: 1,
      title: "Science fair",
      slug: "science-fair",
      description: null,
      status: "published",
      state: "published",
      publish_at: now,
      cover: ref(media[2]),
      cover_media_id: null,
      image_count: 1,
      images: [
        { id: 1, media_id: 3, media: ref(media[2]) as CmsMediaRef, caption: null, sort_order: 0 },
      ],
      public_path: "/gallery/science-fair",
      created_at: now,
      updated_at: now,
    },
  ];
  const banners: CmsBanner[] = [
    {
      id: 1,
      title: "Welcome",
      caption: "Admissions are open",
      media_id: 1,
      media: ref(media[0]) as CmsMediaRef,
      link_url: "/apply",
      link_label: "Apply",
      sort_order: 0,
      is_active: true,
      starts_on: null,
      ends_on: null,
      state: "active",
      created_at: now,
      updated_at: now,
    },
  ];
  const menus: Record<CmsMenuLocation, CmsMenuItem[]> = {
    header: [
      {
        id: 1,
        location: "header",
        parent_id: null,
        label: "About",
        link_type: "page",
        page_id: 3,
        page_title: "About us",
        url: null,
        open_in_new_tab: false,
        is_active: true,
        sort_order: 0,
        href: "/p/about-us",
        children: [],
      },
      {
        id: 2,
        location: "header",
        parent_id: null,
        label: "News",
        link_type: "news",
        page_id: null,
        page_title: null,
        url: null,
        open_in_new_tab: false,
        is_active: true,
        sort_order: 1,
        href: "/news",
        children: [],
      },
    ],
    footer: [],
  };
  const settings: CmsSettings = {
    is_enabled: false,
    module_enabled: true,
    site_live: false,
    primary_color: "#1d4ed8",
    accent_color: "#f59e0b",
    favicon_media_id: null,
    favicon: null,
    contact_email: null,
    contact_phone: null,
    contact_address: null,
    footer_text: null,
    map_embed_url: null,
    seo_description: null,
    show_apply_link: true,
    social_links: {},
    home_sections: { banners: true, intro: true, news: true, events: true, gallery: true },
    school_name: "Green Valley School",
    school_logo_url: null,
    updated_at: now,
  };
  const messages: CmsContactMessage[] = [
    {
      id: 1,
      name: "Jamie Doe",
      email: "jamie@example.com",
      phone: null,
      subject: "School visit",
      message: "Can we visit the school next week?",
      status: "new",
      ip_address: "203.0.113.10",
      notified_at: now,
      created_at: now,
      updated_at: now,
    },
  ];
  return { media, pages, news, events, albums, banners, menus, settings, messages };
});

function findMedia(id: unknown) {
  return cms().media.find((m) => m.id === Number(id));
}

function pageHref(page: CmsPage | undefined) {
  if (!page || page.state !== "published") return null;
  return page.public_path;
}

function resolveHref(item: CmsMenuItem): string | null {
  switch (item.link_type) {
    case "page":
      return pageHref(cms().pages.find((p) => p.id === item.page_id));
    case "url":
      return item.url;
    case "news":
      return "/news";
    case "events":
      return "/events";
    case "gallery":
      return "/gallery";
  }
}

function menuResponse(location: CmsMenuLocation) {
  return json({ location, max_depth: 2, items: cms().menus[location] });
}

function allItems(location: CmsMenuLocation) {
  return cms().menus[location].flatMap((i) => [i, ...i.children]);
}

function stateFilter<T extends { state: CmsContentState }>(row: T, params: URLSearchParams) {
  const wanted = params.get("state");
  return !wanted || row.state === wanted;
}

const BASE = `${API}/cms`;

function contentCrud<
  T extends {
    id: number;
    title: string;
    slug: string;
    status: string;
    publish_at: string | null;
    state: CmsContentState;
    public_path: string;
    updated_at: string;
  },
>(
  path: string,
  perm: string,
  rows: () => T[],
  pathFor: (slug: string) => string,
  build: (input: Record<string, unknown>, existing?: T) => T,
) {
  return [
    http.get(
      `${BASE}/${path}`,
      route(`${perm}:view`, ({ url }) =>
        paginate(rows(), url, {
          searchFields: ["title", "slug"] as (keyof T)[],
          sortable: ["title", "publish_at", "updated_at"] as (keyof T)[],
          filter: stateFilter,
        }),
      ),
    ),
    http.get(
      `${BASE}/${path}/:id`,
      route(`${perm}:view`, ({ params }) => {
        const row = rows().find((r) => r.id === idParam(params));
        return row ? json(row) : notFound();
      }),
    ),
    http.post(
      `${BASE}/${path}`,
      route(`${perm}:add`, async ({ request }) => {
        const input = await body(request);
        const slug = (input.slug as string | null) || slugify(String(input.title ?? ""));
        if (rows().some((r) => r.slug === slug)) {
          return apiError(409, "slug_taken", "This slug is already used", { field: "slug" });
        }
        const row = build({ ...input, slug, id: newId() });
        row.public_path = pathFor(row.slug);
        rows().push(row);
        return json(row, 201);
      }),
    ),
    http.patch(
      `${BASE}/${path}/:id`,
      route(`${perm}:edit`, async ({ request, params }) => {
        const list = rows();
        const index = list.findIndex((r) => r.id === idParam(params));
        const current = list[index];
        if (!current) return notFound();
        const input = await body(request);
        const next = build({ ...current, ...input, slug: input.slug ?? current.slug }, current);
        list[index] = next;
        return json(next);
      }),
    ),
    http.delete(
      `${BASE}/${path}/:id`,
      route(`${perm}:delete`, ({ params }) => {
        const list = rows();
        const index = list.findIndex((r) => r.id === idParam(params));
        const row = list[index];
        if (!row) return notFound();
        if ((row as { system_key?: string | null }).system_key) {
          return apiError(409, "system_page", "System pages cannot be deleted");
        }
        list.splice(index, 1);
        return noContent();
      }),
    ),
  ];
}

function publishable(input: Record<string, unknown>) {
  const status = (input.status as string) ?? "draft";
  const publishAt =
    (input.publish_at as string | null) ?? (status === "published" ? isoNow() : null);
  return { status, publish_at: publishAt, updated_at: isoNow() };
}

export const cmsHandlers = [
  /* ------------------------------ settings + inbox ------------------------------ */
  http.get(
    `${BASE}/settings`,
    route("front_cms_setting:view", () => json(cms().settings)),
  ),
  http.put(
    `${BASE}/settings`,
    route("front_cms_setting:edit", async ({ request }) => {
      const input = await body<Partial<CmsSettings>>(request);
      const s = cms();
      s.settings = {
        ...s.settings,
        ...input,
        favicon: ref(findMedia(input.favicon_media_id ?? s.settings.favicon_media_id)),
        updated_at: isoNow(),
      };
      s.settings.site_live = s.settings.is_enabled && s.settings.module_enabled;
      return json(s.settings);
    }),
  ),
  http.get(
    `${BASE}/contact-messages`,
    route("front_cms_setting:view", ({ url }) =>
      paginate(cms().messages, url, {
        searchFields: ["name", "email", "subject"],
        sortable: ["created_at", "name", "status"],
        filter: (row, params) => !params.get("status") || row.status === params.get("status"),
      }),
    ),
  ),
  http.patch(
    `${BASE}/contact-messages/:id`,
    route("front_cms_setting:edit", async ({ request, params }) => {
      const row = cms().messages.find((m) => m.id === idParam(params));
      if (!row) return notFound();
      const input = await body<{ status: CmsContactMessage["status"] }>(request);
      row.status = input.status;
      return json(row);
    }),
  ),
  http.delete(
    `${BASE}/contact-messages/:id`,
    route("front_cms_setting:edit", ({ params }) => {
      const s = cms();
      s.messages = s.messages.filter((m) => m.id !== idParam(params));
      return noContent();
    }),
  ),

  /* ------------------------------------ content ------------------------------------ */
  ...contentCrud<CmsPage>(
    "pages",
    "cms_page",
    () => cms().pages,
    (slug) => `/p/${slug}`,
    (input, existing) => {
      const pub = publishable(input);
      const featured = findMedia(input.featured_media_id);
      return {
        ...(existing ?? { system_key: null, created_at: isoNow() }),
        ...(input as Partial<CmsPage>),
        ...pub,
        id: Number(input.id),
        featured_media: ref(featured),
        featured_media_id: featured?.id ?? null,
        state: state(pub.status, pub.publish_at),
        public_path: existing?.public_path ?? `/p/${String(input.slug)}`,
      } as CmsPage;
    },
  ),
  ...contentCrud<CmsNews>(
    "news",
    "cms_news",
    () => cms().news,
    (slug) => `/news/${slug}`,
    (input, existing) => {
      const pub = publishable(input);
      const image = findMedia(input.image_media_id);
      const expires = (input.expires_at as string | null) ?? null;
      return {
        ...(existing ?? { created_at: isoNow() }),
        ...(input as Partial<CmsNews>),
        ...pub,
        id: Number(input.id),
        image: ref(image),
        image_media_id: image?.id ?? null,
        expires_at: expires,
        state: state(pub.status, pub.publish_at, expires),
        public_path: `/news/${String(input.slug)}`,
      } as CmsNews;
    },
  ),
  ...contentCrud<CmsEvent>(
    "events",
    "cms_event",
    () => cms().events,
    (slug) => `/events/${slug}`,
    (input, existing) => {
      const pub = publishable(input);
      const image = findMedia(input.image_media_id);
      return {
        ...(existing ?? { created_at: isoNow() }),
        ...(input as Partial<CmsEvent>),
        ...pub,
        id: Number(input.id),
        image: ref(image),
        image_media_id: image?.id ?? null,
        state: state(pub.status, pub.publish_at),
        public_path: `/events/${String(input.slug)}`,
      } as CmsEvent;
    },
  ),
  ...contentCrud<CmsAlbum>(
    "gallery",
    "cms_gallery",
    () => cms().albums,
    (slug) => `/gallery/${slug}`,
    (input, existing) => {
      const pub = publishable(input);
      const cover = findMedia(input.cover_media_id);
      const images = existing?.images ?? [];
      return {
        ...(existing ?? { created_at: isoNow() }),
        ...(input as Partial<CmsAlbum>),
        ...pub,
        id: Number(input.id),
        images,
        image_count: images.length,
        cover_media_id: cover?.id ?? null,
        cover: ref(cover) ?? images[0]?.media ?? null,
        state: state(pub.status, pub.publish_at),
        public_path: `/gallery/${String(input.slug)}`,
      } as CmsAlbum;
    },
  ),
  http.post(
    `${BASE}/gallery/:id/images`,
    route("cms_gallery:edit", async ({ request, params }) => {
      const album = cms().albums.find((a) => a.id === idParam(params));
      if (!album) return notFound();
      const input = await body<{ media_ids: number[] }>(request);
      for (const mediaId of input.media_ids) {
        const media = findMedia(mediaId);
        if (!media || album.images.some((i) => i.media_id === mediaId)) continue;
        album.images.push({
          id: newId(),
          media_id: mediaId,
          media: ref(media) as CmsMediaRef,
          caption: null,
          sort_order: album.images.length,
        });
      }
      album.image_count = album.images.length;
      album.cover ??= album.images[0]?.media ?? null;
      return json(album);
    }),
  ),
  http.put(
    `${BASE}/gallery/:id/images/order`,
    route("cms_gallery:edit", async ({ request, params }) => {
      const album = cms().albums.find((a) => a.id === idParam(params));
      if (!album) return notFound();
      const { ids } = await body<{ ids: number[] }>(request);
      album.images = ids.flatMap((id, i) => {
        const image = album.images.find((img) => img.id === id);
        return image ? [{ ...image, sort_order: i }] : [];
      });
      return json(album);
    }),
  ),
  http.patch(
    `${BASE}/gallery/:id/images/:imageId`,
    route("cms_gallery:edit", async ({ request, params }) => {
      const album = cms().albums.find((a) => a.id === idParam(params));
      const image = album?.images.find((i) => i.id === idParam(params, "imageId"));
      if (!album || !image) return notFound();
      image.caption = (await body<{ caption: string | null }>(request)).caption;
      return json(album);
    }),
  ),
  http.delete(
    `${BASE}/gallery/:id/images/:imageId`,
    route("cms_gallery:edit", ({ params }) => {
      const album = cms().albums.find((a) => a.id === idParam(params));
      if (!album) return notFound();
      album.images = album.images.filter((i) => i.id !== idParam(params, "imageId"));
      album.image_count = album.images.length;
      return json(album);
    }),
  ),

  /* ------------------------------------ banners ------------------------------------ */
  http.get(
    `${BASE}/banners`,
    route("cms_banner:view", ({ url }) =>
      paginate(
        [...cms().banners].sort((a, b) => a.sort_order - b.sort_order),
        url,
        {},
      ),
    ),
  ),
  http.post(
    `${BASE}/banners`,
    route("cms_banner:add", async ({ request }) => {
      const input = await body<Partial<CmsBanner>>(request);
      const media = findMedia(input.media_id);
      if (!media) return apiError(422, "invalid_media", "Choose an image from the media library");
      const banner: CmsBanner = {
        title: null,
        caption: null,
        link_url: null,
        link_label: null,
        is_active: true,
        starts_on: null,
        ends_on: null,
        ...input,
        id: newId(),
        media_id: media.id,
        media: ref(media) as CmsMediaRef,
        sort_order: cms().banners.length,
        state: input.is_active === false ? "inactive" : "active",
        created_at: isoNow(),
        updated_at: isoNow(),
      };
      cms().banners.push(banner);
      return json(banner, 201);
    }),
  ),
  http.put(
    `${BASE}/banners/order`,
    route("cms_banner:add", async ({ request }) => {
      const { ids } = await body<{ ids: number[] }>(request);
      for (const banner of cms().banners) banner.sort_order = ids.indexOf(banner.id);
      const items = [...cms().banners].sort((a, b) => a.sort_order - b.sort_order);
      return json({ items, total: items.length, page: 1, size: items.length, pages: 1 });
    }),
  ),
  http.patch(
    `${BASE}/banners/:id`,
    route("cms_banner:add", async ({ request, params }) => {
      const banner = cms().banners.find((b) => b.id === idParam(params));
      if (!banner) return notFound();
      Object.assign(banner, await body(request));
      const media = findMedia(banner.media_id);
      if (media) banner.media = ref(media) as CmsMediaRef;
      banner.state = banner.is_active ? "active" : "inactive";
      return json(banner);
    }),
  ),
  http.delete(
    `${BASE}/banners/:id`,
    route("cms_banner:delete", ({ params }) => {
      const s = cms();
      s.banners = s.banners.filter((b) => b.id !== idParam(params));
      return noContent();
    }),
  ),

  /* ------------------------------------ media ------------------------------------ */
  http.get(
    `${BASE}/media`,
    route("cms_media:view", ({ url }) =>
      paginate(cms().media, url, {
        searchFields: ["title", "original_name"],
        sortable: ["created_at", "title", "size_bytes"],
        filter: (row, params) => !params.get("kind") || row.kind === params.get("kind"),
      }),
    ),
  ),
  http.post(
    `${BASE}/media`,
    route("cms_media:add", async ({ request }) => {
      const form = await request.formData();
      const file = form.get("file");
      const name = file instanceof File ? file.name : "upload.png";
      const row: CmsMedia = {
        ...mediaRow(newId(), String(form.get("title") ?? name.replace(/\.[^.]+$/, ""))),
        kind: form.get("kind") === "document" ? "document" : "image",
        original_name: name,
      };
      cms().media.unshift(row);
      return json(row, 201);
    }),
  ),
  http.get(
    `${BASE}/media/:id/usage`,
    route("cms_media:view", ({ params }) => {
      const id = idParam(params);
      const s = cms();
      const usages = [
        ...s.pages
          .filter((p) => p.featured_media_id === id)
          .map((p) => ({ entity: "page", id: p.id, title: p.title })),
        ...s.news
          .filter((n) => n.image_media_id === id)
          .map((n) => ({ entity: "news", id: n.id, title: n.title })),
        ...s.banners
          .filter((b) => b.media_id === id)
          .map((b) => ({ entity: "banner", id: b.id, title: b.title ?? `#${b.id}` })),
      ];
      return json({ media_id: id, usages });
    }),
  ),
  http.get(
    `${BASE}/media/:id`,
    route("cms_media:view", ({ params }) => {
      const row = findMedia(idParam(params));
      return row ? json(row) : notFound();
    }),
  ),
  http.patch(
    `${BASE}/media/:id`,
    route("cms_media:add", async ({ request, params }) => {
      const row = findMedia(idParam(params));
      if (!row) return notFound();
      row.title = (await body<{ title: string | null }>(request)).title;
      return json(row);
    }),
  ),
  http.delete(
    `${BASE}/media/:id`,
    route("cms_media:delete", ({ params }) => {
      const id = idParam(params);
      const s = cms();
      const used =
        s.pages.some((p) => p.featured_media_id === id) || s.banners.some((b) => b.media_id === id);
      if (used) {
        return apiError(409, "in_use", "This media item is still in use", {
          usages: s.banners
            .filter((b) => b.media_id === id)
            .map((b) => ({ entity: "banner", id: b.id, title: b.title ?? `#${b.id}` })),
        });
      }
      s.media = s.media.filter((m) => m.id !== id);
      return noContent();
    }),
  ),

  /* ------------------------------------ menus ------------------------------------ */
  http.get(
    `${BASE}/menus/link-options`,
    route("cms_menu:view", () =>
      json({
        pages: cms().pages.map((p) => ({
          id: p.id,
          title: p.title,
          slug: p.slug,
          system_key: p.system_key,
          state: p.state,
        })),
      }),
    ),
  ),
  http.get(
    `${BASE}/menus/:location`,
    route("cms_menu:view", ({ params }) => menuResponse(params.location as CmsMenuLocation)),
  ),
  http.post(
    `${BASE}/menus/:location/items`,
    route("cms_menu:add", async ({ request, params }) => {
      const location = params.location as CmsMenuLocation;
      const input = await body<Partial<CmsMenuItem>>(request);
      const page = cms().pages.find((p) => p.id === input.page_id);
      const item: CmsMenuItem = {
        id: newId(),
        location,
        parent_id: input.parent_id ?? null,
        label: String(input.label ?? ""),
        link_type: input.link_type ?? "news",
        page_id: input.page_id ?? null,
        page_title: page?.title ?? null,
        url: input.url ?? null,
        open_in_new_tab: Boolean(input.open_in_new_tab),
        is_active: input.is_active ?? true,
        sort_order: 0,
        href: null,
        children: [],
      };
      item.href = resolveHref(item);
      const parent = cms().menus[location].find((i) => i.id === item.parent_id);
      if (parent) parent.children.push(item);
      else cms().menus[location].push(item);
      return menuResponse(location);
    }),
  ),
  http.put(
    `${BASE}/menus/:location/order`,
    route("cms_menu:edit", async ({ request, params }) => {
      const location = params.location as CmsMenuLocation;
      const { items } = await body<{ items: { id: number; parent_id: number | null }[] }>(request);
      const byId = new Map(allItems(location).map((i) => [i.id, i]));
      const roots: CmsMenuItem[] = [];
      for (const entry of items) {
        const item = byId.get(entry.id);
        if (!item) continue;
        const copy = { ...item, parent_id: entry.parent_id, children: [] as CmsMenuItem[] };
        byId.set(entry.id, copy);
        if (entry.parent_id === null) roots.push(copy);
        else byId.get(entry.parent_id)?.children.push(copy);
      }
      cms().menus[location] = roots;
      return menuResponse(location);
    }),
  ),
  http.patch(
    `${API}/cms/menu-items/:id`,
    route("cms_menu:edit", async ({ request, params }) => {
      for (const location of ["header", "footer"] as const) {
        const item = allItems(location).find((i) => i.id === idParam(params));
        if (!item) continue;
        Object.assign(item, await body(request));
        item.page_title = cms().pages.find((p) => p.id === item.page_id)?.title ?? null;
        item.href = resolveHref(item);
        return menuResponse(location);
      }
      return notFound();
    }),
  ),
  http.delete(
    `${API}/cms/menu-items/:id`,
    route("cms_menu:delete", ({ params }) => {
      const id = idParam(params);
      for (const location of ["header", "footer"] as const) {
        const item = allItems(location).find((i) => i.id === id);
        if (!item) continue;
        if (item.children.length > 0) {
          return apiError(
            409,
            "has_children",
            "This item has sub-items. Move or delete them first.",
          );
        }
        cms().menus[location] = cms()
          .menus[location].filter((i) => i.id !== id)
          .map((i) => ({ ...i, children: i.children.filter((c) => c.id !== id) }));
        return menuResponse(location);
      }
      return notFound();
    }),
  ),

  /* ------------------------------ public contact form ------------------------------ */
  http.post(`${API}/public/cms/contact`, async ({ request }) => {
    const input = await body<Record<string, string | null>>(request);
    if (!input.name || !input.email || !input.subject || !input.message) {
      return apiError(422, "validation_error", "Request validation failed", [
        { loc: ["body", "name"], msg: "Field required", type: "missing" },
      ]);
    }
    if (!input.website) {
      cms().messages.unshift({
        id: newId(),
        name: input.name,
        email: input.email,
        phone: input.phone ?? null,
        subject: input.subject,
        message: input.message,
        status: "new",
        ip_address: "127.0.0.1",
        notified_at: null,
        created_at: isoNow(),
        updated_at: isoNow(),
      });
    }
    return json({ message: "Thank you, your message has been sent." }, 202);
  }),
];
