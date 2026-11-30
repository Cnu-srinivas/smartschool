/**
 * Fee helpers for the portal (pure; unit-tested). Totals here are UI hints only: the server
 * computes every amount it charges or records.
 */
import { addMoney, compareMoney, isPositive, toCents } from "@/features/fees/money";

import type { Checkout, CheckoutVerify, InvoiceLine, StudentFeeAccount } from "./schemas";

export type LineStatus = "paid" | "overdue" | "partial" | "unpaid";

export function lineStatus(line: InvoiceLine): LineStatus {
  if (!isPositive(line.balance)) return "paid";
  if (line.is_overdue) return "overdue";
  if (isPositive(line.paid_amount) || isPositive(line.discount_amount)) return "partial";
  return "unpaid";
}

/** Lines that can still be paid (positive balance or an accrued fine). */
export function payableLines(account: StudentFeeAccount): InvoiceLine[] {
  return account.invoices
    .filter((invoice) => invoice.status === "active")
    .flatMap((invoice) => invoice.lines)
    .filter((line) => isPositive(line.balance) || isPositive(line.accrued_fine));
}

/** Sum of balances (+ accrued fines when `withFines`) of the selected lines. */
export function selectionTotal(
  lines: readonly InvoiceLine[],
  selected: ReadonlySet<number>,
  withFines: boolean,
): string {
  return addMoney(
    ...lines
      .filter((line) => selected.has(line.id))
      .flatMap((line) => [line.balance, withFines ? line.accrued_fine : "0"]),
  );
}

export function overdueTotal(account: StudentFeeAccount): string {
  return addMoney(
    ...payableLines(account)
      .filter((l) => l.is_overdue)
      .map((l) => l.balance),
  );
}

/** Validates an offline allocation: each amount 0 < a ≤ balance; returns the total or null. */
export function offlineTotal(
  lines: readonly InvoiceLine[],
  amounts: Readonly<Record<number, string>>,
): { total: string; invalid: number[] } {
  const invalid: number[] = [];
  const used: string[] = [];
  for (const line of lines) {
    const raw = (amounts[line.id] ?? "").trim();
    if (!raw) continue;
    if (
      !/^\d+(\.\d{1,2})?$/.test(raw) ||
      toCents(raw) <= 0n ||
      compareMoney(raw, line.balance) > 0
    ) {
      invalid.push(line.id);
      continue;
    }
    used.push(raw);
  }
  return { total: addMoney(...used), invalid };
}

export const TERMINAL_STATUSES: ReadonlySet<Checkout["status"]> = new Set([
  "succeeded",
  "failed",
  "expired",
]);

const VERIFY_KEYS: readonly (keyof CheckoutVerify)[] = [
  "session_id",
  "razorpay_order_id",
  "razorpay_payment_id",
  "razorpay_signature",
  "token",
  "order_id",
];

/**
 * Picks the provider return parameters from the return URL. They are only *forwarded* to
 * the server's verify endpoint (which checks them with the provider); the page never
 * decides the outcome from them.
 */
export function verifyParams(search: URLSearchParams): CheckoutVerify {
  const body: CheckoutVerify = {};
  for (const key of VERIFY_KEYS) {
    const value = search.get(key);
    if (value && value.length <= 200) body[key] = value;
  }
  return body;
}

/** Only follow http(s) provider redirects (never `javascript:` and friends). */
export function safeRedirectUrl(url: string | null): string | null {
  if (!url) return null;
  try {
    const parsed = new URL(url);
    return parsed.protocol === "https:" || parsed.protocol === "http:" ? parsed.toString() : null;
  } catch {
    return null;
  }
}
