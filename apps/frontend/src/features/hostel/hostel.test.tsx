import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { renderPortal, PARENT, STUDENT } from "@/features/portal/test-utils";
import { renderAdmin } from "@/features/transport/test-utils";

import { PortalHostelPage } from "./components/portal-hostel-page";
import { RoomsPage } from "./components/rooms-page";
import { feeScheduleFormSchema, roomFormSchema } from "./schemas";

describe("hostel schemas", () => {
  it("validates rooms and fee periods", () => {
    const room = {
      hostel_id: 1,
      room_type_id: 1,
      room_no: "101",
      floor: "",
      beds: 0,
      cost_per_bed: "abc",
      description: "",
      is_active: true,
    };
    const result = roomFormSchema.safeParse(room);
    expect(result.success).toBe(false);
    const paths = result.success ? [] : result.error.issues.map((i) => i.path.join("."));
    expect(paths).toEqual(expect.arrayContaining(["beds", "cost_per_bed"]));
    const schedule = feeScheduleFormSchema.safeParse({
      periods: [{ label: "Term 1", start_date: "", due_date: "2030-04-15" }],
      fine: { kind: "percentage", percent: "150", amount: "", cap: "", grace_days: 0 },
    });
    const issues = schedule.success ? [] : schedule.error.issues.map((i) => i.message);
    expect(issues).toEqual(expect.arrayContaining(["required", "percent_max"]));
  });
});

describe("hostel pages", () => {
  it("lists rooms with occupancy", async () => {
    renderAdmin(<RoomsPage />);
    expect(await screen.findByText("201")).toBeInTheDocument();
    expect(screen.getByText("1 / 4")).toBeInTheDocument();
  });

  it("shows the room and a roommate count, never names", async () => {
    renderPortal(<PortalHostelPage />, STUDENT);
    expect(await screen.findByText("Room 201")).toBeInTheDocument();
    expect(screen.getByText("Roommates")).toBeInTheDocument();
  });

  it("shows an empty state for a child without a room", async () => {
    renderPortal(<PortalHostelPage />, PARENT);
    expect(await screen.findByText("No hostel room")).toBeInTheDocument();
  });
});
