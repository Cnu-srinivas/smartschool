/**
 * Server-side fetchers for the public website (`/api/v1/public/cms/...`), used by the
 * `(site)` server components. Responses are cached by Next.js for `REVALIDATE_SECONDS`
 * (the API also sends `Cache-Control: public, max-age=60`).
 *
 * The API base is `API_INTERNAL_URL` when set (server-only, e.g. `http://backend:8000/api/v1`
 * inside Docker) and `NEXT_PUBLIC_API_URL` otherwise.
 */
import { env } from "@/lib/env";
import type { Page } from "@/lib/api-types";

import type {
  PublicCmsAlbum,
  PublicCmsAlbumCard,
  PublicCmsEvent,
  PublicCmsEventCard,
  PublicCmsHome,
  PublicCmsNews,
  PublicCmsNewsCard,
  PublicCmsPage,
  PublicCmsSite,
  PublicCmsSitemap,
} from "./schemas";

export const REVALIDATE_SECONDS = 60;
export const PUBLIC_PAGE_SIZE = 12;

export class PublicApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "PublicApiError";
  }
}

function apiBase(): string {
  const internal = process.env.API_INTERNAL_URL?.trim();
  return (internal || env.NEXT_PUBLIC_API_URL).replace(/\/+$/, "");
}

type Query = Record<string, string | number | undefined>;

function buildPath(path: string, query?: Query): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value !== undefined && value !== "") params.set(key, String(value));
  }
  const qs = params.toString();
  return `${apiBase()}/public/cms${path}${qs ? `?${qs}` : ""}`;
}

/** GET a public endpoint; `null` for 404 (unknown slug or site disabled). */
async function getPublic<T>(path: string, query?: Query): Promise<T | null> {
  const response = await fetch(buildPath(path, query), {
    headers: { Accept: "application/json" },
    next: { revalidate: REVALIDATE_SECONDS, tags: ["cms-public"] },
  });
  if (response.status === 404) return null;
  if (!response.ok)
    throw new PublicApiError(response.status, `Public API error ${response.status}`);
  return (await response.json()) as T;
}

/** Site configuration, or `null` when the API cannot be reached (treated as "site off"). */
export async function fetchSite(): Promise<PublicCmsSite | null> {
  try {
    return await getPublic<PublicCmsSite>("/site");
  } catch {
    return null;
  }
}

export const fetchHome = () => getPublic<PublicCmsHome>("/home");

export function fetchPage(slug: string) {
  return isSlug(slug) ? getPublic<PublicCmsPage>(`/pages/${slug}`) : Promise.resolve(null);
}

export const fetchNewsList = (page: number) =>
  getPublic<Page<PublicCmsNewsCard>>("/news", { page, size: PUBLIC_PAGE_SIZE });

export function fetchNews(slug: string) {
  return isSlug(slug) ? getPublic<PublicCmsNews>(`/news/${slug}`) : Promise.resolve(null);
}

export type EventsWhen = "upcoming" | "past";

export const fetchEvents = (when: EventsWhen, page: number) =>
  getPublic<Page<PublicCmsEventCard>>("/events", { when, page, size: PUBLIC_PAGE_SIZE });

export function fetchEvent(slug: string) {
  return isSlug(slug) ? getPublic<PublicCmsEvent>(`/events/${slug}`) : Promise.resolve(null);
}

export const fetchAlbums = (page: number) =>
  getPublic<Page<PublicCmsAlbumCard>>("/gallery", { page, size: PUBLIC_PAGE_SIZE });

export function fetchAlbum(slug: string) {
  return isSlug(slug) ? getPublic<PublicCmsAlbum>(`/gallery/${slug}`) : Promise.resolve(null);
}

export async function fetchSitemap(): Promise<PublicCmsSitemap | null> {
  try {
    return await getPublic<PublicCmsSitemap>("/sitemap");
  } catch {
    return null;
  }
}

/** Slugs are validated before they reach the API (no path tricks). */
export function isSlug(value: string): boolean {
  return /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(value) && value.length <= 120;
}

/** `?page=` from the search params (1 when missing or invalid). */
export function pageParam(value: string | string[] | undefined): number {
  const raw = Array.isArray(value) ? value[0] : value;
  const page = Number(raw);
  return Number.isInteger(page) && page >= 1 && page <= 10_000 ? page : 1;
}
