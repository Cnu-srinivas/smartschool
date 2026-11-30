import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import { renderWithProviders } from "@/test/render";

import type { PayrollPreview, PayrollPreviewItem } from "../schemas";
import { PayrollPreviewTable, isSelectable } from "./payroll-preview-table";

function item(overrides: Partial<PayrollPreviewItem>): PayrollPreviewItem {
  return {
    staff_id: 1,
    employee_id: "EMP0001",
    staff_name: "Ann Lee",
    department: "Science",
    designation: "Teacher",
    existing_payslip_id: null,
    existing_status: null,
    warnings: [],
    basic: "22000.00",
    total_earnings: "2200.00",
    gross: "24200.00",
    working_days: 22,
    lwp_days: "2",
    lwp_deduction: "2200.00",
    total_other_deductions: "200.00",
    tax_percent: "10.00",
    tax: "2200.00",
    total_deductions: "4600.00",
    net: "19600.00",
    lines: [],
    ...overrides,
  };
}

const NEW = item({});
const DRAFT = item({
  staff_id: 2,
  staff_name: "Bob Draft",
  existing_payslip_id: 20,
  existing_status: "draft",
});
const FINAL = item({
  staff_id: 3,
  staff_name: "Cid Final",
  existing_payslip_id: 30,
  existing_status: "finalized",
});
const NEGATIVE = item({
  staff_id: 4,
  staff_name: "Dee Loan",
  net: "-400.00",
  warnings: ["negative_net"],
});

const PREVIEW: PayrollPreview = {
  year: 2026,
  month: 6,
  items: [NEW, DRAFT, FINAL, NEGATIVE],
  // Server totals: the component must display these, never re-add rows itself.
  total_gross: "96800.00",
  total_deductions: "18400.00",
  total_net: "12345.67",
};

function Harness({ regenerate = false }: { regenerate?: boolean }) {
  const [selected, setSelected] = useState<Set<number>>(new Set());
  return (
    <>
      <PayrollPreviewTable
        preview={PREVIEW}
        selected={selected}
        onSelectedChange={setSelected}
        regenerateDrafts={regenerate}
      />
      <output data-testid="selected">{[...selected].sort().join(",")}</output>
    </>
  );
}

describe("isSelectable", () => {
  it("allows new rows, drafts only when regenerating, never finalized or negative net", () => {
    expect(isSelectable(NEW, false)).toBe(true);
    expect(isSelectable(DRAFT, false)).toBe(false);
    expect(isSelectable(DRAFT, true)).toBe(true);
    expect(isSelectable(FINAL, true)).toBe(false);
    expect(isSelectable(NEGATIVE, true)).toBe(false);
  });
});

describe("PayrollPreviewTable", () => {
  it("shows the server-computed amounts and totals", async () => {
    renderWithProviders(<Harness />);
    const row = screen.getByTestId("preview-row-1");
    expect(within(row).getByText("Ann Lee")).toBeInTheDocument();
    expect(within(row).getByText(/19,600\.00/)).toBeInTheDocument();
    expect(within(row).getByText(/24,200\.00/)).toBeInTheDocument();
    expect(within(row).getByText("2 day(s)")).toBeInTheDocument();
    expect(within(screen.getByTestId("total-net")).getByText(/12,345\.67/)).toBeInTheDocument();
    expect(within(screen.getByTestId("total-gross")).getByText(/96,800\.00/)).toBeInTheDocument();
    expect(screen.getByText("Negative net")).toBeInTheDocument();
    expect(screen.getByText("Finalized")).toBeInTheDocument();
  });

  it("select all picks only generatable rows", async () => {
    renderWithProviders(<Harness />);
    await userEvent.click(screen.getByRole("checkbox", { name: "Select all" }));
    expect(screen.getByTestId("selected")).toHaveTextContent("1");
    expect(screen.getByRole("checkbox", { name: "Select Cid Final" })).toBeDisabled();
    expect(screen.getByRole("checkbox", { name: "Select Dee Loan" })).toBeDisabled();
    expect(screen.getByRole("checkbox", { name: "Select Bob Draft" })).toBeDisabled();
  });

  it("drafts become selectable when regenerating", async () => {
    renderWithProviders(<Harness regenerate />);
    await userEvent.click(screen.getByRole("checkbox", { name: "Select Bob Draft" }));
    expect(screen.getByTestId("selected")).toHaveTextContent("2");
    await userEvent.click(screen.getByRole("checkbox", { name: "Select all" }));
    expect(screen.getByTestId("selected")).toHaveTextContent("1,2");
  });
});
