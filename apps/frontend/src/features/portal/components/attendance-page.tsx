"use client";

import { ChevronLeft, ChevronRight } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import Link from "next/link";
import { useMemo, useState } from "react";

import { EmptyState } from "@/components/empty-state";
import { StatCard } from "@/components/stat-card";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { usePublicSettings } from "@/features/settings/api";
import { cn } from "@/lib/utils";

import { usePortalAttendance } from "../api";
import type { AttendanceDay, PortalAttendanceMonth } from "../schemas";
import { monthGrid, monthLabel, orderedWeekdays, shiftMonth, weekdayName } from "../utils";
import {
  PortalErrorState,
  PortalSection,
  SectionSkeleton,
  usePortalFeature,
} from "./portal-section";

/** Colours by attendance type code (custom codes fall back to neutral). */
const TYPE_TONES: Record<string, string> = {
  present: "bg-emerald-500/15 text-emerald-800 dark:text-emerald-300",
  late: "bg-amber-500/20 text-amber-800 dark:text-amber-300",
  half_day: "bg-amber-500/20 text-amber-800 dark:text-amber-300",
  absent: "bg-destructive/15 text-destructive",
  leave: "bg-violet-500/15 text-violet-800 dark:text-violet-300",
  holiday: "bg-sky-500/15 text-sky-800 dark:text-sky-300",
};
const NEUTRAL = "bg-muted text-muted-foreground";

function todayParts() {
  const now = new Date();
  return { year: now.getFullYear(), month: now.getMonth() + 1 };
}

function dayNumber(iso: string): number {
  return Number(iso.slice(8, 10));
}

function MonthCalendar({ data }: { data: PortalAttendanceMonth }) {
  const t = useTranslations("portal.attendance");
  const locale = useLocale();
  const { data: settings } = usePublicSettings();
  const weekStart = settings?.week_start_day ?? 0;
  const codeByShort = useMemo(
    () => new Map(data.types.map((type) => [type.short_code, type])),
    [data.types],
  );
  const cells = monthGrid(
    data.days.map((day, i) => ({ ...day, mark: data.marks[i] ?? null })),
    weekStart,
  );

  const describe = (day: AttendanceDay & { mark: string | null }) => {
    const type = day.mark ? codeByShort.get(day.mark) : undefined;
    if (type) return type.name;
    if (day.is_holiday) return day.holiday_name ?? t("holiday");
    if (day.is_weekly_off) return t("weekly_off");
    return t("not_marked");
  };

  return (
    <div role="table" aria-label={monthLabel(data.year, data.month, locale)} className="space-y-1">
      <div role="row" className="grid grid-cols-7 gap-1">
        {orderedWeekdays(weekStart).map((dow) => (
          <div
            role="columnheader"
            key={dow}
            className="py-1 text-center text-xs font-medium text-muted-foreground"
          >
            <abbr title={weekdayName(dow, locale)} className="no-underline">
              {weekdayName(dow, locale, "short")}
            </abbr>
          </div>
        ))}
      </div>
      {Array.from({ length: cells.length / 7 }, (_, week) => (
        <div role="row" key={week} className="grid grid-cols-7 gap-1">
          {cells.slice(week * 7, week * 7 + 7).map((day, i) => {
            if (!day) return <div role="cell" key={`e${i}`} aria-hidden />;
            const type = day.mark ? codeByShort.get(day.mark) : undefined;
            const tone = type
              ? (TYPE_TONES[type.code] ?? NEUTRAL)
              : day.is_holiday || day.is_weekly_off
                ? "bg-muted/60 text-muted-foreground"
                : "";
            const label = describe(day);
            return (
              <div
                role="cell"
                key={day.date}
                aria-label={`${dayNumber(day.date)}: ${label}`}
                title={label}
                className={cn(
                  "flex aspect-square min-h-10 flex-col items-center justify-center rounded-md border text-xs sm:text-sm",
                  tone,
                )}
              >
                <span className="font-medium tabular-nums">{dayNumber(day.date)}</span>
                <span className="text-[10px] leading-none sm:text-xs" aria-hidden>
                  {day.mark ?? (day.is_holiday ? "H" : "")}
                </span>
              </div>
            );
          })}
        </div>
      ))}
    </div>
  );
}

function AttendanceContent({ studentId }: { studentId: number }) {
  const t = useTranslations("portal.attendance");
  const locale = useLocale();
  const [{ year, month }, setMonth] = useState(todayParts);
  const query = usePortalAttendance(studentId, year, month);
  const current = todayParts();
  const isCurrentMonth = year === current.year && month === current.month;
  const move = (delta: number) => setMonth(shiftMonth(year, month, delta));
  const data = query.data;

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-2">
        <Button
          variant="outline"
          size="icon"
          aria-label={t("previous_month")}
          onClick={() => move(-1)}
        >
          <ChevronLeft className="rtl:rotate-180" aria-hidden />
        </Button>
        <h2 className="text-lg font-semibold" aria-live="polite">
          {monthLabel(year, month, locale)}
        </h2>
        <Button
          variant="outline"
          size="icon"
          aria-label={t("next_month")}
          onClick={() => move(1)}
          disabled={isCurrentMonth}
        >
          <ChevronRight className="rtl:rotate-180" aria-hidden />
        </Button>
      </div>

      {query.isPending ? (
        <SectionSkeleton rows={3} />
      ) : query.isError ? (
        <PortalErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : data ? (
        <>
          <section aria-label={t("summary")} className="grid gap-4 sm:grid-cols-3">
            <StatCard
              label={t("percentage")}
              value={data.percentage !== null ? `${data.percentage}%` : "—"}
            />
            <StatCard label={t("present_days")} value={data.present_days} />
            <StatCard label={t("working_days")} value={data.working_days} />
          </section>
          <div className="grid gap-4 lg:grid-cols-[2fr_1fr]">
            <Card>
              <CardContent className={cn(query.isFetching && "opacity-60")}>
                <MonthCalendar data={data} />
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle className="text-base">{t("legend")}</CardTitle>
              </CardHeader>
              <CardContent>
                {data.types.length === 0 ? (
                  <EmptyState title={t("no_types")} />
                ) : (
                  <ul className="space-y-2">
                    {data.types.map((type) => (
                      <li key={type.id} className="flex items-center justify-between gap-2 text-sm">
                        <span className="flex items-center gap-2">
                          <span
                            className={cn(
                              "inline-flex size-7 items-center justify-center rounded text-xs font-medium",
                              TYPE_TONES[type.code] ?? NEUTRAL,
                            )}
                            aria-hidden
                          >
                            {type.short_code}
                          </span>
                          {type.name}
                        </span>
                        <span className="text-muted-foreground tabular-nums">
                          {data.counts[type.code] ?? 0}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </CardContent>
            </Card>
          </div>
        </>
      ) : null}
    </div>
  );
}

export function PortalAttendancePage() {
  const t = useTranslations("portal");
  const leaveEnabled = usePortalFeature("apply_leave", "student_attendance");
  return (
    <PortalSection
      title={t("nav.attendance")}
      feature="attendance"
      module="student_attendance"
      actions={
        leaveEnabled ? (
          <Button asChild variant="outline">
            <Link href="/portal/leave">{t("leave.apply")}</Link>
          </Button>
        ) : null
      }
    >
      {(studentId) => <AttendanceContent studentId={studentId} />}
    </PortalSection>
  );
}
