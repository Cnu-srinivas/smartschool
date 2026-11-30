"use client";

import { useLocale, useTranslations } from "next-intl";
import { useMemo } from "react";

import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";

export interface YearMonth {
  year: number;
  month: number;
}

export function currentYearMonth(): YearMonth {
  const now = new Date();
  return { year: now.getFullYear(), month: now.getMonth() + 1 };
}

export function useMonthName() {
  const locale = useLocale();
  return useMemo(() => {
    const fmt = new Intl.DateTimeFormat(locale, { month: "long", timeZone: "UTC" });
    return (month: number) => fmt.format(new Date(Date.UTC(2000, month - 1, 1)));
  }, [locale]);
}

export function MonthPicker({
  value,
  onChange,
  allowAllMonths = false,
}: {
  value: { year: number; month: number | null };
  onChange: (value: { year: number; month: number | null }) => void;
  allowAllMonths?: boolean;
}) {
  const t = useTranslations("hr");
  const monthName = useMonthName();
  const thisYear = new Date().getFullYear();
  const years = Array.from({ length: 7 }, (_, i) => thisYear + 1 - i);
  return (
    <div className="flex gap-2">
      <Select
        value={value.month === null ? "all" : String(value.month)}
        onValueChange={(m) => onChange({ ...value, month: m === "all" ? null : Number(m) })}
      >
        <SelectTrigger className="w-40" aria-label={t("month")}>
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {allowAllMonths ? <SelectItem value="all">{t("all_months")}</SelectItem> : null}
          {Array.from({ length: 12 }, (_, i) => i + 1).map((m) => (
            <SelectItem key={m} value={String(m)}>
              {monthName(m)}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <Select
        value={String(value.year)}
        onValueChange={(y) => onChange({ ...value, year: Number(y) })}
      >
        <SelectTrigger className="w-28" aria-label={t("year")}>
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {years.map((y) => (
            <SelectItem key={y} value={String(y)}>
              {y}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );
}
