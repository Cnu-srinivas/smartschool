/**
 * Helpers for the translation editor (System Settings -> Languages).
 *
 * The UI strings are the bundled next-intl messages (`src/messages/<locale>.json`); admins
 * override single keys, which the server stores and `src/i18n/request.ts` merges over the
 * bundle. A broken ICU message would break the page that renders it, so overrides are checked
 * here (and again on the server) before they are saved.
 */
import type { Messages } from "@/i18n/merge";

/** `{ a: { b: "x" } }` -> `{ "a.b": "x" }` (string leaves only). */
export function flattenMessages(messages: Messages, prefix = ""): Record<string, string> {
  const flat: Record<string, string> = {};
  for (const [key, value] of Object.entries(messages)) {
    const path = prefix ? `${prefix}.${key}` : key;
    if (typeof value === "string") flat[path] = value;
    else Object.assign(flat, flattenMessages(value, path));
  }
  return flat;
}

/** Same rule as the backend (`check_icu_braces`): `{`/`}` balanced outside ICU quotes. */
export function bracesBalanced(value: string): boolean {
  let depth = 0;
  let quoted = false;
  for (let i = 0; i < value.length; i += 1) {
    const char = value[i];
    if (char === "'") {
      const next = value[i + 1] ?? "";
      if (quoted || next === "{" || next === "}") quoted = !quoted;
      continue;
    }
    if (quoted) continue;
    if (char === "{") depth += 1;
    else if (char === "}") {
      depth -= 1;
      if (depth < 0) return false;
    }
  }
  return depth === 0;
}

const ARGUMENT_RE = /\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*[,}]/g;

/** Argument names used in an ICU message (`{name}`, `{count, plural, ...}`). */
export function icuArguments(message: string): Set<string> {
  const names = new Set<string>();
  for (const match of message.matchAll(ARGUMENT_RE)) names.add(match[1] ?? "");
  names.delete("");
  return names;
}

export type OverrideProblem = "empty" | "braces" | "unknown_arguments";

/** Why an override cannot be saved (null = fine). Unknown arguments would render empty. */
export function overrideProblem(
  source: string,
  value: string,
): { problem: OverrideProblem; names?: string[] } | null {
  if (!value.trim()) return { problem: "empty" };
  if (!bracesBalanced(value)) return { problem: "braces" };
  const allowed = icuArguments(source);
  const unknown = [...icuArguments(value)].filter((name) => !allowed.has(name));
  return unknown.length > 0 ? { problem: "unknown_arguments", names: unknown } : null;
}

/** The bundled messages of a locale, when the frontend ships them. */
export async function loadBundledMessages(locale: string): Promise<Messages | null> {
  if (locale === "en") return (await import("@/messages/en.json")).default as Messages;
  if (locale === "ar") return (await import("@/messages/ar.json")).default as Messages;
  return null;
}
