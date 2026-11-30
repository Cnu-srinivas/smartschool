import { z } from "zod";

import type { ListParams } from "@/lib/api-types";

/* Mirrors apps/backend/app/modules/cms/schemas.py (admin) and the public website API. */

export type CmsPublishStatus = "draft" | "published";
export type CmsContentState = "draft" | "scheduled" | "published" | "expired";
export type CmsMediaKind = "image" | "document";
export type CmsMenuLocation = "header" | "footer";
export type CmsLinkType = "page" | "news" | "events" | "gallery" | "url";
export type CmsSystemPage = "home" | "contact";
export type CmsContactStatus = "new" | "read" | "archived";
export type CmsBannerState = "active" | "scheduled" | "ended" | "inactive";

export const CONTENT_STATES: readonly CmsContentState[] = [
  "draft",
  "scheduled",
  "published",
  "expired",
];
export const LINK_TYPES: readonly CmsLinkType[] = ["page", "news", "events", "gallery", "url"];
export const MENU_LOCATIONS: readonly CmsMenuLocation[] = ["header", "footer"];
export const SOCIAL_NETWORKS = [
  "facebook",
  "x",
  "instagram",
  "youtube",
  "linkedin",
  "whatsapp",
  "tiktok",
] as const;
export type SocialNetwork = (typeof SOCIAL_NETWORKS)[number];
export const HOME_SECTIONS = ["banners", "intro", "news", "events", "gallery"] as const;
export type HomeSectionKey = (typeof HOME_SECTIONS)[number];
export type CmsHomeSections = Record<HomeSectionKey, boolean>;

/* ------------------------------------ Media ------------------------------------ */

export interface CmsMediaRef {
  id: number;
  kind: CmsMediaKind;
  title: string | null;
  url: string;
}

export interface CmsMedia {
  id: number;
  file_id: number;
  kind: CmsMediaKind;
  title: string | null;
  url: string;
  original_name: string;
  content_type: string;
  size_bytes: number;
  created_at: string;
  updated_at: string;
}

export interface CmsMediaListParams extends ListParams {
  kind?: CmsMediaKind;
}

export interface CmsMediaUsage {
  entity: "page" | "news" | "event" | "album" | "album_image" | "banner" | "settings";
  id: number;
  title: string;
}

export interface CmsMediaUsageList {
  media_id: number;
  usages: CmsMediaUsage[];
}

/* ------------------------------------ Content ------------------------------------ */

/** Sortable: pages title, slug, publish_at, created_at, updated_at. */
export interface CmsContentListParams extends ListParams {
  state?: CmsContentState;
}

interface Publishable {
  id: number;
  title: string;
  slug: string;
  status: CmsPublishStatus;
  state: CmsContentState;
  publish_at: string | null;
  public_path: string;
  created_at: string;
  updated_at: string;
}

export interface CmsPageListItem extends Publishable {
  system_key: CmsSystemPage | null;
  featured_media: CmsMediaRef | null;
}

export interface CmsPage extends CmsPageListItem {
  body_html: string;
  seo_title: string | null;
  seo_description: string | null;
  featured_media_id: number | null;
}

export interface CmsNewsListItem extends Publishable {
  summary: string | null;
  expires_at: string | null;
  image: CmsMediaRef | null;
}

export interface CmsNews extends CmsNewsListItem {
  body_html: string;
  image_media_id: number | null;
}

export interface CmsEventListItem extends Publishable {
  summary: string | null;
  venue: string | null;
  start_date: string;
  end_date: string;
  image: CmsMediaRef | null;
}

export interface CmsEvent extends CmsEventListItem {
  body_html: string;
  image_media_id: number | null;
}

export interface CmsAlbumListItem extends Publishable {
  description: string | null;
  cover: CmsMediaRef | null;
  image_count: number;
}

export interface CmsAlbumImage {
  id: number;
  media_id: number;
  media: CmsMediaRef;
  caption: string | null;
  sort_order: number;
}

export interface CmsAlbum extends CmsAlbumListItem {
  cover_media_id: number | null;
  images: CmsAlbumImage[];
}

export interface CmsBanner {
  id: number;
  title: string | null;
  caption: string | null;
  media_id: number;
  media: CmsMediaRef;
  link_url: string | null;
  link_label: string | null;
  sort_order: number;
  is_active: boolean;
  starts_on: string | null;
  ends_on: string | null;
  state: CmsBannerState;
  created_at: string;
  updated_at: string;
}

/* ------------------------------------ Menus ------------------------------------ */

export interface CmsMenuItem {
  id: number;
  location: CmsMenuLocation;
  parent_id: number | null;
  label: string;
  link_type: CmsLinkType;
  page_id: number | null;
  page_title: string | null;
  url: string | null;
  open_in_new_tab: boolean;
  is_active: boolean;
  sort_order: number;
  /** Public link; null when the target page is missing or not published. */
  href: string | null;
  children: CmsMenuItem[];
}

export interface CmsMenu {
  location: CmsMenuLocation;
  max_depth: number;
  items: CmsMenuItem[];
}

export interface CmsMenuOrderEntry {
  id: number;
  parent_id: number | null;
}

export interface CmsPageOption {
  id: number;
  title: string;
  slug: string;
  system_key: CmsSystemPage | null;
  state: CmsContentState;
}

export interface CmsLinkOptions {
  pages: CmsPageOption[];
}

/* ------------------------------------ Settings ------------------------------------ */

export interface CmsSettings {
  is_enabled: boolean;
  module_enabled: boolean;
  site_live: boolean;
  primary_color: string;
  accent_color: string;
  favicon_media_id: number | null;
  favicon: CmsMediaRef | null;
  contact_email: string | null;
  contact_phone: string | null;
  contact_address: string | null;
  footer_text: string | null;
  map_embed_url: string | null;
  seo_description: string | null;
  show_apply_link: boolean;
  social_links: Partial<Record<SocialNetwork, string>>;
  home_sections: CmsHomeSections;
  school_name: string;
  school_logo_url: string | null;
  updated_at: string;
}

export interface CmsContactMessage {
  id: number;
  name: string;
  email: string;
  phone: string | null;
  subject: string;
  message: string;
  status: CmsContactStatus;
  ip_address: string | null;
  notified_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface CmsContactMessageListParams extends ListParams {
  status?: CmsContactStatus;
}

/* ------------------------------------ Public website ------------------------------------ */

export interface PublicCmsMedia {
  url: string;
  title: string | null;
}

export interface PublicCmsMenuItem {
  label: string;
  href: string;
  external: boolean;
  open_in_new_tab: boolean;
  children: PublicCmsMenuItem[];
}

export interface PublicCmsSite {
  enabled: boolean;
  school_name: string;
  logo_url: string | null;
  favicon_url: string | null;
  locale: string;
  is_rtl: boolean;
  primary_color: string;
  accent_color: string;
  contact_email: string | null;
  contact_phone: string | null;
  contact_address: string | null;
  footer_text: string | null;
  map_embed_url: string | null;
  seo_description: string | null;
  show_apply_link: boolean;
  social_links: Partial<Record<SocialNetwork, string>>;
  home_sections: CmsHomeSections;
  menus: { header: PublicCmsMenuItem[]; footer: PublicCmsMenuItem[] };
}

export interface PublicCmsPage {
  title: string;
  slug: string;
  system_key: CmsSystemPage | null;
  body_html: string;
  seo_title: string | null;
  seo_description: string | null;
  image: PublicCmsMedia | null;
  published_at: string | null;
  updated_at: string;
}

export interface PublicCmsNewsCard {
  title: string;
  slug: string;
  summary: string | null;
  image: PublicCmsMedia | null;
  published_at: string | null;
}

export interface PublicCmsNews extends PublicCmsNewsCard {
  body_html: string;
  updated_at: string;
}

export interface PublicCmsEventCard {
  title: string;
  slug: string;
  summary: string | null;
  venue: string | null;
  start_date: string;
  end_date: string;
  image: PublicCmsMedia | null;
}

export interface PublicCmsEvent extends PublicCmsEventCard {
  body_html: string;
  updated_at: string;
}

export interface PublicCmsAlbumCard {
  title: string;
  slug: string;
  description: string | null;
  cover: PublicCmsMedia | null;
  image_count: number;
  published_at: string | null;
}

export interface PublicCmsAlbum extends PublicCmsAlbumCard {
  images: { url: string; title: string | null; caption: string | null }[];
  updated_at: string;
}

export interface PublicCmsBanner {
  id: number;
  title: string | null;
  caption: string | null;
  image: PublicCmsMedia;
  link_url: string | null;
  link_label: string | null;
}

export interface PublicCmsHome {
  sections: CmsHomeSections;
  page: PublicCmsPage | null;
  banners: PublicCmsBanner[];
  news: PublicCmsNewsCard[];
  events: PublicCmsEventCard[];
  gallery: PublicCmsAlbumCard[];
}

export interface PublicCmsSitemap {
  entries: { path: string; updated_at: string | null }[];
}

/* ------------------------------------ Validation ------------------------------------ */

export const SLUG_RE = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
const HEX_RE = /^#[0-9a-fA-F]{6}$/;
const BODY_MAX = 200_000;

/** Translated messages for checks the shared `validation` namespace has no key for. */
export type CmsMessage = (
  key: "invalid_slug" | "invalid_url" | "invalid_link" | "invalid_color" | "invalid_map_url",
) => string;

export function isHttpUrl(value: string): boolean {
  if (/\s|\\/.test(value)) return false;
  try {
    const url = new URL(value);
    return (url.protocol === "http:" || url.protocol === "https:") && Boolean(url.hostname);
  } catch {
    return false;
  }
}

/** An http(s) URL or a path on this site ("/apply"). */
export function isSiteLink(value: string): boolean {
  if (value.startsWith("/") && !value.startsWith("//")) return !/\s|\\/.test(value);
  return isHttpUrl(value);
}

const optionalText = (max: number) => z.string().trim().max(max, "too_long");

const slugField = (msg: CmsMessage) =>
  z
    .string()
    .trim()
    .max(120, "too_long")
    .refine((v) => v === "" || SLUG_RE.test(v), msg("invalid_slug"));

const publishFields = {
  status: z.enum(["draft", "published"]),
  /** `datetime-local` value ("" = publish when saved). */
  publish_at: z.string(),
};

export function pageFormSchema(msg: CmsMessage) {
  return z.object({
    title: z.string().trim().min(1, "required").max(200, "too_long"),
    slug: slugField(msg),
    body_html: z.string().max(BODY_MAX, "too_long"),
    seo_title: optionalText(200),
    seo_description: optionalText(300),
    featured_media_id: z.number().int().positive().nullable(),
    ...publishFields,
  });
}
export type PageFormValues = z.infer<ReturnType<typeof pageFormSchema>>;

export function newsFormSchema(msg: CmsMessage) {
  return z
    .object({
      title: z.string().trim().min(1, "required").max(200, "too_long"),
      slug: slugField(msg),
      summary: optionalText(500),
      body_html: z.string().max(BODY_MAX, "too_long"),
      image_media_id: z.number().int().positive().nullable(),
      ...publishFields,
      expires_at: z.string(),
    })
    .refine((v) => !v.expires_at || !v.publish_at || v.expires_at > v.publish_at, {
      message: "end_before_start",
      path: ["expires_at"],
    });
}
export type NewsFormValues = z.infer<ReturnType<typeof newsFormSchema>>;

export function eventFormSchema(msg: CmsMessage) {
  return z
    .object({
      title: z.string().trim().min(1, "required").max(200, "too_long"),
      slug: slugField(msg),
      summary: optionalText(500),
      body_html: z.string().max(BODY_MAX, "too_long"),
      venue: optionalText(200),
      start_date: z.string({ message: "required" }).min(1, "required"),
      end_date: z.string({ message: "required" }).min(1, "required"),
      image_media_id: z.number().int().positive().nullable(),
      ...publishFields,
    })
    .refine((v) => !v.start_date || !v.end_date || v.end_date >= v.start_date, {
      message: "end_before_start",
      path: ["end_date"],
    });
}
export type EventFormValues = z.infer<ReturnType<typeof eventFormSchema>>;

export function albumFormSchema(msg: CmsMessage) {
  return z.object({
    title: z.string().trim().min(1, "required").max(200, "too_long"),
    slug: slugField(msg),
    description: optionalText(2000),
    cover_media_id: z.number().int().positive().nullable(),
    ...publishFields,
  });
}
export type AlbumFormValues = z.infer<ReturnType<typeof albumFormSchema>>;

export function bannerFormSchema(msg: CmsMessage) {
  return z
    .object({
      media_id: z.number({ message: "required" }).int().positive("required").nullable(),
      title: optionalText(200),
      caption: optionalText(500),
      link_url: z
        .string()
        .trim()
        .max(2000, "too_long")
        .refine((v) => v === "" || isSiteLink(v), msg("invalid_link")),
      link_label: optionalText(100),
      is_active: z.boolean(),
      starts_on: z.string().nullable(),
      ends_on: z.string().nullable(),
    })
    .refine((v) => v.media_id !== null, { message: "required", path: ["media_id"] })
    .refine((v) => !v.starts_on || !v.ends_on || v.ends_on >= v.starts_on, {
      message: "end_before_start",
      path: ["ends_on"],
    });
}
export type BannerFormValues = z.infer<ReturnType<typeof bannerFormSchema>>;

export function menuItemFormSchema(msg: CmsMessage) {
  return z
    .object({
      label: z.string().trim().min(1, "required").max(100, "too_long"),
      link_type: z.enum(["page", "news", "events", "gallery", "url"]),
      page_id: z.number().int().positive().nullable(),
      url: z.string().trim().max(2000, "too_long"),
      open_in_new_tab: z.boolean(),
      is_active: z.boolean(),
      /** 0 / null = top level. */
      parent_id: z.number().int().nonnegative().nullable(),
    })
    .refine((v) => v.link_type !== "page" || v.page_id !== null, {
      message: "required",
      path: ["page_id"],
    })
    .refine((v) => v.link_type !== "url" || v.url !== "", { message: "required", path: ["url"] })
    .refine((v) => v.link_type !== "url" || v.url === "" || isHttpUrl(v.url), {
      message: msg("invalid_url"),
      path: ["url"],
    });
}
export type MenuItemFormValues = z.infer<ReturnType<typeof menuItemFormSchema>>;

export function settingsFormSchema(msg: CmsMessage) {
  const url = z
    .string()
    .trim()
    .max(2000, "too_long")
    .refine((v) => v === "" || isHttpUrl(v), msg("invalid_url"));
  return z.object({
    is_enabled: z.boolean(),
    primary_color: z.string().regex(HEX_RE, msg("invalid_color")),
    accent_color: z.string().regex(HEX_RE, msg("invalid_color")),
    favicon_media_id: z.number().int().positive().nullable(),
    contact_email: z
      .string()
      .trim()
      .max(255, "too_long")
      .refine((v) => v === "" || z.email().safeParse(v).success, "invalid_email"),
    contact_phone: optionalText(50),
    contact_address: optionalText(1000),
    footer_text: optionalText(1000),
    map_embed_url: z
      .string()
      .trim()
      .max(4000, "too_long")
      .refine(
        (v) => v === "" || v.startsWith("<iframe") || v.startsWith("https://"),
        msg("invalid_map_url"),
      ),
    seo_description: optionalText(300),
    show_apply_link: z.boolean(),
    social_links: z.object(
      Object.fromEntries(SOCIAL_NETWORKS.map((n) => [n, url])) as Record<SocialNetwork, typeof url>,
    ),
    home_sections: z.object(
      Object.fromEntries(HOME_SECTIONS.map((s) => [s, z.boolean()])) as Record<
        HomeSectionKey,
        z.ZodBoolean
      >,
    ),
  });
}
export type SettingsFormValues = z.infer<ReturnType<typeof settingsFormSchema>>;

export const contactFormSchema = z.object({
  name: z.string().trim().min(1, "required").max(120, "too_long"),
  email: z.string().trim().min(1, "required").max(255, "too_long").pipe(z.email("invalid_email")),
  phone: z
    .string()
    .trim()
    .max(30, "too_long")
    .refine((v) => /^[0-9+()\-.\s]*$/.test(v), "invalid_phone"),
  subject: z.string().trim().min(1, "required").max(200, "too_long"),
  message: z.string().trim().min(1, "required").max(5000, "too_long"),
  /** Honeypot: hidden from people; bots fill it in. */
  website: z.string(),
});
export type ContactFormValues = z.infer<typeof contactFormSchema>;

/** Optional strings: "" → null for the API. */
export function nullIfBlank(value: string): string | null {
  const trimmed = value.trim();
  return trimmed === "" ? null : trimmed;
}
