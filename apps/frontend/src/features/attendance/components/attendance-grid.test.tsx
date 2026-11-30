import { fireEvent, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";

import { env } from "@/lib/env";
import { server } from "@/mocks/server";
import { renderWithProviders } from "@/test/render";

import type { AttendanceType, Sheet, SheetSaveInput } from "../schemas";
import { AttendanceGrid } from "./attendance-grid";

const TYPES: AttendanceType[] = [
  {
    id: 1,
    code: "present",
    name: "Present",
    short_code: "P",
    counts_as_present: true,
    present_weight: "1.00",
    is_holiday: false,
    is_system: true,
    is_active: true,
    sort_order: 0,
  },
  {
    id: 2,
    code: "absent",
    name: "Absent",
    short_code: "A",
    counts_as_present: false,
    present_weight: "1.00",
    is_holiday: false,
    is_system: true,
    is_active: true,
    sort_order: 1,
  },
  {
    id: 3,
    code: "holiday",
    name: "Holiday",
    short_code: "H",
    counts_as_present: false,
    present_weight: "1.00",
    is_holiday: true,
    is_system: true,
    is_active: true,
    sort_order: 2,
  },
];

function sheet(overrides: Partial<Sheet> = {}): Sheet {
  const row = (id: number, name: string) => ({
    enrollment_id: id,
    student_id: id,
    admission_no: `ADM${id}`,
    full_name: name,
    roll_no: String(id),
    attendance_id: null,
    attendance_type_id: null,
    remark: null,
    in_time: null,
    out_time: null,
    source: null,
    on_leave: false,
    leave_request_id: null,
  });
  return {
    class_section_id: 5,
    class_section_label: "Class 5 - A",
    date: "2026-09-29",
    period_id: null,
    subject_id: null,
    period_label: null,
    attendance_mode: "daily",
    is_holiday: false,
    holiday_name: null,
    is_weekly_off: false,
    can_mark: true,
    lock_reason: null,
    rows: [row(11, "Ann"), row(12, "Ben")],
    ...overrides,
  };
}

describe("AttendanceGrid", () => {
  it("marks with the keyboard and saves only the changed rows", async () => {
    let body: SheetSaveInput | null = null;
    server.use(
      http.put(`${env.NEXT_PUBLIC_API_URL}/attendance/sheet`, async ({ request }) => {
        body = (await request.json()) as SheetSaveInput;
        return HttpResponse.json({ created: 1, updated: 0, unchanged: 0, sheet: sheet() });
      }),
    );
    renderWithProviders(
      <AttendanceGrid
        sheet={sheet()}
        types={TYPES}
        period={{ period_id: null }}
        canAdd
        canEdit={false}
      />,
    );
    const save = screen.getByRole("button", { name: /save/i });
    expect(save).toBeDisabled();

    const annGroup = screen.getByRole("radiogroup", { name: /Ann/ });
    fireEvent.keyDown(annGroup, { key: "a" });
    const absent = screen.getAllByRole("radio", { name: "A" })[0];
    expect(absent).toHaveAttribute("aria-checked", "true");
    // Holiday types are not offered per student.
    expect(screen.queryByRole("radio", { name: "H" })).not.toBeInTheDocument();
    expect(screen.getByText(/1 unsaved change/)).toBeInTheDocument();

    fireEvent.click(save);
    await waitFor(() => expect(body).not.toBeNull());
    expect(body).toMatchObject({
      class_section_id: 5,
      date: "2026-09-29",
      records: [{ enrollment_id: 11, attendance_type_id: 2, remark: null }],
    });
  });

  it("disables marking when the day is locked", () => {
    renderWithProviders(
      <AttendanceGrid
        sheet={sheet({
          can_mark: false,
          lock_reason: "holiday",
          is_holiday: true,
          holiday_name: "Diwali",
        })}
        types={TYPES}
        period={{ period_id: null }}
        canAdd
        canEdit
      />,
    );
    expect(screen.getByText(/holiday/i)).toBeInTheDocument();
    expect(screen.getAllByRole("radio", { name: "P" })[0]).toBeDisabled();
  });

  it("mark all fills every row", () => {
    renderWithProviders(
      <AttendanceGrid sheet={sheet()} types={TYPES} period={{ period_id: null }} canAdd canEdit />,
    );
    const benGroup = screen.getByRole("radiogroup", { name: /Ben/ });
    fireEvent.keyDown(benGroup, { key: "1" });
    expect(screen.getByText(/1 unsaved change/)).toBeInTheDocument();
    expect(screen.getByText(/1 unmarked/)).toBeInTheDocument();
  });
});
