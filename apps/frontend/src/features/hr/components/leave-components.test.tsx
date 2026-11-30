import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";

import { env } from "@/lib/env";
import { server } from "@/mocks/server";
import { renderWithProviders } from "@/test/render";

import { LeaveRequestDialog } from "./leave-components";

const API = env.NEXT_PUBLIC_API_URL;

function mockApi() {
  const workingDays = vi.fn();
  server.use(
    http.get(`${API}/leave-types`, () =>
      HttpResponse.json([
        { id: 1, name: "Casual", is_paid: true, is_active: true },
        { id: 2, name: "Leave without pay", is_paid: false, is_active: true },
      ]),
    ),
    http.get(`${API}/leave-requests/working-days`, ({ request }) => {
      const url = new URL(request.url);
      workingDays(url.searchParams.get("start_date"), url.searchParams.get("end_date"));
      return HttpResponse.json({
        start_date: url.searchParams.get("start_date"),
        end_date: url.searchParams.get("end_date"),
        days: 5,
        weekend_days: [5, 6],
        holidays_applied: false,
      });
    }),
  );
  return { workingDays };
}

const VALID = {
  leave_type_id: 1,
  start_date: "2026-06-01",
  end_date: "2026-06-07",
  reason: "Trip",
};
const REVERSED = { leave_type_id: 1, start_date: "2026-06-10", end_date: "2026-06-01" };

describe("LeaveRequestDialog", () => {
  it("requires a leave type and dates", async () => {
    mockApi();
    const onSubmit = vi.fn();
    renderWithProviders(
      <LeaveRequestDialog
        open
        onOpenChange={() => undefined}
        onSubmit={onSubmit}
        pending={false}
      />,
    );
    await userEvent.click(screen.getByRole("button", { name: "Submit request" }));
    expect(await screen.findAllByText("This field is required.")).toHaveLength(3);
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("rejects an end date before the start date", async () => {
    mockApi();
    const onSubmit = vi.fn();
    renderWithProviders(
      <LeaveRequestDialog
        open
        onOpenChange={() => undefined}
        onSubmit={onSubmit}
        pending={false}
        initialValues={REVERSED}
      />,
    );
    await userEvent.click(screen.getByRole("button", { name: "Submit request" }));
    expect(
      await screen.findByText("The end date must be after the start date."),
    ).toBeInTheDocument();
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("shows server-computed working days and submits the values", async () => {
    const { workingDays } = mockApi();
    const onSubmit = vi.fn();
    const onOpenChange = vi.fn();
    renderWithProviders(
      <LeaveRequestDialog
        open
        onOpenChange={onOpenChange}
        onSubmit={onSubmit}
        pending={false}
        initialValues={VALID}
      />,
    );
    expect(await screen.findByText("5 working days")).toBeInTheDocument();
    expect(workingDays).toHaveBeenCalledWith("2026-06-01", "2026-06-07");
    await userEvent.click(screen.getByRole("button", { name: "Submit request" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
    const [values, callbacks] = onSubmit.mock.calls[0] as [unknown, { onSuccess: () => void }];
    expect(values).toEqual({
      leave_type_id: 1,
      start_date: "2026-06-01",
      end_date: "2026-06-07",
      reason: "Trip",
    });
    callbacks.onSuccess();
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });
});
