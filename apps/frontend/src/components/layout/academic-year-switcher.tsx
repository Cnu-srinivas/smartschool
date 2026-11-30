"use client";

import { CalendarRange } from "lucide-react";
import { useTranslations } from "next-intl";

import { Badge } from "@/components/ui/badge";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useAcademicYearOptions } from "@/features/academic-years/api";
import { useAcademicYear } from "@/lib/academic-year";
import { useMe } from "@/lib/auth/auth-provider";
import { hasAnyPermission } from "@/lib/permissions";

/** Top-bar academic year picker; the choice is sent as X-Academic-Year on every request. */
export function AcademicYearSwitcher() {
  const t = useTranslations("shell");
  const me = useMe();
  const { academicYearId, isOverridden, setAcademicYearId } = useAcademicYear();
  // Listing needs academic_year:view or the "quick session change" permission.
  const canSwitch = hasAnyPermission(me, ["academic_year:view", "academic_year_switch:view"]);
  const { data: years } = useAcademicYearOptions(canSwitch);

  if (!canSwitch) {
    return me.academic_year ? (
      <Badge variant="outline" className="gap-1">
        <CalendarRange className="size-3" aria-hidden />
        {me.academic_year.name}
      </Badge>
    ) : null;
  }
  const options = (years ?? []).filter((year) => year.is_active || year.id === academicYearId);
  if (options.length === 0) return null;

  return (
    <div className="flex items-center gap-2">
      <Select
        value={academicYearId === null ? undefined : String(academicYearId)}
        onValueChange={(value) => setAcademicYearId(Number(value))}
      >
        <SelectTrigger size="sm" className="w-auto min-w-36" aria-label={t("academic_year")}>
          <CalendarRange aria-hidden />
          <SelectValue placeholder={t("academic_year")} />
        </SelectTrigger>
        <SelectContent align="end">
          {options.map((year) => (
            <SelectItem key={year.id} value={String(year.id)}>
              {year.name}
              {year.is_current ? ` · ${t("current")}` : ""}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      {isOverridden ? (
        <Badge
          variant="outline"
          className="hidden border-amber-500/50 text-amber-700 lg:inline-flex dark:text-amber-400"
        >
          {t("viewing_other_year")}
        </Badge>
      ) : null}
    </div>
  );
}
