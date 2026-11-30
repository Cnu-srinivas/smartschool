import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { api } from "@/lib/api-client";
import { db } from "@/mocks/db";

import type { Checkout } from "../schemas";
import { PARENT, STUDENT, renderPortal } from "../test-utils";
import { PortalAttendancePage } from "./attendance-page";
import { PortalDashboard } from "./portal-dashboard";
import { PortalFeesPage } from "./fees-page";
import { PortalLeavePage } from "./leave-page";
import { PortalNotificationsPage } from "./notifications-page";
import { PaymentReturnPage } from "./payment-return-page";

const push = vi.fn();
let search = new URLSearchParams();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push, refresh: vi.fn() }),
  useSearchParams: () => search,
  usePathname: () => "/portal",
}));

beforeEach(() => {
  push.mockReset();
  search = new URLSearchParams();
});

describe("portal dashboard", () => {
  it("shows the selected child's summary", async () => {
    renderPortal(<PortalDashboard />);
    expect(await screen.findByText("Layla Haddad")).toBeInTheDocument();
    expect(screen.getByText("Fee balance")).toBeInTheDocument();
    expect(screen.getByText("Upcoming exams")).toBeInTheDocument();
    expect(screen.getByText("Parent–teacher meeting")).toBeInTheDocument();
  });

  it("follows the child switcher selection", async () => {
    window.localStorage.setItem("ss.portal.child_id", "103");
    renderPortal(<PortalDashboard />);
    expect(await screen.findByText("Karim Haddad")).toBeInTheDocument();
    expect(screen.queryByText("Layla Haddad")).not.toBeInTheDocument();
  });

  it("ignores a stored child id that is not the parent's", async () => {
    window.localStorage.setItem("ss.portal.child_id", "101");
    renderPortal(<PortalDashboard />);
    expect(await screen.findByText("Layla Haddad")).toBeInTheDocument();
  });

  it("works for students", async () => {
    renderPortal(<PortalDashboard />, STUDENT);
    expect(await screen.findByText("Aisha Khan", { selector: "p" })).toBeInTheDocument();
  });
});

describe("feature toggles", () => {
  it("shows a friendly page when the school disabled the section", async () => {
    db.settings = { ...db.settings, parent_portal: { ...db.settings.parent_portal, fees: false } };
    renderPortal(<PortalFeesPage />, PARENT);
    expect(await screen.findByText("This section is not enabled")).toBeInTheDocument();
    // The student panel keeps its own toggle.
  });

  it("hides the leave shortcut when apply_leave is off", async () => {
    db.settings = {
      ...db.settings,
      parent_portal: { ...db.settings.parent_portal, apply_leave: false },
    };
    renderPortal(<PortalAttendancePage />);
    expect(await screen.findByRole("heading", { name: "Attendance" })).toBeInTheDocument();
    expect(await screen.findByText("Legend")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Apply for leave" })).not.toBeInTheDocument();
  });
});

describe("fees", () => {
  it("lists invoice lines and opens the online payment dialog for a selection", async () => {
    renderPortal(<PortalFeesPage />);
    const row = (await screen.findByText("Tuition fee – Term 2")).closest("tr");
    expect(row).not.toBeNull();
    expect(within(row as HTMLElement).getByText("Overdue")).toBeInTheDocument();
    await userEvent.click(
      within(row as HTMLElement).getByRole("checkbox", { name: /Tuition fee – Term 2/ }),
    );
    await userEvent.click(await screen.findByRole("button", { name: "Pay online" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Include late fines")).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Continue to payment" })).toBeEnabled();
  });

  it("confirms a payment on the return page from the server status only", async () => {
    // Sign in, start a checkout through the API, then land on the return page.
    renderPortal(<span>ready</span>);
    await screen.findByText("ready");
    const account = await api.get<{ invoices: { lines: { id: number; balance: string }[] }[] }>(
      "/portal/fees/students/102/account",
    );
    const due = account.invoices[0]?.lines.find((l) => l.balance !== "0.00");
    const checkout = await api.post<Checkout>("/portal/fees/checkout", {
      student_id: 102,
      provider: "stripe",
      line_ids: [due?.id],
      include_fines: true,
      idempotency_key: "test-key-123",
    });

    // A forged "status=succeeded" is ignored; a wrong session id cannot verify.
    search = new URLSearchParams({
      ref: checkout.public_ref,
      status: "succeeded",
      session_id: "x",
    });
    const { unmount } = renderPortal(<PaymentReturnPage />);
    expect(await screen.findByText("Confirming your payment…")).toBeInTheDocument();
    expect(screen.queryByText("Payment received")).not.toBeInTheDocument();
    unmount();

    search = new URLSearchParams({
      ref: checkout.public_ref,
      session_id: `cs_mock_${checkout.public_ref}`,
    });
    renderPortal(<PaymentReturnPage />);
    expect(await screen.findByText("Payment received")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Download receipt" })).toBeInTheDocument();
  });
});

describe("leave and notifications", () => {
  it("lists leave requests with their status", async () => {
    renderPortal(<PortalLeavePage />);
    expect(await screen.findByText("Family wedding")).toBeInTheDocument();
    expect(screen.getByText("Approved", { selector: "[data-slot=badge]" })).toBeInTheDocument();
  });

  it("marks every notification read", async () => {
    renderPortal(<PortalNotificationsPage />);
    expect(await screen.findByText("Exam results published")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Mark all read" }));
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: "Mark read" })).not.toBeInTheDocument(),
    );
  });
});
