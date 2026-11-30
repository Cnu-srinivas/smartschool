"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { CalendarRange, Loader2, RefreshCw } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { Controller, useFieldArray, useForm, useWatch, type Control } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";

import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { DatePicker, MoneyField, applyServerErrors } from "@/components/form";
import { Money } from "@/components/money";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Form } from "@/components/ui/form";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { fineFromForm, fineRuleFormSchema, fineToForm } from "@/features/fees/schemas";
import { Can, usePermission } from "@/lib/permissions";

import { transportApi, useFeeMaster, useTransportMutation } from "../api";
import {
  dueDateFor,
  fineError,
  pointFeesFormSchema,
  type PointFeesFormValues,
  type TransportFeeMaster,
} from "../schemas";
import { FineRuleFields, useSyncSummary, type FineHost } from "./shared";

export const scheduleFormSchema = z
  .object({
    months: z.array(z.object({ month: z.string(), selected: z.boolean(), due_date: z.string() })),
    fine: fineRuleFormSchema,
  })
  .superRefine((value, ctx) => {
    value.months.forEach((m, index) => {
      if (m.selected && !m.due_date)
        ctx.addIssue({ code: "custom", path: ["months", index, "due_date"], message: "required" });
    });
    const problem = fineError(value.fine);
    if (problem)
      ctx.addIssue({ code: "custom", path: problem.path.split("."), message: problem.message });
  });
export type ScheduleFormValues = z.infer<typeof scheduleFormSchema>;

export function scheduleToForm(master: TransportFeeMaster): ScheduleFormValues {
  const byMonth = new Map(master.months.map((m) => [m.month, m]));
  const first = master.months[0];
  return {
    months: master.available_months.map((month) => ({
      month,
      selected: byMonth.has(month),
      due_date: byMonth.get(month)?.due_date ?? dueDateFor(month, 10),
    })),
    fine: fineToForm(first?.fine_rule ?? { kind: "none" }),
  };
}

export function scheduleFromForm(values: ScheduleFormValues) {
  const fine_rule = fineFromForm(values.fine);
  return values.months
    .filter((m) => m.selected)
    .map((m) => ({ month: m.month, due_date: m.due_date, fine_rule }));
}

function useMonthLabel() {
  return (iso: string) => {
    const [y, m] = iso.split("-").map(Number) as [number, number];
    return new Date(Date.UTC(y, m - 1, 1)).toLocaleDateString(undefined, {
      month: "long",
      year: "numeric",
      timeZone: "UTC",
    });
  };
}

export function FeeMasterPage() {
  const t = useTranslations("transport");
  const query = useFeeMaster();
  return (
    <RequirePermission perm="transport_fees_master:view">
      <PageHeader
        title={t("fee_master.title")}
        description={
          query.data
            ? t("fee_master.description_year", { year: query.data.academic_year_name })
            : t("fee_master.description")
        }
        actions={<GenerateButton />}
      />
      {query.isPending ? (
        <div className="space-y-4">
          <Skeleton className="h-64 w-full" />
          <Skeleton className="h-48 w-full" />
        </div>
      ) : query.error ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : (
        <div className="space-y-6">
          <Alert>
            <CalendarRange className="size-4" aria-hidden />
            <AlertTitle>{t("fee_master.snapshot_title")}</AlertTitle>
            <AlertDescription>{t("fee_master.snapshot_hint")}</AlertDescription>
          </Alert>
          <ScheduleCard master={query.data} />
          <PointFeesCard master={query.data} />
        </div>
      )}
    </RequirePermission>
  );
}

function GenerateButton() {
  const t = useTranslations("transport");
  const summary = useSyncSummary();
  const generate = useTransportMutation(() => transportApi.generate({}));
  return (
    <Can perm="student_transport_fees:edit">
      <Button
        variant="outline"
        disabled={generate.isPending}
        onClick={() =>
          generate.mutate(undefined, {
            onSuccess: (result) => {
              toast.success(summary(result));
              if (result.missing_fee_points.length)
                toast.warning(t("missing_fees", { points: result.missing_fee_points.join(", ") }));
            },
          })
        }
      >
        {generate.isPending ? (
          <Loader2 className="size-4 animate-spin" aria-hidden />
        ) : (
          <RefreshCw data-icon="inline-start" aria-hidden />
        )}
        {t("generate")}
      </Button>
    </Can>
  );
}

function ScheduleCard({ master }: { master: TransportFeeMaster }) {
  const t = useTranslations("transport");
  const canEdit = usePermission("transport_fees_master", "edit");
  const monthLabel = useMonthLabel();
  const form = useForm<ScheduleFormValues>({
    resolver: zodResolver(scheduleFormSchema),
    defaultValues: scheduleToForm(master),
  });
  const rows = useFieldArray({ control: form.control, name: "months" });
  const [dueDay, setDueDay] = useState("10");
  const billed = useMemo(
    () => new Map(master.months.map((m) => [m.month, m.billed_lines])),
    [master.months],
  );
  useEffect(() => form.reset(scheduleToForm(master)), [master, form]);
  const save = useTransportMutation((values: ScheduleFormValues) =>
    transportApi.saveSchedule(scheduleFromForm(values)),
  );
  const months = useWatch({ control: form.control, name: "months" });
  const selectedCount = (months ?? []).filter((m) => m.selected).length;

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t("fee_master.months_title")}</CardTitle>
        <CardDescription>{t("fee_master.months_hint")}</CardDescription>
      </CardHeader>
      <CardContent>
        <Form {...form}>
          <form
            className="space-y-4"
            onSubmit={form.handleSubmit((values) =>
              save.mutate(values, {
                onSuccess: () => toast.success(t("fee_master.schedule_saved")),
                onError: (error) => applyServerErrors(error, form.setError, ["months"]),
              }),
            )}
          >
            {canEdit ? (
              <div className="flex flex-wrap items-end gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() =>
                    rows.fields.forEach((_, i) =>
                      form.setValue(`months.${i}.selected`, true, { shouldDirty: true }),
                    )
                  }
                >
                  {t("fee_master.select_all")}
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() =>
                    rows.fields.forEach((_, i) =>
                      form.setValue(`months.${i}.selected`, false, { shouldDirty: true }),
                    )
                  }
                >
                  {t("fee_master.clear_all")}
                </Button>
                <div className="ms-auto flex items-end gap-2">
                  <div className="space-y-1">
                    <Label htmlFor="due-day">{t("fee_master.due_day")}</Label>
                    <Input
                      id="due-day"
                      className="w-20"
                      type="number"
                      min={1}
                      max={31}
                      dir="ltr"
                      value={dueDay}
                      onChange={(e) => setDueDay(e.target.value)}
                    />
                  </div>
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    onClick={() =>
                      rows.fields.forEach((field, i) =>
                        form.setValue(
                          `months.${i}.due_date`,
                          dueDateFor(field.month, Number(dueDay) || 1),
                          { shouldDirty: true },
                        ),
                      )
                    }
                  >
                    {t("fee_master.apply_due_day")}
                  </Button>
                </div>
              </div>
            ) : null}
            <div className="overflow-x-auto rounded-md border">
              <Table aria-label={t("fee_master.months_title")}>
                <TableHeader>
                  <TableRow>
                    <TableHead className="w-12">
                      <span className="sr-only">{t("fee_master.billed")}</span>
                    </TableHead>
                    <TableHead>{t("month")}</TableHead>
                    <TableHead>{t("due_date")}</TableHead>
                    <TableHead className="text-end">{t("fee_master.lines")}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rows.fields.map((field, index) => (
                    <TableRow key={field.id}>
                      <TableCell>
                        <Controller
                          control={form.control}
                          name={`months.${index}.selected`}
                          render={({ field: f }) => (
                            <Checkbox
                              checked={f.value}
                              disabled={!canEdit}
                              onCheckedChange={(v) => f.onChange(v === true)}
                              aria-label={monthLabel(field.month)}
                            />
                          )}
                        />
                      </TableCell>
                      <TableCell>{monthLabel(field.month)}</TableCell>
                      <TableCell>
                        <Controller
                          control={form.control}
                          name={`months.${index}.due_date`}
                          render={({ field: f, fieldState }) => (
                            <div className="w-48">
                              <DatePicker
                                value={f.value}
                                onChange={(v) => f.onChange(v ?? "")}
                                disabled={!canEdit || !months?.[index]?.selected}
                                clearable={false}
                                aria-invalid={Boolean(fieldState.error)}
                              />
                            </div>
                          )}
                        />
                      </TableCell>
                      <TableCell className="text-end tabular-nums">
                        {billed.get(field.month) ?? 0}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
            <div className="space-y-2">
              <h3 className="font-medium">{t("fee_master.fine_title")}</h3>
              <p className="text-sm text-muted-foreground">{t("fee_master.fine_hint")}</p>
              <FineRuleFields control={form.control as unknown as Control<FineHost>} />
            </div>
            {canEdit ? (
              <div className="flex items-center justify-end gap-3">
                <span className="text-sm text-muted-foreground">
                  {t("fee_master.months_selected", { count: selectedCount })}
                </span>
                <Button type="submit" disabled={save.isPending}>
                  {save.isPending ? <Loader2 className="size-4 animate-spin" aria-hidden /> : null}
                  {t("fee_master.save_schedule")}
                </Button>
              </div>
            ) : null}
          </form>
        </Form>
      </CardContent>
    </Card>
  );
}

function PointFeesCard({ master }: { master: TransportFeeMaster }) {
  const t = useTranslations("transport");
  const canEdit = usePermission("transport_fees_master", "edit");
  const toForm = (m: TransportFeeMaster): PointFeesFormValues => ({
    fees: m.pickup_point_fees.map((f) => ({
      pickup_point_id: f.pickup_point_id,
      amount: f.amount ?? "",
    })),
  });
  const form = useForm<PointFeesFormValues>({
    resolver: zodResolver(pointFeesFormSchema),
    defaultValues: toForm(master),
  });
  const rows = useFieldArray({ control: form.control, name: "fees" });
  useEffect(() => form.reset(toForm(master)), [master, form]);
  const save = useTransportMutation((values: PointFeesFormValues) =>
    transportApi.savePointFees(
      values.fees.map((f) => ({ pickup_point_id: f.pickup_point_id, amount: f.amount || null })),
    ),
  );

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t("fee_master.points_title")}</CardTitle>
        <CardDescription>{t("fee_master.points_hint")}</CardDescription>
      </CardHeader>
      <CardContent>
        {master.pickup_point_fees.length === 0 ? (
          <EmptyState
            title={t("fee_master.no_points")}
            description={t("fee_master.no_points_hint")}
          />
        ) : (
          <Form {...form}>
            <form
              className="space-y-4"
              onSubmit={form.handleSubmit((values) =>
                save.mutate(values, {
                  onSuccess: () => toast.success(t("fee_master.fees_saved")),
                }),
              )}
            >
              <div className="overflow-x-auto rounded-md border">
                <Table aria-label={t("fee_master.points_title")}>
                  <TableHeader>
                    <TableRow>
                      <TableHead>{t("pickup_point")}</TableHead>
                      <TableHead>{t("points.routes")}</TableHead>
                      <TableHead className="text-end">{t("students_today")}</TableHead>
                      <TableHead className="w-48">{t("monthly_fee")}</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {rows.fields.map((field, index) => {
                      const info = master.pickup_point_fees[index];
                      return (
                        <TableRow key={field.id}>
                          <TableCell className="font-medium">{info?.pickup_point_name}</TableCell>
                          <TableCell className="text-sm text-muted-foreground">
                            {info?.route_titles.join(", ") || "—"}
                          </TableCell>
                          <TableCell className="text-end tabular-nums">
                            {info?.assigned_students ?? 0}
                          </TableCell>
                          <TableCell>
                            {canEdit ? (
                              <MoneyField
                                control={form.control}
                                name={`fees.${index}.amount`}
                                label={<span className="sr-only">{info?.pickup_point_name}</span>}
                              />
                            ) : info?.amount ? (
                              <Money value={info.amount} />
                            ) : (
                              <span className="text-muted-foreground">
                                {t("fee_master.no_fee")}
                              </span>
                            )}
                          </TableCell>
                        </TableRow>
                      );
                    })}
                  </TableBody>
                </Table>
              </div>
              {canEdit ? (
                <div className="flex justify-end">
                  <Button type="submit" disabled={save.isPending}>
                    {save.isPending ? (
                      <Loader2 className="size-4 animate-spin" aria-hidden />
                    ) : null}
                    {t("fee_master.save_fees")}
                  </Button>
                </div>
              ) : null}
            </form>
          </Form>
        )}
      </CardContent>
    </Card>
  );
}
