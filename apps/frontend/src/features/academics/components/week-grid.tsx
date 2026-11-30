"use client";

import { useTranslations } from "next-intl";

import { EmptyState } from "@/components/empty-state";

import { WEEK_DAYS, hhmm, type TimetableEntry } from "../schemas";

interface WeekGridProps {
  entries: readonly TimetableEntry[];
  /** "class" shows the teacher; "teacher" shows the class-section. */
  mode: "class" | "teacher";
}

/** Read-only weekly timetable: one column per day that has periods. */
export function WeekGrid({ entries, mode }: WeekGridProps) {
  const t = useTranslations("academics");
  if (entries.length === 0) return <EmptyState title={t("no_periods")} />;
  const days = WEEK_DAYS.filter((d) => entries.some((e) => e.day_of_week === d));
  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6" role="list">
      {days.map((day) => (
        <section
          key={day}
          className="rounded-lg border"
          role="listitem"
          aria-label={t(`day_${day}`)}
        >
          <h3 className="border-b bg-muted/50 px-3 py-2 text-sm font-medium">{t(`day_${day}`)}</h3>
          <ul className="divide-y">
            {entries
              .filter((e) => e.day_of_week === day)
              .sort((a, b) => a.start_time.localeCompare(b.start_time))
              .map((e) => (
                <li key={e.id} className="space-y-0.5 px-3 py-2 text-sm">
                  <p className="font-medium tabular-nums" dir="ltr">
                    {hhmm(e.start_time)}–{hhmm(e.end_time)}
                  </p>
                  <p>{e.subject.name}</p>
                  <p className="text-muted-foreground">
                    {mode === "class"
                      ? (e.staff?.full_name ?? t("no_teacher"))
                      : e.class_section.label}
                    {e.room ? ` · ${t("room")} ${e.room}` : ""}
                  </p>
                </li>
              ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
