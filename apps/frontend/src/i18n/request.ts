import { cookies } from "next/headers";
import { getRequestConfig } from "next-intl/server";

import {
  DEFAULT_LOCALE,
  LOCALE_COOKIE,
  isAppLocale,
  isLocaleCode,
  registerLanguageDirections,
} from "./config";
import { mergeMessages, type Messages } from "./merge";
import { fetchEnabledLanguages, fetchOverrides, resolveLocale } from "./overrides";

/**
 * No locale in the URL: the locale comes from the NEXT_LOCALE cookie (set by the language
 * switcher) when that language is enabled, else the school default (System Settings ->
 * Languages). Messages = English, then the locale's bundled file (if any), then the admin's
 * translation overrides from the API, so missing keys always fall back to English.
 */
export default getRequestConfig(async () => {
  const store = await cookies();
  const cookie = store.get(LOCALE_COOKIE)?.value;
  const requested = isLocaleCode(cookie) ? cookie : undefined;
  const languages = await fetchEnabledLanguages();
  if (languages) registerLanguageDirections(languages.items);
  const fallback = requested && isAppLocale(requested) ? requested : DEFAULT_LOCALE;
  const locale = languages ? resolveLocale(requested, languages, DEFAULT_LOCALE) : fallback;

  const base = (await import("../messages/en.json")).default as Messages;
  let messages =
    isAppLocale(locale) && locale !== DEFAULT_LOCALE
      ? mergeMessages(base, (await import(`../messages/${locale}.json`)).default as Messages)
      : base;
  if (languages) {
    const overrides = await fetchOverrides(locale);
    if (overrides) messages = mergeMessages(messages, overrides);
  }

  return { locale, messages, timeZone: "UTC" };
});
