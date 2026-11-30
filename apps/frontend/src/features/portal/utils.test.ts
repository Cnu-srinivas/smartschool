import { describe, expect, it } from "vitest";

import { lineStatus, offlineTotal, safeRedirectUrl, selectionTotal, verifyParams } from "./fees";
import type { InvoiceLine } from "./schemas";
import { fileSize, isoWeekday, monthGrid, orderedWeekdays, shiftMonth, shortTime } from "./utils";

function line(id: number, over: Partial<InvoiceLine> = {}): InvoiceLine {
  return {
    id,
    invoice_id: 1,
    kind: "fee",
    fee_type_id: 1,
    parent_line_id: null,
    description: `Line ${id}`,
    amount: "100.00",
    discount_amount: "0.00",
    paid_amount: "0.00",
    carried_forward_amount: "0.00",
    balance: "100.00",
    due_date: "2026-10-01",
    accrued_fine: "0.00",
    is_overdue: false,
    ...over,
  };
}

describe("portal utils", () => {
  it("formats times and months", () => {
    expect(shortTime("09:30:00")).toBe("09:30");
    expect(shortTime(null)).toBe("");
    expect(shiftMonth(2026, 1, -1)).toEqual({ year: 2025, month: 12 });
    expect(shiftMonth(2026, 12, 1)).toEqual({ year: 2027, month: 1 });
    expect(fileSize(1536)).toBe("1.5 KB");
  });

  it("orders weekdays from the school's first day", () => {
    expect(orderedWeekdays(0)).toEqual([0, 1, 2, 3, 4, 5, 6]);
    expect(orderedWeekdays(6)).toEqual([6, 0, 1, 2, 3, 4, 5]);
    expect(isoWeekday("2026-09-28")).toBe(0); // a Monday
  });

  it("pads the month grid so day 1 sits under its weekday", () => {
    // September 2026 starts on a Tuesday.
    const days = Array.from({ length: 30 }, (_, i) => ({
      date: `2026-09-${String(i + 1).padStart(2, "0")}`,
    }));
    const monday = monthGrid(days, 0);
    expect(monday[0]).toBeNull();
    expect(monday[1]?.date).toBe("2026-09-01");
    expect(monday.length % 7).toBe(0);
    const sunday = monthGrid(days, 6);
    expect(sunday.slice(0, 2)).toEqual([null, null]);
  });
});

describe("portal fee helpers", () => {
  it("derives line status", () => {
    expect(lineStatus(line(1, { balance: "0.00", paid_amount: "100.00" }))).toBe("paid");
    expect(lineStatus(line(2, { is_overdue: true }))).toBe("overdue");
    expect(lineStatus(line(3, { paid_amount: "40.00", balance: "60.00" }))).toBe("partial");
    expect(lineStatus(line(4))).toBe("unpaid");
  });

  it("sums selections exactly, with or without fines", () => {
    const lines = [
      line(1, { balance: "0.10", accrued_fine: "0.20" }),
      line(2, { balance: "0.20" }),
    ];
    expect(selectionTotal(lines, new Set([1, 2]), false)).toBe("0.30");
    expect(selectionTotal(lines, new Set([1, 2]), true)).toBe("0.50");
    expect(selectionTotal(lines, new Set([2]), true)).toBe("0.20");
  });

  it("validates offline allocations against balances", () => {
    const lines = [line(1), line(2, { balance: "50.00" })];
    expect(offlineTotal(lines, { 1: "100", 2: "25.50" })).toEqual({ total: "125.50", invalid: [] });
    expect(offlineTotal(lines, { 1: "100.01", 2: "abc" }).invalid).toEqual([1, 2]);
    expect(offlineTotal(lines, { 1: "", 2: "0" }).invalid).toEqual([2]);
  });

  it("only forwards known provider parameters and follows http(s) redirects only", () => {
    const params = new URLSearchParams({
      ref: "pi-1",
      session_id: "cs_1",
      status: "succeeded",
      token: "PAY-1",
    });
    expect(verifyParams(params)).toEqual({ session_id: "cs_1", token: "PAY-1" });
    expect(safeRedirectUrl("https://checkout.stripe.com/c/1")).toBe(
      "https://checkout.stripe.com/c/1",
    );
    expect(safeRedirectUrl("javascript:alert(1)")).toBeNull();
    expect(safeRedirectUrl(null)).toBeNull();
  });
});
