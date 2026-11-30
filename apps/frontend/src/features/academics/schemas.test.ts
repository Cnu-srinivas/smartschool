import { describe, expect, it } from "vitest";

import { findOverlaps, hhmm, timetableRowSchema } from "./schemas";

describe("timetable helpers", () => {
  it("finds overlapping periods on the same day only", () => {
    const rows = [
      { day_of_week: 0, start_time: "08:00", end_time: "08:45" },
      { day_of_week: 0, start_time: "08:30", end_time: "09:15" },
      { day_of_week: 1, start_time: "08:30", end_time: "09:15" },
      { day_of_week: 0, start_time: "08:45", end_time: "09:30" },
    ];
    // row 3 starts when row 0 ends (no overlap) but overlaps row 1
    expect(findOverlaps(rows)).toEqual([0, 1, 3]);
    expect(findOverlaps(rows.filter((_, i) => i === 0 || i === 2))).toEqual([]);
  });

  it("requires the end time after the start time", () => {
    const base = { id: null, day_of_week: 2, subject_id: 3, staff_id: null, room: "" };
    expect(
      timetableRowSchema.safeParse({ ...base, start_time: "09:00", end_time: "10:00" }).success,
    ).toBe(true);
    const bad = timetableRowSchema.safeParse({ ...base, start_time: "10:00", end_time: "09:00" });
    expect(bad.success).toBe(false);
    expect(bad.error?.issues[0]?.path).toEqual(["end_time"]);
  });

  it("formats HH:MM", () => {
    expect(hhmm("08:05:00")).toBe("08:05");
  });
});
