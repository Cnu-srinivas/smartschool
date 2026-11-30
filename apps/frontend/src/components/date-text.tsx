"use client";

import { useFormatters } from "@/lib/use-formatters";

interface DateTextProps {
  value: string | Date | null | undefined;
  withTime?: boolean;
  className?: string;
}

/** Renders an ISO date in the school's date format inside a semantic <time>. */
export function DateText({ value, withTime = false, className }: DateTextProps) {
  const { date, dateTime } = useFormatters();
  if (!value) return null;
  const iso = typeof value === "string" ? value : value.toISOString();
  return (
    <time dateTime={iso} className={className}>
      {withTime ? dateTime(value) : date(value)}
    </time>
  );
}
