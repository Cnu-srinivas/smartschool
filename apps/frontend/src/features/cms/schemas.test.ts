import { describe, expect, it } from "vitest";

import {
  bannerFormSchema,
  contactFormSchema,
  eventFormSchema,
  isHttpUrl,
  isSiteLink,
  menuItemFormSchema,
  newsFormSchema,
  pageFormSchema,
  settingsFormSchema,
  type CmsMessage,
} from "./schemas";

const msg: CmsMessage = (key) => key;

const page = {
  title: "About",
  slug: "",
  body_html: "",
  seo_title: "",
  seo_description: "",
  featured_media_id: null,
  status: "draft" as const,
  publish_at: "",
};

function firstError(result: {
  success: boolean;
  error?: { issues: { message: string; path: PropertyKey[] }[] };
}) {
  return result.error?.issues[0];
}

describe("CMS form schemas", () => {
  it("validates slugs", () => {
    expect(pageFormSchema(msg).safeParse(page).success).toBe(true);
    expect(pageFormSchema(msg).safeParse({ ...page, slug: "about-us-2" }).success).toBe(true);
    for (const slug of ["About", "a b", "-a", "a--b"]) {
      expect(firstError(pageFormSchema(msg).safeParse({ ...page, slug }))?.message).toBe(
        "invalid_slug",
      );
    }
    expect(firstError(pageFormSchema(msg).safeParse({ ...page, title: " " }))?.message).toBe(
      "required",
    );
  });

  it("checks news expiry and event date ranges", () => {
    const news = { ...page, summary: "", image_media_id: null, expires_at: "" };
    delete (news as Partial<typeof news>).seo_title;
    const n = newsFormSchema(msg);
    const base = {
      title: "N",
      slug: "",
      summary: "",
      body_html: "",
      image_media_id: null,
      status: "published" as const,
      publish_at: "2026-01-02T10:00",
      expires_at: "2026-01-01T10:00",
    };
    expect(firstError(n.safeParse(base))?.path).toEqual(["expires_at"]);
    expect(n.safeParse({ ...base, expires_at: "2026-02-01T10:00" }).success).toBe(true);

    const e = eventFormSchema(msg);
    const event = {
      title: "E",
      slug: "",
      summary: "",
      body_html: "",
      venue: "",
      start_date: "2026-05-02",
      end_date: "2026-05-01",
      image_media_id: null,
      status: "draft" as const,
      publish_at: "",
    };
    expect(firstError(e.safeParse(event))?.message).toBe("end_before_start");
    expect(firstError(e.safeParse({ ...event, start_date: null }))?.message).toBe("required");
    expect(e.safeParse({ ...event, end_date: "2026-05-02" }).success).toBe(true);
  });

  it("only accepts safe links", () => {
    expect(isHttpUrl("https://example.com/x")).toBe(true);
    for (const bad of [
      "javascript:alert(1)",
      "ftp://x.com",
      "//x.com",
      "https://a b.com",
      "/apply",
    ]) {
      expect(isHttpUrl(bad)).toBe(false);
    }
    expect(isSiteLink("/apply")).toBe(true);
    expect(isSiteLink("//evil.com")).toBe(false);

    const banner = {
      media_id: 1,
      title: "",
      caption: "",
      link_url: "javascript:alert(1)",
      link_label: "",
      is_active: true,
      starts_on: null,
      ends_on: null,
    };
    expect(firstError(bannerFormSchema(msg).safeParse(banner))?.message).toBe("invalid_link");
    expect(
      firstError(bannerFormSchema(msg).safeParse({ ...banner, link_url: "", media_id: null }))
        ?.message,
    ).toBe("required");

    const menu = {
      label: "Blog",
      link_type: "url" as const,
      page_id: null,
      url: "javascript:alert(1)",
      open_in_new_tab: false,
      is_active: true,
      parent_id: null,
    };
    expect(firstError(menuItemFormSchema(msg).safeParse(menu))?.message).toBe("invalid_url");
    expect(
      firstError(menuItemFormSchema(msg).safeParse({ ...menu, link_type: "page", url: "" }))?.path,
    ).toEqual(["page_id"]);
    expect(menuItemFormSchema(msg).safeParse({ ...menu, link_type: "news", url: "" }).success).toBe(
      true,
    );
  });

  it("validates settings colours, links and the map", () => {
    const s = settingsFormSchema(msg);
    const values = {
      is_enabled: true,
      primary_color: "#1d4ed8",
      accent_color: "#f59e0b",
      favicon_media_id: null,
      contact_email: "",
      contact_phone: "",
      contact_address: "",
      footer_text: "",
      map_embed_url: "",
      seo_description: "",
      show_apply_link: true,
      social_links: {
        facebook: "",
        x: "",
        instagram: "",
        youtube: "",
        linkedin: "",
        whatsapp: "",
        tiktok: "",
      },
      home_sections: { banners: true, intro: true, news: true, events: true, gallery: true },
    };
    expect(s.safeParse(values).success).toBe(true);
    expect(firstError(s.safeParse({ ...values, primary_color: "blue" }))?.message).toBe(
      "invalid_color",
    );
    expect(firstError(s.safeParse({ ...values, contact_email: "nope" }))?.message).toBe(
      "invalid_email",
    );
    expect(firstError(s.safeParse({ ...values, map_embed_url: "maps please" }))?.message).toBe(
      "invalid_map_url",
    );
    expect(
      firstError(
        s.safeParse({ ...values, social_links: { ...values.social_links, x: "javascript:1" } }),
      )?.message,
    ).toBe("invalid_url");
  });

  it("limits the contact form", () => {
    const contact = {
      name: "A",
      email: "a@example.com",
      phone: "",
      subject: "S",
      message: "M",
      website: "",
    };
    expect(contactFormSchema.safeParse(contact).success).toBe(true);
    expect(firstError(contactFormSchema.safeParse({ ...contact, email: "x" }))?.message).toBe(
      "invalid_email",
    );
    expect(
      firstError(contactFormSchema.safeParse({ ...contact, message: "x".repeat(5001) }))?.message,
    ).toBe("too_long");
    expect(firstError(contactFormSchema.safeParse({ ...contact, phone: "call me" }))?.message).toBe(
      "invalid_phone",
    );
  });
});
