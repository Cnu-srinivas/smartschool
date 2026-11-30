import { describe, expect, it } from "vitest";

import { canAddSection, type MultiClassStudent } from "./schemas";

const STUDENT: MultiClassStudent = {
  student_id: 1,
  admission_no: "A1",
  full_name: "Ann",
  is_active: true,
  primary: {
    enrollment_id: 10,
    class_section_id: 100,
    class_section_label: "Grade 1 - A",
    roll_no: "1",
    status: "active",
  },
  extra: [
    {
      id: 5,
      class_section_id: 200,
      class_section_label: "Music - B",
      note: null,
      created_at: "2026-01-01T00:00:00Z",
    },
  ],
};

describe("canAddSection", () => {
  it("refuses the primary class and classes already attended", () => {
    expect(canAddSection(STUDENT, 100)).toBe(false);
    expect(canAddSection(STUDENT, 200)).toBe(false);
    expect(canAddSection(STUDENT, 300)).toBe(true);
  });
});
