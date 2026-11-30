import { format as formatFn, isValid, parseISO } from "date-fns";

export const DEFAULT_DATE_FORMAT = "dd/MM/yyyy";
export const DEFAULT_CURRENCY = "USD";

export interface MoneyFormatOptions {
  /** ISO 4217 code from school settings, e.g. "USD", "INR". */
  currency?: string;
  /** BCP 47 locale for grouping/decimal separators. */
  locale?: string;
  /** Override the currency symbol (school settings may define a custom one). */
  symbol?: string | null;
  /** Where to place a custom symbol. */
  symbolPlacement?: "before" | "after";
}

const DECIMAL_RE = /^-?\d+(\.\d+)?$/;

/**
 * Formats a decimal string ("1250.00") as money. Money travels as strings to avoid
 * float drift; Intl.NumberFormat accepts numeric strings and keeps full precision.
 */
export function formatMoney(
  value: string | number | null | undefined,
  {
    currency = DEFAULT_CURRENCY,
    locale = "en",
    symbol,
    symbolPlacement = "before",
  }: MoneyFormatOptions = {},
): string {
  if (value === null || value === undefined || value === "") return "";
  const raw = typeof value === "number" ? value.toFixed(2) : value.trim();
  if (!DECIMAL_RE.test(raw)) return String(value);
  const numeric = raw as `${number}`;

  if (symbol) {
    const amount = new Intl.NumberFormat(locale, {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(numeric);
    return symbolPlacement === "after" ? `${amount} ${symbol}` : `${symbol}${amount}`;
  }

  try {
    return new Intl.NumberFormat(locale, { style: "currency", currency }).format(numeric);
  } catch {
    return `${currency} ${numeric}`;
  }
}

function toDate(value: string | Date): Date | null {
  const date = typeof value === "string" ? parseISO(value) : value;
  return isValid(date) ? date : null;
}

/** Formats an ISO date/datetime with the school's date-fns pattern (e.g. "dd/MM/yyyy"). */
export function formatDate(
  value: string | Date | null | undefined,
  pattern: string = DEFAULT_DATE_FORMAT,
): string {
  if (!value) return "";
  const date = toDate(value);
  return date ? formatFn(date, pattern) : String(value);
}

export function formatDateTime(
  value: string | Date | null | undefined,
  pattern: string = DEFAULT_DATE_FORMAT,
): string {
  return formatDate(value, `${pattern} HH:mm`);
}

/** Serialises a Date to an ISO calendar date ("2025-06-01") for the API. */
export function toIsoDate(date: Date): string {
  return formatFn(date, "yyyy-MM-dd");
}
