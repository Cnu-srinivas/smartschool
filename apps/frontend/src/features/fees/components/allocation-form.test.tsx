import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { renderWithProviders } from "@/test/render";

import { addMoney, compareMoney, fromCents, toCents } from "../money";
import { AllocationForm, fineDue, type AllocationLine } from "./allocation-form";

function line(overrides: Partial<AllocationLine>): AllocationLine {
  return {
    id: 1,
    invoice_id: 10,
    kind: "fee",
    fee_type_id: 1,
    parent_line_id: null,
    description: "Tuition",
    amount: "1000.00",
    discount_amount: "0.00",
    paid_amount: "0.00",
    carried_forward_amount: "0.00",
    balance: "1000.00",
    due_date: "2026-01-10",
    fine_rule: { kind: "none" },
    accrued_fine: "0.00",
    is_overdue: false,
    invoice_title: "INV-000010 · Term 1",
    ...overrides,
  };
}

const TUITION = line({ id: 1, description: "Tuition", balance: "1000.00" });
const LAB = line({
  id: 2,
  description: "Lab",
  balance: "250.50",
  accrued_fine: "20.00",
  is_overdue: true,
});
const PAID = line({ id: 3, description: "Paid off", balance: "0.00" });
const LINES: AllocationLine[] = [
  TUITION,
  LAB,
  PAID,
  line({
    id: 4,
    kind: "fine",
    parent_line_id: 2,
    description: "Late fine: Lab",
    amount: "5.00",
    balance: "5.00",
  }),
];

describe("money helpers", () => {
  it("adds decimal strings exactly (no float drift)", () => {
    expect(addMoney("0.10", "0.20")).toBe("0.30");
    expect(addMoney("1000.00", "250.5", "0.01")).toBe("1250.51");
    expect(fromCents(toCents("-12.3"))).toBe("-12.30");
    expect(compareMoney("10.00", "9.99")).toBe(1);
  });

  it("fine due = accrued + unpaid posted fine lines", () => {
    expect(fineDue(LAB, LINES)).toBe("25.00");
    expect(fineDue(TUITION, LINES)).toBe("0.00");
  });
});

describe("AllocationForm", () => {
  it("hides settled lines and computes the total from selected lines", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn();
    renderWithProviders(<AllocationForm studentId={7} lines={LINES} onSubmit={onSubmit} />);

    expect(screen.queryByText("Paid off")).not.toBeInTheDocument();
    await user.click(screen.getByRole("checkbox", { name: "Select Tuition" }));
    const tuition = screen.getByRole("textbox", { name: "Amount for Tuition" });
    expect(tuition).toHaveValue("1000.00");
    await user.clear(tuition);
    await user.type(tuition, "400.10");
    await user.click(screen.getByRole("checkbox", { name: "Select Lab" }));
    await user.type(screen.getByRole("textbox", { name: "Fine for Lab" }), "20");

    expect(within(screen.getByTestId("allocation-total")).getByText(/670\.60/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Collect/ }));
    expect(onSubmit).toHaveBeenCalledWith({
      student_id: 7,
      method: "cash",
      reference: null,
      paid_on: null,
      note: null,
      expected_total: "670.60",
      allocations: [
        { line_id: 1, amount: "400.10", fine_amount: "0.00" },
        { line_id: 2, amount: "250.50", fine_amount: "20.00" },
      ],
    });
  });

  it("blocks over-allocation beyond balance and fine due", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn();
    renderWithProviders(<AllocationForm studentId={7} lines={LINES} onSubmit={onSubmit} />);

    await user.click(screen.getByRole("checkbox", { name: "Select Lab" }));
    const lab = screen.getByRole("textbox", { name: "Amount for Lab" });
    await user.clear(lab);
    await user.type(lab, "250.51");
    expect(screen.getByRole("alert")).toHaveTextContent("More than the balance");
    expect(screen.getByRole("button", { name: /Collect/ })).toBeDisabled();

    await user.clear(lab);
    await user.type(lab, "10");
    await user.type(screen.getByRole("textbox", { name: "Fine for Lab" }), "25.01");
    expect(screen.getByRole("alert")).toHaveTextContent("More than the fine due");
    expect(screen.getByRole("button", { name: /Collect/ })).toBeDisabled();
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("pays everything due with one click", async () => {
    const user = userEvent.setup();
    const onSubmit = vi.fn();
    renderWithProviders(<AllocationForm studentId={7} lines={LINES} onSubmit={onSubmit} />);
    await user.click(screen.getByRole("button", { name: "Select everything due" }));
    await user.click(screen.getByRole("button", { name: /Collect/ }));
    expect(onSubmit).toHaveBeenCalledWith(expect.objectContaining({ expected_total: "1280.50" }));
  });

  it("shows an empty message when nothing is due", () => {
    renderWithProviders(<AllocationForm studentId={7} lines={[PAID]} onSubmit={vi.fn()} />);
    expect(screen.getByText("Nothing is due for this student.")).toBeInTheDocument();
  });
});
