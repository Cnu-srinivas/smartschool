/** Locales whose messages are bundled (`src/messages/<locale>.json`). */
export const LOCALES = ["en", "ar"] as const;
export type AppLocale = (typeof LOCALES)[number];

export const DEFAULT_LOCALE: AppLocale = "en";
export const LOCALE_COOKIE = "NEXT_LOCALE";

/** Any language code the school may enable (custom languages start as English). */
export const LOCALE_CODE_RE = /^[a-z]{2,3}(-[A-Za-z]{2,4})?$/;

// Primary subtags of right-to-left scripts, used when the Languages settings are unknown.
const RTL_LANGUAGES = new Set(["ar", "he", "iw", "fa", "ur", "ps", "sd", "ug", "yi", "dv", "ckb"]);
// The RTL flag of each enabled language from System Settings -> Languages (server-side;
// filled by src/i18n/request.ts on every request, so it follows admin changes).
const rtlFlags = new Map<string, boolean>();

export function isAppLocale(value: unknown): value is AppLocale {
  return typeof value === "string" && (LOCALES as readonly string[]).includes(value);
}

export function isLocaleCode(value: unknown): value is string {
  return typeof value === "string" && LOCALE_CODE_RE.test(value);
}

export function registerLanguageDirections(
  languages: readonly { code: string; is_rtl: boolean }[],
): void {
  rtlFlags.clear();
  for (const language of languages) rtlFlags.set(language.code, language.is_rtl);
}

export function directionFor(locale: string): "ltr" | "rtl" {
  const flag = rtlFlags.get(locale);
  if (flag !== undefined) return flag ? "rtl" : "ltr";
  return RTL_LANGUAGES.has(locale.split("-")[0]?.toLowerCase() ?? "") ? "rtl" : "ltr";
}
