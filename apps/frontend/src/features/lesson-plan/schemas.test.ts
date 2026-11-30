import { describe, expect, it } from "vitest";

import { addDays, entryFormSchema, parseNames, weekStart, weekdayOf } from "./schemas";

const BASE = {
  class_section_id: 1,
  subject_id: 1,
  lesson_id: 1,
  topic_id: 1,
  plan_date: "2026-10-05",
  timetable_entry_id: null,
  time_from: "09:00",
  time_to: "10:00",
  staff_id: null,
  sub_topic: "",
  teaching_method: "",
  general_objectives: "",
  previous_knowledge: "",
  comprehensive_questions: "",
  presentation: "",
  lecture_video_url: "",
};

describe("lesson plan helpers", () => {
  it("parses one name per line", () => {
    expect(parseNames(" Algebra \n\nGeometry\n")).toEqual(["Algebra", "Geometry"]);
  });

  it("computes Monday-based weeks", () => {
    expect(weekStart("2026-10-10")).toBe("2026-10-05");
    expect(weekdayOf("2026-10-05")).toBe(0);
    expect(addDays("2026-10-05", 6)).toBe("2026-10-11");
  });

  it("needs times unless a period is chosen", () => {
    expect(entryFormSchema.safeParse(BASE).success).toBe(true);
    expect(entryFormSchema.safeParse({ ...BASE, time_from: "", time_to: "" }).success).toBe(false);
    expect(
      entryFormSchema.safeParse({ ...BASE, time_from: "", time_to: "", timetable_entry_id: 3 })
        .success,
    ).toBe(true);
    expect(entryFormSchema.safeParse({ ...BASE, time_to: "08:00" }).success).toBe(false);
  });
});
