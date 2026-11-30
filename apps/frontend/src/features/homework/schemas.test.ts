import { describe, expect, it } from "vitest";

import { homeworkFormSchema, marksError, toHomeworkBody } from "./schemas";

const VALID = {
  class_section_id: 1,
  subject_id: 2,
  staff_id: null,
  title: "Fractions",
  description: "<p>Page 4</p>",
  assign_date: "2026-06-01",
  due_date: "2026-06-03",
  max_marks: "10",
  allow_resubmission: true,
  allow_late_submission: false,
};

describe("homeworkFormSchema", () => {
  it("accepts a valid homework", () => {
    expect(homeworkFormSchema.safeParse(VALID).success).toBe(true);
  });

  it("refuses a due date before the assign date", () => {
    const result = homeworkFormSchema.safeParse({ ...VALID, due_date: "2026-05-30" });
    expect(result.success).toBe(false);
    expect(result.error?.issues[0]?.path).toEqual(["due_date"]);
  });

  it("refuses an empty rich-text description and bad marks", () => {
    expect(homeworkFormSchema.safeParse({ ...VALID, description: "<p> </p>" }).success).toBe(false);
    expect(homeworkFormSchema.safeParse({ ...VALID, max_marks: "0" }).success).toBe(false);
    expect(homeworkFormSchema.safeParse({ ...VALID, max_marks: "" }).success).toBe(true);
  });

  it("builds the API body", () => {
    expect(toHomeworkBody({ ...VALID, max_marks: " " }, [5])).toMatchObject({
      max_marks: null,
      attachment_file_ids: [5],
    });
  });
});

describe("marksError", () => {
  it("mirrors the server rules", () => {
    expect(marksError("", "10.00")).toBeNull();
    expect(marksError("9.5", "10.00")).toBeNull();
    expect(marksError("11", "10.00")).toBe("marks_above_max");
    expect(marksError("5", null)).toBe("not_marked");
    expect(marksError("abc", "10")).toBe("invalid_number");
  });
});
