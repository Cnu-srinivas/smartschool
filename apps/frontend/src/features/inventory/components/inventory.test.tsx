import { screen, within } from "@testing-library/react";
import { useEffect, type ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";

vi.setConfig({ testTimeout: 20_000 });

import { AuthProvider, useAuth } from "@/lib/auth/auth-provider";
import { renderWithProviders } from "@/test/render";

import { issueFormSchema, signedQuantity, stockEntryFormSchema } from "../schemas";
import { IssueStatusBadge } from "./issues-page";
import { ItemsPage } from "./items-page";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn(), refresh: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => "/admin/inventory/items",
}));

function SignIn({ children }: { children: ReactNode }) {
  const { status, login } = useAuth();
  useEffect(() => {
    if (status === "unauthenticated") void login({ username: "admin", password: "admin123" });
  }, [status, login]);
  return status === "authenticated" ? <>{children}</> : null;
}

describe("inventory form schemas", () => {
  it("signs adjustments and refuses an expected return before the issue date", () => {
    expect(signedQuantity({ direction: "remove", quantity: 3 })).toBe(-3);
    expect(signedQuantity({ direction: "add", quantity: 3 })).toBe(3);
    const base = {
      item_id: 1,
      store_id: 2,
      quantity: 1,
      recipient_type: "staff" as const,
      recipient_id: 5,
      issued_on: "2026-05-10",
      note: "",
    };
    expect(issueFormSchema.safeParse({ ...base, expected_return_on: null }).success).toBe(true);
    const backwards = issueFormSchema.safeParse({ ...base, expected_return_on: "2026-05-09" });
    expect(backwards.success).toBe(false);
    expect(backwards.error?.issues[0]?.message).toBe("end_before_start");
    expect(
      issueFormSchema.safeParse({ ...base, quantity: 0, expected_return_on: null }).success,
    ).toBe(false);
  });

  it("validates stock-in money and quantity", () => {
    const entry = {
      item_id: 1,
      store_id: 2,
      supplier_id: null,
      quantity: 5,
      unit_price: "2.50",
      entry_date: "2026-05-10",
      reference: "",
      description: "",
    };
    expect(stockEntryFormSchema.safeParse(entry).success).toBe(true);
    expect(stockEntryFormSchema.safeParse({ ...entry, unit_price: "2.505" }).success).toBe(false);
    expect(stockEntryFormSchema.safeParse({ ...entry, quantity: -1 }).success).toBe(false);
  });
});

describe("IssueStatusBadge", () => {
  it("shows overdue and partly returned issues", () => {
    renderWithProviders(
      <>
        <IssueStatusBadge issue={{ status: "issued", overdue: true, returned_quantity: 0 }} />
        <IssueStatusBadge issue={{ status: "issued", overdue: false, returned_quantity: 2 }} />
        <IssueStatusBadge issue={{ status: "cancelled", overdue: false, returned_quantity: 0 }} />
      </>,
    );
    expect(screen.getByText("Overdue")).toBeInTheDocument();
    expect(screen.getByText("Partly returned")).toBeInTheDocument();
    expect(screen.getByText("Cancelled")).toBeInTheDocument();
  });
});

describe("ItemsPage", () => {
  it("lists items with their ledger stock and flags low stock", async () => {
    renderWithProviders(
      <AuthProvider>
        <SignIn>
          <ItemsPage />
        </SignIn>
      </AuthProvider>,
    );
    const row = (
      await screen.findByText("Whiteboard marker", undefined, { timeout: 8000 })
    ).closest("tr");
    expect(row).not.toBeNull();
    // 12 markers in stock, reorder level 20 -> low
    expect(within(row as HTMLElement).getByText(/12 pcs/)).toBeInTheDocument();
    expect(within(row as HTMLElement).getByText("Low")).toBeInTheDocument();
    const paper = (await screen.findByText("A4 paper", undefined, { timeout: 8000 })).closest("tr");
    expect(within(paper as HTMLElement).queryByText("Low")).not.toBeInTheDocument();
  });
});
