/** Small pure helpers for the portal pages (unit-tested in utils.test.ts). */

/** "09:30:00" → "09:30". */
export function shortTime(value: string | null | undefined): string {
  if (!value) return "";
  const [h = "", m = ""] = value.split(":");
  return `${h.padStart(2, "0")}:${m.padStart(2, "0")}`;
}

/** Weekday name for the backend convention 0 = Monday … 6 = Sunday. */
export function weekdayName(dayOfWeek: number, locale: string, width: "long" | "short" = "long") {
  // 2024-01-01 was a Monday.
  const date = new Date(Date.UTC(2024, 0, 1 + dayOfWeek));
  return new Intl.DateTimeFormat(locale, { weekday: width, timeZone: "UTC" }).format(date);
}

/** The 7 weekdays ordered from the school's first day of the week. */
export function orderedWeekdays(weekStartDay: number): number[] {
  const start = ((weekStartDay % 7) + 7) % 7;
  return Array.from({ length: 7 }, (_, i) => (start + i) % 7);
}

/** Backend weekday (0 = Monday) of an ISO date ("2026-09-30"). */
export function isoWeekday(isoDate: string): number {
  const [y, m, d] = isoDate.split("-").map(Number);
  const js = new Date(Date.UTC(y ?? 1970, (m ?? 1) - 1, d ?? 1)).getUTCDay(); // 0 = Sunday
  return (js + 6) % 7;
}

/** Year/month arithmetic for the attendance month picker. */
export function shiftMonth(year: number, month: number, delta: number) {
  const index = year * 12 + (month - 1) + delta;
  return { year: Math.floor(index / 12), month: (index % 12) + 1 };
}

export function monthLabel(year: number, month: number, locale: string): string {
  return new Intl.DateTimeFormat(locale, {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  }).format(new Date(Date.UTC(year, month - 1, 1)));
}

/**
 * Calendar grid for a month: leading `null`s so the first day lands under its weekday column
 * (columns follow `orderedWeekdays(weekStartDay)`), then one cell per day.
 */
export function monthGrid<T extends { date: string }>(days: T[], weekStartDay: number) {
  const first = days[0];
  if (!first) return [] as (T | null)[];
  const offset = (isoWeekday(first.date) - weekStartDay + 7) % 7;
  const cells: (T | null)[] = [...Array<null>(offset).fill(null), ...days];
  while (cells.length % 7 !== 0) cells.push(null);
  return cells;
}

/** Idempotency key for one "Pay" click (retries of the same click reuse it). */
export function newIdempotencyKey(): string {
  const random =
    typeof crypto !== "undefined" && "randomUUID" in crypto
      ? crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
  return `portal-${random}`;
}

/** Human file size: 1536 → "1.5 KB". */
export function fileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  const units = ["KB", "MB", "GB"];
  let value = bytes / 1024;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value.toFixed(value < 10 ? 1 : 0)} ${units[unit]}`;
}
