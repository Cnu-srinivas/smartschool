"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2, Plus, Save, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useFieldArray, useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";

import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Form } from "@/components/ui/form";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { isApiError } from "@/lib/api-client";
import { usePermission } from "@/lib/permissions";

import {
  academicsApi,
  useAcademicsMutation,
  useClassTimetable,
  useTimetableSubjects,
} from "../api";
import {
  WEEK_DAYS,
  findOverlaps,
  hhmm,
  timetableRowSchema,
  type Timetable,
  type TimetableConflict,
  type TimetableRow,
} from "../schemas";
import { ClassSectionPicker, StaffPicker } from "./pickers";
import { WeekGrid } from "./week-grid";

const formSchema = z.object({ rows: z.array(timetableRowSchema) });
type FormValues = z.infer<typeof formSchema>;

function toRows(data: Timetable): TimetableRow[] {
  return data.entries.map((e) => ({
    id: e.id,
    day_of_week: e.day_of_week,
    start_time: hhmm(e.start_time),
    end_time: hhmm(e.end_time),
    subject_id: e.subject.id,
    staff_id: e.staff?.id ?? null,
    room: e.room ?? "",
  }));
}

function TimetableEditor({ classSectionId, data }: { classSectionId: number; data: Timetable }) {
  const t = useTranslations("academics");
  const subjects = useTimetableSubjects(classSectionId);
  const [conflicts, setConflicts] = useState<TimetableConflict[]>([]);
  const staffNames = useMemo(
    () =>
      new Map(
        data.entries.flatMap((e) => (e.staff ? [[e.staff.id, e.staff.full_name] as const] : [])),
      ),
    [data],
  );
  const form = useForm<FormValues>({
    resolver: zodResolver(formSchema),
    defaultValues: { rows: toRows(data) },
  });
  const { fields, append, remove } = useFieldArray({ control: form.control, name: "rows" });
  const save = useAcademicsMutation((rows: TimetableRow[]) =>
    academicsApi.saveTimetable(
      classSectionId,
      rows.map((r) => ({ ...r, room: r.room || null })),
    ),
  );

  useEffect(() => {
    form.reset({ rows: toRows(data) });
    setConflicts([]);
  }, [data, form]);

  const rows = form.watch("rows");
  const overlaps = new Set(findOverlaps(rows));

  const addRow = (day: number) => {
    const sameDay = rows.filter((r) => r.day_of_week === day);
    const last =
      sameDay
        .map((r) => r.end_time)
        .sort()
        .at(-1) ?? "08:00";
    const [h = 8, m = 0] = last.split(":").map(Number);
    const total = Math.min(h * 60 + m + 45, 23 * 60 + 59);
    const end = `${String(Math.floor(total / 60)).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;
    append({
      id: null,
      day_of_week: day,
      start_time: last,
      end_time: end,
      subject_id: subjects.data?.[0]?.id ?? 0,
      staff_id: null,
      room: "",
    });
  };

  const onSubmit = (values: FormValues) => {
    setConflicts([]);
    save.mutate(values.rows, {
      onSuccess: () => toast.success(t("timetable_saved")),
      onError: (error) => {
        if (isApiError(error) && error.code === "timetable_conflict") {
          const details = error.details as { conflicts?: TimetableConflict[] } | null;
          setConflicts(details?.conflicts ?? []);
        }
      },
    });
  };

  const conflictFor = (index: number) => conflicts.find((c) => c.index === index);
  const subjectOptions = subjects.data ?? [];

  return (
    <Form {...form}>
      <form onSubmit={form.handleSubmit(onSubmit)} noValidate className="space-y-4">
        {conflicts.length > 0 ? (
          <Alert variant="destructive" role="alert">
            <AlertTitle>{t("timetable_conflicts")}</AlertTitle>
            <AlertDescription>
              <ul className="list-disc ps-5">
                {conflicts.map((c, i) => (
                  <li key={i}>{c.message}</li>
                ))}
              </ul>
            </AlertDescription>
          </Alert>
        ) : null}
        {WEEK_DAYS.map((day) => {
          const indexes = fields
            .map((f, i) => ({ f, i }))
            .filter(({ i }) => rows[i]?.day_of_week === day);
          return (
            <section key={day} className="rounded-lg border" aria-label={t(`day_${day}`)}>
              <div className="flex items-center justify-between border-b bg-muted/50 px-3 py-2">
                <h3 className="text-sm font-medium">{t(`day_${day}`)}</h3>
                <Button type="button" variant="ghost" size="sm" onClick={() => addRow(day)}>
                  <Plus data-icon="inline-start" aria-hidden />
                  {t("add_period")}
                </Button>
              </div>
              {indexes.length === 0 ? (
                <p className="px-3 py-2 text-sm text-muted-foreground">{t("no_periods")}</p>
              ) : (
                <div className="divide-y">
                  {indexes.map(({ f, i }) => {
                    const errors = form.formState.errors.rows?.[i];
                    const conflict = conflictFor(i);
                    const invalid = Boolean(errors) || overlaps.has(i) || Boolean(conflict);
                    return (
                      <div
                        key={f.id}
                        className="grid items-start gap-2 p-3 md:grid-cols-[7rem_7rem_1fr_1fr_7rem_auto]"
                        data-invalid={invalid || undefined}
                      >
                        <Input
                          type="time"
                          dir="ltr"
                          aria-label={t("start_time")}
                          aria-invalid={Boolean(errors?.start_time) || overlaps.has(i)}
                          {...form.register(`rows.${i}.start_time`)}
                        />
                        <Input
                          type="time"
                          dir="ltr"
                          aria-label={t("end_time")}
                          aria-invalid={Boolean(errors?.end_time) || overlaps.has(i)}
                          {...form.register(`rows.${i}.end_time`)}
                        />
                        <Select
                          value={rows[i]?.subject_id ? String(rows[i].subject_id) : ""}
                          onValueChange={(v) =>
                            form.setValue(`rows.${i}.subject_id`, Number(v), {
                              shouldValidate: true,
                            })
                          }
                        >
                          <SelectTrigger
                            className="w-full"
                            aria-label={t("subject")}
                            aria-invalid={Boolean(errors?.subject_id)}
                          >
                            <SelectValue placeholder={t("pick_subject")} />
                          </SelectTrigger>
                          <SelectContent>
                            {subjectOptions.map((s) => (
                              <SelectItem key={s.id} value={String(s.id)}>
                                {s.name}
                              </SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                        <StaffPicker
                          value={rows[i]?.staff_id ?? null}
                          initialLabel={rows[i]?.staff_id ? staffNames.get(rows[i].staff_id) : null}
                          onChange={(v) => form.setValue(`rows.${i}.staff_id`, v)}
                        />
                        <Input
                          aria-label={t("room")}
                          placeholder={t("room")}
                          {...form.register(`rows.${i}.room`)}
                        />
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon"
                          aria-label={t("remove_period")}
                          onClick={() => remove(i)}
                        >
                          <Trash2 aria-hidden />
                        </Button>
                        {errors?.end_time || overlaps.has(i) || conflict ? (
                          <p className="text-sm text-destructive md:col-span-6" role="alert">
                            {conflict?.message ??
                              (overlaps.has(i) ? t("period_overlap") : t("end_before_start"))}
                          </p>
                        ) : null}
                      </div>
                    );
                  })}
                </div>
              )}
            </section>
          );
        })}
        <div className="flex justify-end">
          <Button type="submit" disabled={save.isPending || overlaps.size > 0}>
            {save.isPending ? (
              <Loader2 className="animate-spin" data-icon="inline-start" aria-hidden />
            ) : (
              <Save data-icon="inline-start" aria-hidden />
            )}
            {t("save_timetable")}
          </Button>
        </div>
      </form>
    </Form>
  );
}

export function TimetablePage() {
  const t = useTranslations("academics");
  const canEdit = usePermission("class_timetable", "edit");
  const [classSectionId, setClassSectionId] = useState<number | null>(null);
  const query = useClassTimetable(classSectionId);

  let body;
  if (classSectionId === null) body = <EmptyState title={t("pick_class_section_first")} />;
  else if (query.isPending) body = <Skeleton className="h-64 w-full" />;
  else if (query.isError)
    body = <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  else
    body = canEdit ? (
      <Tabs defaultValue="view">
        <TabsList>
          <TabsTrigger value="view">{t("week_view")}</TabsTrigger>
          <TabsTrigger value="edit">{t("edit_timetable")}</TabsTrigger>
        </TabsList>
        <TabsContent value="view" className="pt-3">
          <WeekGrid entries={query.data.entries} mode="class" />
        </TabsContent>
        <TabsContent value="edit" className="pt-3">
          <TimetableEditor classSectionId={classSectionId} data={query.data} />
        </TabsContent>
      </Tabs>
    ) : (
      <WeekGrid entries={query.data.entries} mode="class" />
    );

  return (
    <RequirePermission perm="class_timetable:view">
      <PageHeader title={t("class_timetable")} description={t("class_timetable_description")} />
      <div className="mb-4 w-full sm:w-72">
        <ClassSectionPicker value={classSectionId} onChange={setClassSectionId} />
      </div>
      {body}
    </RequirePermission>
  );
}
