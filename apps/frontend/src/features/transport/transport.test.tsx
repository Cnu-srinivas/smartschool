import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { renderPortal, STUDENT } from "@/features/portal/test-utils";

import { scheduleFromForm, scheduleToForm } from "./components/fee-master-page";
import { PortalTransportPage } from "./components/portal-transport-page";
import { VehiclesPage } from "./components/vehicles-page";
import { renderAdmin } from "./test-utils";
import { dueDateFor, fineError, nextMonthStart, vehicleFormSchema } from "./schemas";
import type { TransportFeeMaster } from "./schemas";

describe("transport helpers", () => {
  it("computes due dates and month starts", () => {
    expect(dueDateFor("2031-02-01", 31)).toBe("2031-02-28");
    expect(dueDateFor("2030-04-01", 10)).toBe("2030-04-10");
    expect(nextMonthStart("2030-12-15")).toBe("2031-01-01");
  });

  it("validates fine rules", () => {
    const base = { amount: "", percent: "", cap: "", grace_days: 0 };
    expect(fineError({ ...base, kind: "none" })).toBeNull();
    expect(fineError({ ...base, kind: "fixed" })).toEqual({
      path: "fine.amount",
      message: "invalid_amount",
    });
    expect(fineError({ ...base, kind: "percentage", percent: "120" })?.message).toBe("percent_max");
    expect(fineError({ ...base, kind: "per_day", amount: "5.00", cap: "x" })?.path).toBe(
      "fine.cap",
    );
  });

  it("round-trips the billed months form", () => {
    const master = {
      available_months: ["2030-04-01", "2030-05-01"],
      months: [
        {
          id: 1,
          month: "2030-05-01",
          due_date: "2030-05-07",
          fine_rule: { kind: "fixed", amount: "50.00", grace_days: 2 },
          billed_lines: 0,
        },
      ],
    } as unknown as TransportFeeMaster;
    const form = scheduleToForm(master);
    expect(form.months.map((m) => m.selected)).toEqual([false, true]);
    expect(form.months[0]?.due_date).toBe("2030-04-10");
    expect(scheduleFromForm(form)).toEqual([
      {
        month: "2030-05-01",
        due_date: "2030-05-07",
        fine_rule: { kind: "fixed", amount: "50.00", grace_days: 2 },
      },
    ]);
  });

  it("requires a vehicle number and positive seats", () => {
    const result = vehicleFormSchema.safeParse({
      vehicle_no: "",
      model: "",
      manufacture_year: null,
      registration_no: "",
      chassis_no: "",
      capacity: 0,
      driver_name: "",
      driver_licence: "",
      driver_phone: "",
      note: "",
      is_active: true,
    });
    expect(result.success).toBe(false);
  });
});

describe("transport pages", () => {
  it("lists vehicles and validates the vehicle form", async () => {
    const user = userEvent.setup();
    renderAdmin(<VehiclesPage />);
    expect(await screen.findByText("BUS-01")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Add vehicle" }));
    await user.clear(await screen.findByLabelText(/Seats/));
    await user.click(screen.getByRole("button", { name: /save|create/i }));
    await waitFor(() => expect(screen.getAllByText(/required/i).length).toBeGreaterThan(0));
  });

  it("shows the student's own route and stop in the portal", async () => {
    renderPortal(<PortalTransportPage />, STUDENT);
    expect(await screen.findByText("North Loop")).toBeInTheDocument();
    expect(screen.getByText("Your stop")).toBeInTheDocument();
    expect(screen.getByText("BUS-01")).toBeInTheDocument();
  });
});
