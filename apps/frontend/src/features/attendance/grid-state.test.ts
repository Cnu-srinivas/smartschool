import { describe, expect, it } from "vitest";

import {
  buildPayload,
  dirtyIds,
  initialGrid,
  markAll,
  setRemark,
  setType,
  typeForKey,
  unmarkedIds,
} from "./grid-state";
import type { AttendanceType, SheetRow } from "./schemas";

function row(id: number, typeId: number | null, remark: string | null = null): SheetRow {
  return {
    enrollment_id: id,
    student_id: id,
    admission_no: `A${id}`,
    full_name: `Student ${id}`,
    roll_no: String(id),
    attendance_id: typeId ? id : null,
    attendance_type_id: typeId,
    remark,
    in_time: null,
    out_time: null,
    source: typeId ? "manual" : null,
    on_leave: false,
    leave_request_id: null,
  };
}

function type(
  id: number,
  code: string,
  short: string,
  extra: Partial<AttendanceType> = {},
): AttendanceType {
  return {
    id,
    code,
    name: code,
    short_code: short,
    counts_as_present: code !== "absent",
    present_weight: "1.00",
    is_holiday: false,
    is_system: false,
    is_active: true,
    sort_order: id,
    ...extra,
  };
}

const TYPES = [
  type(1, "present", "P"),
  type(2, "late", "L"),
  type(3, "absent", "A"),
  type(4, "holiday", "H", { is_holiday: true }),
  type(5, "old", "O", { is_active: false }),
];
const SHEET = { class_section_id: 7, date: "2026-09-29" };

describe("attendance grid state", () => {
  it("tracks dirty rows against the server state", () => {
    const initial = initialGrid([row(1, 1), row(2, null), row(3, 3, "Sick")]);
    let state = setType(initial, 2, 1);
    state = setRemark(state, 3, "  Sick ");
    expect(dirtyIds(initial, state)).toEqual([2]); // whitespace-only change is not dirty
    state = setType(state, 1, 1);
    expect(dirtyIds(initial, state)).toEqual([2]);
    state = setType(state, 2, null);
    expect(dirtyIds(initial, state)).toEqual([]);
  });

  it("marks all or only unmarked rows", () => {
    const initial = initialGrid([row(1, 3), row(2, null)]);
    expect(markAll(initial, 1)).toEqual({
      1: { typeId: 1, remark: "" },
      2: { typeId: 1, remark: "" },
    });
    expect(markAll(initial, 1, true)[1]?.typeId).toBe(3);
    expect(unmarkedIds(initial)).toEqual([2]);
  });

  it("builds a payload with dirty marked rows only", () => {
    const initial = initialGrid([row(1, 1), row(2, null), row(3, null)]);
    const state = setRemark(setType(setType(initial, 2, 3), 1, 2), 2, " fever ");
    const payload = buildPayload(SHEET, initial, state, { period_id: 4, period_label: "P4" });
    expect(payload).toEqual({
      class_section_id: 7,
      date: "2026-09-29",
      period_id: 4,
      subject_id: null,
      period_label: "P4",
      records: [
        { enrollment_id: 1, attendance_type_id: 2, remark: null },
        { enrollment_id: 2, attendance_type_id: 3, remark: "fever" },
      ],
    });
    expect(buildPayload(SHEET, initial, initial)).toBeNull();
  });

  it("maps keyboard shortcuts to markable types", () => {
    expect(typeForKey(TYPES, "p")?.code).toBe("present");
    expect(typeForKey(TYPES, "A")?.code).toBe("absent");
    expect(typeForKey(TYPES, "2")?.code).toBe("late");
    expect(typeForKey(TYPES, "h")).toBeNull(); // holiday types are not markable
    expect(typeForKey(TYPES, "o")).toBeNull(); // inactive
    expect(typeForKey(TYPES, "9")).toBeNull();
    expect(typeForKey(TYPES, "Enter")).toBeNull();
  });
});
