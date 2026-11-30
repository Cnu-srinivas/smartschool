import { describe, expect, it } from "vitest";

import { nextMin, validateBands } from "./bands";
import {
  initialCells,
  isCellDirty,
  planSave,
  serverRowErrors,
  validateCell,
} from "./marks-validation";
import type { Band, MarkRow } from "./schemas";

function row(id: number, status: MarkRow["status"] = null, marks: string | null = null): MarkRow {
  return {
    exam_student_id: id,
    enrollment_id: id,
    student_id: id,
    admission_no: `A${id}`,
    full_name: `S${id}`,
    roll_no: null,
    status,
    marks,
    note: null,
  };
}

describe("marks cell validation", () => {
  it.each([
    [{ status: "present", marks: "33", note: "" }, null],
    [{ status: "present", marks: "0", note: "" }, null],
    [{ status: "present", marks: "50", note: "" }, null],
    [{ status: "present", marks: "50.01", note: "" }, "marks_range"],
    [{ status: "present", marks: "12.345", note: "" }, "marks_decimals"],
    [{ status: "present", marks: "-1", note: "" }, "marks_not_number"],
    [{ status: "present", marks: "abc", note: "" }, "marks_not_number"],
    [{ status: "present", marks: " ", note: "" }, "marks_required"],
    [{ status: "absent", marks: "", note: "" }, null],
    [{ status: "exempt", marks: "5", note: "" }, "marks_not_allowed"],
  ] as const)("%o -> %s", (cell, expected) => {
    expect(validateCell(cell, 50)).toBe(expected);
  });

  it("plans a save with dirty valid rows and reports invalid ones", () => {
    const rows = [row(1, "present", "40.00"), row(2), row(3), row(4, "absent")];
    const initial = initialCells(rows);
    expect(initial[1]?.marks).toBe("40");
    const current = {
      ...initial,
      1: { status: "present" as const, marks: "40.0", note: "" }, // same number: not dirty
      2: { status: "present" as const, marks: "55", note: "" }, // > max
      3: { status: "present" as const, marks: "", note: "" }, // untouched blank new row
      4: { status: "present" as const, marks: "12.5", note: "late paper" },
    };
    expect(isCellDirty(initial[1], current[1])).toBe(false);
    const plan = planSave(rows, initial, current, 50);
    expect(plan.dirty.sort()).toEqual([2, 4]);
    expect(plan.errors).toEqual({ 2: "marks_range" });
    expect(plan.entries).toEqual([
      { exam_student_id: 4, status: "present", marks: "12.5", note: "late paper" },
    ]);
  });

  it("maps server row errors", () => {
    expect(
      serverRowErrors({
        rows: [{ index: 0, exam_student_id: 9, field: "marks", message: "Too high" }],
      }),
    ).toEqual({ 9: "Too high" });
    expect(serverRowErrors(null)).toEqual({});
  });
});

function band(min: string, max: string, grade: string, point: string | null = null): Band {
  return { min_percent: min, max_percent: max, grade, grade_point: point, remark: null };
}

describe("grade band validation", () => {
  const valid = [
    band("0", "32.99", "F", "0"),
    band("33", "59.99", "C", "2"),
    band("60", "100", "A", "4"),
  ];

  it("accepts contiguous bands covering 0-100", () => {
    expect(validateBands(valid, true)).toEqual([]);
  });

  it("detects overlaps, gaps and coverage problems", () => {
    const keys = (bands: Band[]) => validateBands(bands).map((p) => p.key);
    expect(keys([band("0", "33", "F"), band("33", "100", "P")])).toContain("bands_overlap");
    expect(keys([band("0", "32.98", "F"), band("33", "100", "P")])).toContain("bands_gap");
    expect(keys([band("1", "100", "A")])).toContain("bands_start_zero");
    expect(keys([band("0", "99.99", "A")])).toContain("bands_end_hundred");
    expect(keys([band("0", "50", "A"), band("50.01", "100", "a")])).toContain(
      "band_duplicate_grade",
    );
    expect(keys([band("0", "100.5", "A")])).toContain("band_out_of_range");
    expect(keys([band("0", "1.234", "A")])).toContain("band_invalid_number");
    expect(keys([band("60", "40", "A")])).toContain("band_min_gt_max");
    expect(keys([])).toEqual(["bands_empty"]);
    expect(validateBands([band("0", "100", "A")], true).map((p) => p.key)).toEqual([
      "band_point_required",
    ]);
  });

  it("suggests the next band start", () => {
    expect(nextMin([])).toBe("0");
    expect(nextMin([band("0", "32.99", "F")])).toBe("33.00");
  });
});
