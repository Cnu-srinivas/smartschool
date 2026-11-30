import { describe, expect, it } from "vitest";

import {
  EMPTY_EVENT,
  alumniEventFormSchema,
  alumniProfileFormSchema,
  eventFormToBody,
  profileFormToBody,
  profileToForm,
} from "./schemas";

describe("alumni schemas", () => {
  it("rejects an end date before the start date", () => {
    const result = alumniEventFormSchema.safeParse({
      ...EMPTY_EVENT,
      title: "Reunion",
      event_date: "2026-05-02",
      end_date: "2026-05-01",
    });
    expect(result.success).toBe(false);
    expect(result.error?.issues[0]?.path).toEqual(["end_date"]);
    expect(result.error?.issues[0]?.message).toBe("end_before_start");
  });

  it("maps blanks to null", () => {
    expect(
      eventFormToBody({ ...EMPTY_EVENT, title: "Meet", event_date: "2026-05-02", venue: " " }),
    ).toMatchObject({ venue: null, end_date: null });
    expect(profileFormToBody({ ...profileToForm(null), occupation: " Engineer " })).toEqual({
      current_email: null,
      current_phone: null,
      occupation: "Engineer",
      organisation: null,
      address: null,
      notes: null,
    });
  });

  it("validates contact details", () => {
    const bad = alumniProfileFormSchema.safeParse({
      ...profileToForm(null),
      current_email: "nope",
      current_phone: "call me",
    });
    expect(bad.success).toBe(false);
    expect(bad.error?.issues.map((i) => i.message).sort()).toEqual([
      "invalid_email",
      "invalid_phone",
    ]);
  });
});
