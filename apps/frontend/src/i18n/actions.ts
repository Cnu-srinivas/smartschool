"use server";

import { cookies } from "next/headers";

import { LOCALE_COOKIE, isLocaleCode } from "./config";

/** Stores the UI language. Any well-formed code is accepted here; the message loader falls
 * back to the school default when the language is not enabled. */
export async function setLocaleAction(locale: string): Promise<void> {
  if (!isLocaleCode(locale)) return;
  const store = await cookies();
  store.set(LOCALE_COOKIE, locale, { path: "/", maxAge: 60 * 60 * 24 * 365, sameSite: "lax" });
}
