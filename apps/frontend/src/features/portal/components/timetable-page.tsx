"use client";

import { CalendarDays, Clock, MapPin, User } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";

import { EmptyState } from "@/components/empty-state";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";

import { usePortalTimetable } from "../api";
import type { PortalTimetable, PortalTimetableEntry } from "../schemas";
import { orderedWeekdays, shortTime, weekdayName } from "../utils";
import { PortalErrorState, PortalSection, SectionSkeleton } from "./portal-section";

function todayWeekday(): number {
  return (new Date().getDay() + 6) % 7; // JS Sunday = 0 → backend Monday = 0
}

function Period({ entry }: { entry: PortalTimetableEntry }) {
  return (
    <li className="space-y-1 rounded-md border bg-card p-3 text-sm">
      <p className="font-medium">
        {entry.subject_name}
        {entry.subject_code ? (
          <span className="ms-1 text-xs text-muted-foreground">({entry.subject_code})</span>
        ) : null}
      </p>
      <p className="flex items-center gap-1 text-xs text-muted-foreground" dir="ltr">
        <Clock className="size-3" aria-hidden />
        {shortTime(entry.start_time)}–{shortTime(entry.end_time)}
      </p>
      {entry.teacher_name ? (
        <p className="flex items-center gap-1 text-xs text-muted-foreground">
          <User className="size-3" aria-hidden />
          {entry.teacher_name}
        </p>
      ) : null}
      {entry.room ? (
        <p className="flex items-center gap-1 text-xs text-muted-foreground">
          <MapPin className="size-3" aria-hidden />
          {entry.room}
        </p>
      ) : null}
    </li>
  );
}

function WeekView({ data }: { data: PortalTimetable }) {
  const t = useTranslations("portal.timetable");
  const locale = useLocale();
  const today = todayWeekday();
  const byDay = new Map<number, PortalTimetableEntry[]>();
  for (const entry of data.entries) {
    byDay.set(entry.day_of_week, [...(byDay.get(entry.day_of_week) ?? []), entry]);
  }
  // Show the school week: every day that has periods (always at least Mon–Fri order).
  const days = orderedWeekdays(data.week_start_day).filter((d) => byDay.has(d));

  return (
    <div className="grid gap-4 md:grid-cols-2 xl:auto-cols-fr xl:grid-flow-col xl:grid-cols-none">
      {days.map((day) => (
        <Card
          key={day}
          className={cn("gap-3 py-4", day === today && "ring-2 ring-primary")}
          aria-current={day === today ? "date" : undefined}
        >
          <CardHeader className="flex flex-row items-center justify-between gap-2">
            <CardTitle className="text-base">{weekdayName(day, locale)}</CardTitle>
            {day === today ? <Badge variant="secondary">{t("today")}</Badge> : null}
          </CardHeader>
          <CardContent>
            <ul className="space-y-2">
              {(byDay.get(day) ?? []).map((entry) => (
                <Period key={entry.id} entry={entry} />
              ))}
            </ul>
          </CardContent>
        </Card>
      ))}
    </div>
  );
}

function TimetableContent({ studentId }: { studentId: number }) {
  const t = useTranslations("portal.timetable");
  const query = usePortalTimetable(studentId);
  if (query.isPending) return <SectionSkeleton rows={3} />;
  if (query.isError)
    return <PortalErrorState error={query.error} onRetry={() => void query.refetch()} />;
  if (query.data.entries.length === 0)
    return (
      <EmptyState
        icon={CalendarDays}
        title={t("empty")}
        description={query.data.class_section_label ? t("empty_hint") : t("not_enrolled")}
      />
    );
  return (
    <div className="space-y-3">
      {query.data.class_section_label ? (
        <p className="text-sm text-muted-foreground">{query.data.class_section_label}</p>
      ) : null}
      <WeekView data={query.data} />
    </div>
  );
}

export function PortalTimetablePage() {
  const t = useTranslations("portal");
  return (
    <PortalSection title={t("nav.timetable")} feature="class_timetable" module="academics">
      {(studentId) => <TimetableContent studentId={studentId} />}
    </PortalSection>
  );
}
