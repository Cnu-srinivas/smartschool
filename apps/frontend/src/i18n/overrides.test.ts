import { describe, expect, it } from "vitest";

import { directionFor, isLocaleCode, registerLanguageDirections } from "./config";
import { resolveLocale, toMessages } from "./overrides";

const LANGUAGES = {
  default: "ar",
  items: [
    { code: "en", is_rtl: false, is_default: false },
    { code: "ar", is_rtl: true, is_default: true },
    { code: "fr", is_rtl: false, is_default: false },
  ],
};

describe("message loader helpers", () => {
  it("keeps only string leaves from the API payload", () => {
    expect(
      toMessages({ nav: { items: { users: "Members", bad: 3 } }, list: ["x"], ok: "y" }),
    ).toEqual({ nav: { items: { users: "Members" } }, ok: "y" });
    expect(toMessages(null)).toEqual({});
  });

  it("uses the cookie when enabled, else the school default", () => {
    expect(resolveLocale("fr", LANGUAGES, "en")).toBe("fr");
    expect(resolveLocale("de", LANGUAGES, "en")).toBe("ar");
    expect(resolveLocale(undefined, LANGUAGES, "en")).toBe("ar");
    expect(resolveLocale("de", { default: "de", items: [] }, "en")).toBe("en");
    expect(resolveLocale(undefined, null, "en")).toBe("en");
  });

  it("validates codes and follows the RTL flags", () => {
    expect(isLocaleCode("pt-BR")).toBe(true);
    expect(isLocaleCode("../etc")).toBe(false);
    expect(directionFor("ur")).toBe("rtl");
    expect(directionFor("fr")).toBe("ltr");
    registerLanguageDirections([{ code: "ur", is_rtl: false }]);
    expect(directionFor("ur")).toBe("ltr");
    registerLanguageDirections([]);
    expect(directionFor("ur")).toBe("rtl");
  });
});
