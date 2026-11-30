import { describe, expect, it } from "vitest";

import { audienceKey, buildContentFormSchema, buildVideoFormSchema } from "./schemas";

describe("download center forms", () => {
  it("accepts only YouTube and Vimeo links", () => {
    const schema = buildVideoFormSchema("bad");
    const base = { title: "x", description: "", class_section_ids: [1] };
    expect(schema.safeParse({ ...base, video_url: "https://youtu.be/dQw4w9WgXcQ" }).success).toBe(
      true,
    );
    expect(schema.safeParse({ ...base, video_url: "https://vimeo.com/1" }).success).toBe(true);
    expect(schema.safeParse({ ...base, video_url: "https://evil.example/v" }).success).toBe(false);
    expect(
      schema.safeParse({ ...base, video_url: "https://youtu.be/x", class_section_ids: [] }).success,
    ).toBe(false);
  });

  it("needs an http(s) link for link content", () => {
    const schema = buildContentFormSchema("bad");
    const base = { title: "x", content_type_id: 1, description: "", kind: "link" as const };
    expect(schema.safeParse({ ...base, external_url: "https://a.org" }).success).toBe(true);
    expect(schema.safeParse({ ...base, external_url: "javascript:alert(1)" }).success).toBe(false);
    expect(schema.safeParse({ ...base, kind: "file", external_url: "" }).success).toBe(true);
  });

  it("dedupes audiences by kind and target", () => {
    expect(audienceKey({ kind: "class_section", class_section_id: 3 })).toBe(
      audienceKey({ kind: "class_section", class_section_id: 3, role_id: null }),
    );
  });
});
