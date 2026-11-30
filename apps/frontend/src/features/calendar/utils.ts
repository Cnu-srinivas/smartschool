/**
 * Pure date helpers for the calendar views (unit-tested in utils.test.ts).
 *
 * Dates are ISO strings ("2026-10-10") handled in UTC so the browser's timezone never shifts a
 * day. Weekdays follow the backend convention 0 = Monday … 6 = Sunday (school `week_start_day`).
 */

import type { FeedItem } from "./schemas";

export type CalendarView = "month" | "week" | "agenda";

const DAY_MS = 86_400_000;
export const AGENDA_DAYS = 30;

function toUtc(iso: string): Date {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return new Date(Date.UTC(y ?? 1970, (m ?? 1) - 1, d ?? 1));
}

function toIso(date: Date): string {
  return date.toISOString().slice(0, 10);
}

export function addDays(iso: string, days: number): string {
  return toIso(new Date(toUtc(iso).getTime() + days * DAY_MS));
}

export function daysBetween(start: string, end: string): number {
  return Math.round((toUtc(end).getTime() - toUtc(start).getTime()) / DAY_MS);
}

/** Backend weekday (0 = Monday) of an ISO date. */
export function weekday(iso: string): number {
  return (toUtc(iso).getUTCDay() + 6) % 7;
}

/** First day of the week containing `iso`, for a week starting on `weekStart` (0 = Monday). */
export function startOfWeek(iso: string, weekStart: number): string {
  const offset = (weekday(iso) - (((weekStart % 7) + 7) % 7) + 7) % 7;
  return addDays(iso, -offset);
}

export function startOfMonth(iso: string): string {
  return `${iso.slice(0, 7)}-01`;
}

export function addMonths(iso: string, months: number): string {
  const date = toUtc(startOfMonth(iso));
  date.setUTCMonth(date.getUTCMonth() + months);
  return toIso(date);
}

/** The visible date range of a view around `anchor` (both ends inclusive). */
export function viewRange(
  view: CalendarView,
  anchor: string,
  weekStart: number,
): { start: string; end: string } {
  if (view === "week") {
    const start = startOfWeek(anchor, weekStart);
    return { start, end: addDays(start, 6) };
  }
  if (view === "agenda") return { start: anchor, end: addDays(anchor, AGENDA_DAYS - 1) };
  // Month: whole weeks covering the month (5 or 6 rows).
  const first = startOfMonth(anchor);
  const last = addDays(addMonths(anchor, 1), -1);
  const start = startOfWeek(first, weekStart);
  const end = addDays(startOfWeek(last, weekStart), 6);
  return { start, end };
}

/** Move the anchor one view-length back or forward. */
export function shiftAnchor(view: CalendarView, anchor: string, delta: number): string {
  if (view === "month") return addMonths(anchor, delta);
  if (view === "week") return addDays(anchor, delta * 7);
  return addDays(anchor, delta * AGENDA_DAYS);
}

/** Every ISO date in [start, end]. */
export function datesIn(start: string, end: string): string[] {
  const count = daysBetween(start, end) + 1;
  return Array.from({ length: Math.max(count, 0) }, (_, i) => addDays(start, i));
}

export function isOnDay(item: Pick<FeedItem, "start_date" | "end_date">, day: string): boolean {
  return item.start_date <= day && item.end_date >= day;
}

/** Holidays first, then all-day items, then timed ones by start time, then to-dos. */
export function sortItems<T extends FeedItem>(items: readonly T[]): T[] {
  const rank = (item: T) =>
    item.kind === "holiday" ? 0 : item.kind === "todo" ? 3 : item.start_time ? 2 : 1;
  return [...items].sort(
    (a, b) =>
      rank(a) - rank(b) ||
      (a.start_time ?? "").localeCompare(b.start_time ?? "") ||
      a.title.localeCompare(b.title),
  );
}

export function itemsOnDay<T extends FeedItem>(items: readonly T[], day: string): T[] {
  return sortItems(items.filter((item) => isOnDay(item, day)));
}

/** Days of the agenda that have something on them, with their items. */
export function agendaGroups<T extends FeedItem>(
  items: readonly T[],
  start: string,
  end: string,
): { date: string; items: T[] }[] {
  return datesIn(start, end)
    .map((date) => ({ date, items: itemsOnDay(items, date) }))
    .filter((group) => group.items.length > 0);
}

export function monthTitle(anchor: string, locale: string): string {
  return new Intl.DateTimeFormat(locale, {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  }).format(toUtc(anchor));
}

export function dayLabel(
  iso: string,
  locale: string,
  options: Intl.DateTimeFormatOptions = { weekday: "short", day: "numeric", month: "short" },
): string {
  return new Intl.DateTimeFormat(locale, { ...options, timeZone: "UTC" }).format(toUtc(iso));
}

/** Weekday names in display order, starting from `weekStart` (0 = Monday). */
export function weekdayNames(weekStart: number, locale: string, width: "short" | "long" = "short") {
  return Array.from({ length: 7 }, (_, i) => {
    const dow = (weekStart + i) % 7;
    // 2024-01-01 was a Monday.
    return new Intl.DateTimeFormat(locale, { weekday: width, timeZone: "UTC" }).format(
      new Date(Date.UTC(2024, 0, 1 + dow)),
    );
  });
}

export function todayIso(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

/** "09:30:00" → "09:30". */
export function shortTime(value: string | null | undefined): string {
  return value ? value.slice(0, 5) : "";
}
