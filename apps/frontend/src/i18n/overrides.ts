/**
 * Server-side reads of System Settings -> Languages for the message loader (request.ts):
 * the enabled languages (default, RTL flags) and the translation overrides of a locale.
 *
 * - Both endpoints are public and cache-friendly; responses are kept in Next's data cache
 *   for REVALIDATE_SECONDS, so admin edits show up within a minute without a deploy.
 * - The API base is `API_INTERNAL_URL` (server-only, e.g. `http://backend:8000/api/v1` in
 *   Docker) or `NEXT_PUBLIC_API_URL`.
 * - Never blocks rendering: short timeout, and after a failure the API is not asked again for
 *   BACKOFF_MS (the bundled messages are used meanwhile). Skipped entirely in mock mode.
 */
import { env, isApiMockingEnabled } from "@/lib/env";

import type { Messages } from "./merge";

export interface LoaderLanguage {
  code: string;
  is_rtl: boolean;
  is_default: boolean;
}

export interface LoaderLanguages {
  default: string;
  items: LoaderLanguage[];
}

const REVALIDATE_SECONDS = 60;
const TIMEOUT_MS = 1500;
const BACKOFF_MS = 30_000;
let unavailableUntil = 0;

function apiBase(): string {
  return (process.env.API_INTERNAL_URL || env.NEXT_PUBLIC_API_URL).replace(/\/+$/, "");
}

async function getJson(path: string): Promise<unknown> {
  if (isApiMockingEnabled || process.env.NODE_ENV === "test" || Date.now() < unavailableUntil) {
    return null;
  }
  try {
    const response = await fetch(`${apiBase()}${path}`, {
      headers: { Accept: "application/json" },
      next: { revalidate: REVALIDATE_SECONDS, tags: ["i18n"] },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    if (response.status === 404) return null;
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return (await response.json()) as unknown;
  } catch {
    unavailableUntil = Date.now() + BACKOFF_MS;
    return null;
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** Keeps only string leaves and nested objects (defensive: the payload comes over HTTP). */
export function toMessages(value: unknown, depth = 0): Messages {
  const result: Messages = {};
  if (!isRecord(value) || depth > 8) return result;
  for (const [key, item] of Object.entries(value)) {
    if (typeof item === "string") result[key] = item;
    else if (isRecord(item)) result[key] = toMessages(item, depth + 1);
  }
  return result;
}

export async function fetchEnabledLanguages(): Promise<LoaderLanguages | null> {
  const data = await getJson("/languages/enabled");
  if (!isRecord(data) || typeof data.default !== "string" || !Array.isArray(data.items)) {
    return null;
  }
  const items = data.items
    .filter(isRecord)
    .filter((item) => typeof item.code === "string")
    .map((item) => ({
      code: String(item.code),
      is_rtl: item.is_rtl === true,
      is_default: item.is_default === true,
    }));
  return { default: data.default, items };
}

export async function fetchOverrides(locale: string): Promise<Messages | null> {
  const data = await getJson(`/languages/${encodeURIComponent(locale)}/messages`);
  return isRecord(data) ? toMessages(data.messages) : null;
}

/** Cookie locale when it is enabled, else the school default, else English. */
export function resolveLocale(
  requested: string | undefined,
  languages: LoaderLanguages | null,
  fallback: string,
): string {
  if (!languages) return requested ?? fallback;
  const enabled = new Set(languages.items.map((item) => item.code));
  if (requested && enabled.has(requested)) return requested;
  return enabled.has(languages.default) ? languages.default : fallback;
}
