import { describe, expect, it } from "vitest";

import { eventBody, eventFormSchema, type FeedItem } from "./schemas";
import {
  addMonths,
  agendaGroups,
  itemsOnDay,
  shiftAnchor,
  startOfWeek,
  viewRange,
  weekday,
} from "./utils";

function item(partial: Partial<FeedItem>): FeedItem {
  return {
    kind: "event",
    id: 1,
    title: "Item",
    description: null,
    start_date: "2026-10-12",
    end_date: "2026-10-12",
    start_time: null,
    end_time: null,
    color: "#2563eb",
    audience: "public",
    holiday_type: null,
    counts_as_holiday: false,
    is_done: null,
    can_edit: false,
    ...partial,
  };
}

describe("calendar date helpers", () => {
  it("uses the backend weekday convention (0 = Monday)", () => {
    expect(weekday("2026-10-12")).toBe(0); // a Monday
    expect(weekday("2026-10-11")).toBe(6); // a Sunday
  });

  it("starts weeks on the school's first weekday", () => {
    expect(startOfWeek("2026-10-15", 0)).toBe("2026-10-12");
    expect(startOfWeek("2026-10-15", 6)).toBe("2026-10-11");
    expect(startOfWeek("2026-10-11", 0)).toBe("2026-10-05");
  });

  it("covers whole weeks for a month view", () => {
    const range = viewRange("month", "2026-10-20", 0);
    expect(range).toEqual({ start: "2026-09-28", end: "2026-11-01" });
    expect(viewRange("week", "2026-10-15", 0)).toEqual({ start: "2026-10-12", end: "2026-10-18" });
    expect(viewRange("agenda", "2026-10-15", 0)).toEqual({
      start: "2026-10-15",
      end: "2026-11-13",
    });
  });

  it("moves by months across year ends and by weeks", () => {
    expect(addMonths("2026-12-31", 1)).toBe("2027-01-01");
    expect(shiftAnchor("month", "2026-01-15", -1)).toBe("2025-12-01");
    expect(shiftAnchor("week", "2026-10-15", 1)).toBe("2026-10-22");
  });

  it("puts multi-day items on each day and sorts holidays, all-day, timed, to-dos", () => {
    const items = [
      item({ id: 1, kind: "todo", title: "Todo" }),
      item({ id: 2, title: "Timed late", start_time: "15:00:00", end_time: "16:00:00" }),
      item({ id: 3, title: "Timed early", start_time: "09:00:00", end_time: "10:00:00" }),
      item({
        id: 4,
        kind: "holiday",
        title: "Vacation",
        start_date: "2026-10-10",
        end_date: "2026-10-14",
      }),
      item({ id: 5, title: "All day" }),
      item({ id: 6, title: "Other day", start_date: "2026-10-13", end_date: "2026-10-13" }),
    ];
    expect(itemsOnDay(items, "2026-10-12").map((i) => i.id)).toEqual([4, 5, 3, 2, 1]);
    const groups = agendaGroups(items, "2026-10-12", "2026-10-15");
    expect(groups.map((g) => [g.date, g.items.length])).toEqual([
      ["2026-10-12", 5],
      ["2026-10-13", 2],
      ["2026-10-14", 1],
    ]);
  });
});

describe("event form", () => {
  const base = {
    title: "Trip",
    description: "",
    start_date: "2026-10-12",
    end_date: null,
    all_day: true,
    start_time: "",
    end_time: "",
    color: "#2563eb",
    audience: "private" as const,
    role_ids: [],
    class_section_ids: [],
  };

  it("needs targets for role and class-section audiences, and times when not all day", () => {
    expect(eventFormSchema.safeParse({ ...base, audience: "roles" }).success).toBe(false);
    expect(eventFormSchema.safeParse({ ...base, audience: "roles", role_ids: [3] }).success).toBe(
      true,
    );
    expect(eventFormSchema.safeParse({ ...base, all_day: false }).success).toBe(false);
    expect(
      eventFormSchema.safeParse({ ...base, all_day: false, start_time: "10:00", end_time: "09:00" })
        .success,
    ).toBe(false);
  });

  it("sends only the targets of the chosen audience and nulls times for all-day events", () => {
    expect(
      eventBody({
        ...base,
        audience: "public",
        role_ids: [3],
        class_section_ids: [5],
        start_time: "10:00",
      }),
    ).toMatchObject({
      end_date: "2026-10-12",
      start_time: null,
      end_time: null,
      role_ids: [],
      class_section_ids: [],
      description: null,
    });
  });
});
