"use client";

import {
  CalendarRange,
  ChevronLeft,
  ChevronRight,
  MessageSquare,
  Pencil,
  Plus,
  Trash2,
} from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { AsyncCombobox } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import type { StaffOption } from "@/features/academics/schemas";
import { Can, useCan } from "@/lib/permissions";

import { lessonPlanApi, useEntries, useLessonPlanMutation } from "../api";
import { addDays, weekStart, type LessonPlanEntry } from "../schemas";
import { EntryDetailSheet } from "./entry-detail-sheet";
import { EntryFormSheet } from "./entry-form-sheet";
import { ScopeFilters, shortTime } from "./shared";

function todayIso(): string {
  return new Date().toISOString().slice(0, 10);
}

/** Week navigation (Monday..Sunday) used by the staff and portal lesson plan views. */
export function WeekNav({ start, onChange }: { start: string; onChange: (start: string) => void }) {
  const t = useTranslations("lessonPlan");
  return (
    <div className="flex items-center gap-1">
      <Button
        variant="outline"
        size="icon"
        aria-label={t("previous_week")}
        onClick={() => onChange(addDays(start, -7))}
      >
        <ChevronLeft className="rtl:rotate-180" aria-hidden />
      </Button>
      <span className="min-w-48 text-center text-sm font-medium">
        <DateText value={start} /> – <DateText value={addDays(start, 6)} />
      </span>
      <Button
        variant="outline"
        size="icon"
        aria-label={t("next_week")}
        onClick={() => onChange(addDays(start, 7))}
      >
        <ChevronRight className="rtl:rotate-180" aria-hidden />
      </Button>
      <Button variant="ghost" size="sm" onClick={() => onChange(weekStart(todayIso()))}>
        {t("this_week")}
      </Button>
    </div>
  );
}

/** Groups items by ISO date, in date order. */
export function byDate<T extends { plan_date: string }>(items: readonly T[]): [string, T[]][] {
  const groups = new Map<string, T[]>();
  for (const item of items)
    groups.set(item.plan_date, [...(groups.get(item.plan_date) ?? []), item]);
  return [...groups.entries()].sort(([a], [b]) => a.localeCompare(b));
}

export function LessonPlanPage() {
  const t = useTranslations("lessonPlan");
  const tCommon = useTranslations("common");
  const can = useCan();
  const [scope, setScope] = useState<{ classSectionId?: number; subjectId?: number }>({});
  const [staffId, setStaffId] = useState<number | null>(null);
  const [start, setStart] = useState(() => weekStart(todayIso()));
  const query = useEntries({
    size: 200,
    class_section_id: scope.classSectionId,
    subject_id: scope.subjectId,
    staff_id: staffId ?? undefined,
    date_from: start,
    date_to: addDays(start, 6),
  });
  const [editing, setEditing] = useState<LessonPlanEntry | null | undefined>(undefined);
  const [viewing, setViewing] = useState<number | null>(null);
  const [deleting, setDeleting] = useState<LessonPlanEntry | null>(null);
  const remove = useLessonPlanMutation((id: number) => lessonPlanApi.deleteEntry(id));

  return (
    <RequirePermission perm="lesson_plan:view">
      <PageHeader
        title={t("manage_lesson_plan")}
        description={t("manage_description")}
        actions={
          <Can perm="lesson_plan:add">
            <Button onClick={() => setEditing(null)}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("create_plan")}
            </Button>
          </Can>
        }
      />
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <ScopeFilters
          classSectionId={scope.classSectionId}
          subjectId={scope.subjectId}
          onChange={setScope}
        />
        <div className="w-full sm:w-56">
          <AsyncCombobox<StaffOption>
            endpoint="/lesson-plan/staff-options"
            toOption={(s) => ({ value: s.id, label: s.full_name, description: s.employee_id })}
            value={staffId}
            onChange={(v) => setStaffId(typeof v === "number" ? v : null)}
            placeholder={t("all_teachers")}
            aria-label={t("teacher")}
          />
        </div>
        <div className="ms-auto">
          <WeekNav start={start} onChange={setStart} />
        </div>
      </div>
      {query.isPending ? (
        <Skeleton className="h-64 w-full" />
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : query.data.items.length === 0 ? (
        <EmptyState icon={CalendarRange} title={t("no_plans")} description={t("no_plans_hint")} />
      ) : (
        <div className="space-y-4">
          {byDate(query.data.items).map(([date, entries]) => (
            <section key={date} className="space-y-2">
              <h2 className="text-sm font-semibold">
                <DateText value={date} />
              </h2>
              {entries.map((entry) => (
                <Card key={entry.id} className="gap-2 py-3">
                  <CardContent className="flex flex-wrap items-center justify-between gap-2">
                    <button
                      type="button"
                      className="min-w-0 text-start"
                      onClick={() => setViewing(entry.id)}
                    >
                      <p className="font-medium hover:underline">
                        {shortTime(entry.time_from)}–{shortTime(entry.time_to)} ·{" "}
                        {entry.lesson_name} — {entry.topic_name}
                      </p>
                      <p className="text-sm text-muted-foreground">
                        {entry.class_section.label} · {entry.subject.name}
                        {entry.staff ? ` · ${entry.staff.name}` : ""}
                      </p>
                    </button>
                    <div className="flex items-center gap-1">
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => setViewing(entry.id)}
                        aria-label={t("comments_count", { count: entry.comments_count })}
                      >
                        <MessageSquare aria-hidden />
                        {entry.comments_count}
                      </Button>
                      {can("lesson_plan:edit") ? (
                        <>
                          <Button
                            variant="ghost"
                            size="icon"
                            aria-label={tCommon("edit")}
                            onClick={() => setEditing(entry)}
                          >
                            <Pencil aria-hidden />
                          </Button>
                          <Button
                            variant="ghost"
                            size="icon"
                            aria-label={tCommon("delete")}
                            onClick={() => setDeleting(entry)}
                          >
                            <Trash2 aria-hidden />
                          </Button>
                        </>
                      ) : null}
                    </div>
                  </CardContent>
                </Card>
              ))}
            </section>
          ))}
        </div>
      )}
      <EntryFormSheet
        open={editing !== undefined}
        entry={editing ?? null}
        defaults={{ classSectionId: scope.classSectionId, subjectId: scope.subjectId }}
        onOpenChange={(open) => !open && setEditing(undefined)}
      />
      <EntryDetailSheet entryId={viewing} onOpenChange={(open) => !open && setViewing(null)} />
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_plan_title")}
          description={t("delete_plan_description")}
          confirmLabel={tCommon("delete")}
          destructive
          pending={remove.isPending}
          onConfirm={() =>
            remove.mutate(deleting.id, {
              onSuccess: () => {
                toast.success(t("plan_deleted"));
                setDeleting(null);
              },
            })
          }
        />
      ) : null}
    </RequirePermission>
  );
}
