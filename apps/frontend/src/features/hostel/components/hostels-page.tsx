"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { CalendarRange, Loader2, Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useFieldArray, useForm, type Control } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import {
  AsyncSelectField,
  DateField,
  EntityFormSheet,
  NumberField,
  SelectField,
  SwitchField,
  TextField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Form } from "@/components/ui/form";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { fineFromForm, fineToForm } from "@/features/fees/schemas";
import { FineRuleFields, type FineHost } from "@/features/transport/components/shared";
import { blankToNull } from "@/features/transport/schemas";
import { Can, useCan, usePermission } from "@/lib/permissions";

import { hostelApi, useHostelMutation, useHostelSchedule, useHostels } from "../api";
import {
  HOSTEL_KINDS,
  feeScheduleFormSchema,
  hostelFormSchema,
  type FeeScheduleFormValues,
  type Hostel,
  type HostelFeeSchedule,
  type HostelFormValues,
  type HostelStaffOption,
} from "../schemas";
import { useKindLabel } from "./shared";

export function HostelsPage() {
  const t = useTranslations("hostel");
  const canSchedule = usePermission("hostel", "view");
  return (
    <RequirePermission perm="hostel:view">
      <PageHeader title={t("hostels.title")} description={t("hostels.description")} />
      <Tabs defaultValue="hostels" className="space-y-4">
        <TabsList>
          <TabsTrigger value="hostels">{t("hostels.tab")}</TabsTrigger>
          {canSchedule ? <TabsTrigger value="fees">{t("schedule.tab")}</TabsTrigger> : null}
        </TabsList>
        <TabsContent value="hostels">
          <HostelsTable />
        </TabsContent>
        <TabsContent value="fees">
          <FeeScheduleCard />
        </TabsContent>
      </Tabs>
    </RequirePermission>
  );
}

function HostelsTable() {
  const t = useTranslations("hostel");
  const tCommon = useTranslations("common");
  const kindLabel = useKindLabel();
  const table = useDataTableState({ defaultSort: "name" });
  const query = useHostels(table.params);
  const can = useCan();
  const [editing, setEditing] = useState<Hostel | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<Hostel | null>(null);
  const remove = useHostelMutation((id: number) => hostelApi.deleteHostel(id));

  const columns = useMemo<ColumnDef<Hostel>[]>(
    () => [
      { accessorKey: "name", header: t("name"), enableSorting: true, enableHiding: false },
      {
        accessorKey: "kind",
        header: t("hostels.kind"),
        enableSorting: true,
        meta: { csv: (row) => kindLabel(row.kind) },
        cell: ({ row }) => kindLabel(row.original.kind),
      },
      { accessorKey: "warden_name", header: t("hostels.warden") },
      {
        id: "occupancy",
        header: t("occupancy"),
        meta: { csv: (row) => `${row.occupied}/${row.beds}` },
        cell: ({ row }) => (
          <span className="tabular-nums">
            {row.original.occupied} / {row.original.beds}
          </span>
        ),
      },
      {
        accessorKey: "room_count",
        header: t("hostels.rooms"),
        cell: ({ row }) => <span className="tabular-nums">{row.original.room_count}</span>,
      },
      { accessorKey: "address", header: t("hostels.address") },
      {
        accessorKey: "is_active",
        header: t("status"),
        meta: { csv: (row) => (row.is_active ? t("active") : t("inactive")) },
        cell: ({ row }) => <StatusBadge status={row.original.is_active ? "active" : "inactive"} />,
      },
    ],
    [t, kindLabel],
  );

  return (
    <>
      <div className="mb-3 flex justify-end">
        <Can perm="hostel:add">
          <Button onClick={() => setEditing(null)}>
            <Plus data-icon="inline-start" aria-hidden />
            {t("hostels.create")}
          </Button>
        </Can>
      </div>
      <DataTable
        label={t("hostels.title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="hostels"
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: tCommon("edit"),
                icon: Pencil,
                onSelect: () => setEditing(row),
                hidden: !can("hostel:edit"),
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setDeleting(row),
                hidden: !can("hostel:delete"),
              },
            ]}
          />
        )}
      />
      <HostelFormSheet
        open={editing !== undefined}
        hostel={editing ?? null}
        onOpenChange={(open) => !open && setEditing(undefined)}
      />
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_title", { name: deleting.name })}
          description={t("hostels.delete_description")}
          confirmLabel={tCommon("delete")}
          destructive
          pending={remove.isPending}
          onConfirm={() =>
            remove.mutate(deleting.id, {
              onSuccess: () => {
                toast.success(t("deleted"));
                setDeleting(null);
              },
            })
          }
        />
      ) : null}
    </>
  );
}

const EMPTY: HostelFormValues = {
  name: "",
  kind: "mixed",
  address: "",
  intake: null,
  warden_staff_id: null,
  phone: "",
  description: "",
  is_active: true,
};

function HostelFormSheet({
  open,
  hostel,
  onOpenChange,
}: {
  open: boolean;
  hostel: Hostel | null;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("hostel");
  const kindLabel = useKindLabel();
  const form = useForm<HostelFormValues>({
    resolver: zodResolver(hostelFormSchema),
    defaultValues: EMPTY,
  });
  const save = useHostelMutation((values: HostelFormValues) => {
    const body = {
      name: values.name.trim(),
      kind: values.kind,
      address: blankToNull(values.address),
      intake: values.intake,
      warden_staff_id: values.warden_staff_id,
      phone: blankToNull(values.phone),
      description: blankToNull(values.description),
      is_active: values.is_active,
    };
    return hostel ? hostelApi.updateHostel(hostel.id, body) : hostelApi.createHostel(body);
  });
  useEffect(() => {
    if (open)
      form.reset(
        hostel
          ? {
              name: hostel.name,
              kind: hostel.kind,
              address: hostel.address ?? "",
              intake: hostel.intake,
              warden_staff_id: hostel.warden_staff_id,
              phone: hostel.phone ?? "",
              description: hostel.description ?? "",
              is_active: hostel.is_active,
            }
          : EMPTY,
      );
  }, [open, hostel, form]);
  return (
    <EntityFormSheet
      open={open}
      onOpenChange={onOpenChange}
      title={hostel ? t("hostels.edit_title") : t("hostels.create_title")}
      form={form}
      pending={save.isPending}
      onSubmit={(values) =>
        save.mutate(values, {
          onSuccess: () => {
            toast.success(hostel ? t("saved") : t("created"));
            onOpenChange(false);
          },
          onError: (error) =>
            applyServerErrors(error, form.setError, ["name", "kind", "warden_staff_id", "intake"]),
        })
      }
    >
      <TextField control={form.control} name="name" label={t("name")} required />
      <div className="grid gap-4 sm:grid-cols-2">
        <SelectField
          control={form.control}
          name="kind"
          label={t("hostels.kind")}
          description={t("hostels.kind_hint")}
          required
          options={HOSTEL_KINDS.map((k) => ({ value: k, label: kindLabel(k) }))}
        />
        <NumberField
          control={form.control}
          name="intake"
          label={t("hostels.intake")}
          description={t("hostels.intake_hint")}
          min={0}
        />
      </div>
      <AsyncSelectField<HostelFormValues, "warden_staff_id", HostelStaffOption>
        control={form.control}
        name="warden_staff_id"
        label={t("hostels.warden")}
        endpoint="/hostel/warden-options"
        toOption={(s) => ({ value: s.id, label: s.full_name, description: s.employee_id })}
        initialOption={
          hostel?.warden_staff_id && hostel.warden_name
            ? { value: hostel.warden_staff_id, label: hostel.warden_name }
            : null
        }
      />
      <TextField
        control={form.control}
        name="phone"
        label={t("hostels.phone")}
        type="tel"
        dir="ltr"
      />
      <TextareaField control={form.control} name="address" label={t("hostels.address")} />
      <TextareaField control={form.control} name="description" label={t("description")} />
      <SwitchField control={form.control} name="is_active" label={t("active")} />
    </EntityFormSheet>
  );
}

/* ------------------------------- Fee schedule ------------------------------- */

function scheduleToForm(schedule: HostelFeeSchedule): FeeScheduleFormValues {
  return {
    periods: schedule.periods.map((p) => ({
      label: p.label,
      start_date: p.start_date,
      due_date: p.due_date,
    })),
    fine: fineToForm(schedule.periods[0]?.fine_rule ?? { kind: "none" }),
  };
}

function FeeScheduleCard() {
  const t = useTranslations("hostel");
  const query = useHostelSchedule();
  if (query.isPending) return <Skeleton className="h-64 w-full" />;
  if (query.error) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  return <ScheduleForm schedule={query.data} title={t("schedule.title")} />;
}

function ScheduleForm({ schedule, title }: { schedule: HostelFeeSchedule; title: string }) {
  const t = useTranslations("hostel");
  const tCommon = useTranslations("common");
  const canEdit = usePermission("hostel", "edit");
  const form = useForm<FeeScheduleFormValues>({
    resolver: zodResolver(feeScheduleFormSchema),
    defaultValues: scheduleToForm(schedule),
  });
  const rows = useFieldArray({ control: form.control, name: "periods" });
  useEffect(() => form.reset(scheduleToForm(schedule)), [schedule, form]);
  const save = useHostelMutation((values: FeeScheduleFormValues) => {
    const fine_rule = fineFromForm(values.fine);
    return hostelApi.saveSchedule(values.periods.map((p) => ({ ...p, fine_rule })));
  });
  const billed = new Map(schedule.periods.map((p) => [p.start_date, p]));

  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        <CardDescription>
          {t("schedule.description", { year: schedule.academic_year_name })}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <Alert>
          <CalendarRange className="size-4" aria-hidden />
          <AlertDescription>{t("schedule.hint")}</AlertDescription>
        </Alert>
        <Form {...form}>
          <form
            className="space-y-4"
            onSubmit={form.handleSubmit((values) =>
              save.mutate(values, {
                onSuccess: () => toast.success(t("schedule.saved")),
                onError: (error) => applyServerErrors(error, form.setError, ["periods"]),
              }),
            )}
          >
            {rows.fields.length === 0 ? (
              <EmptyState title={t("schedule.empty")} description={t("schedule.empty_hint")} />
            ) : (
              <div className="space-y-3">
                {rows.fields.map((field, index) => {
                  const info = billed.get(field.start_date);
                  return (
                    <div
                      key={field.id}
                      className="grid gap-3 rounded-md border p-3 sm:grid-cols-[1fr_1fr_1fr_auto]"
                    >
                      <TextField
                        control={form.control}
                        name={`periods.${index}.label`}
                        label={t("schedule.label")}
                        disabled={!canEdit}
                        required
                      />
                      <DateField
                        control={form.control}
                        name={`periods.${index}.start_date`}
                        label={t("schedule.start_date")}
                        disabled={!canEdit}
                        required
                      />
                      <DateField
                        control={form.control}
                        name={`periods.${index}.due_date`}
                        label={t("due_date")}
                        disabled={!canEdit}
                        required
                      />
                      <div className="flex items-end justify-between gap-2 sm:flex-col sm:items-end">
                        <span className="text-xs text-muted-foreground">
                          {t("schedule.lines", { count: info?.billed_lines ?? 0 })}
                        </span>
                        {canEdit ? (
                          <Button
                            type="button"
                            variant="ghost"
                            size="icon"
                            aria-label={tCommon("delete")}
                            onClick={() => rows.remove(index)}
                          >
                            <Trash2 className="size-4" aria-hidden />
                          </Button>
                        ) : null}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
            {canEdit ? (
              <Button
                type="button"
                variant="outline"
                onClick={() =>
                  rows.append({
                    label: t("schedule.default_label", { n: rows.fields.length + 1 }),
                    start_date: "",
                    due_date: "",
                  })
                }
              >
                <Plus data-icon="inline-start" aria-hidden />
                {t("schedule.add")}
              </Button>
            ) : null}
            <div className="space-y-2">
              <h3 className="font-medium">{t("schedule.fine_title")}</h3>
              <FineRuleFields control={form.control as unknown as Control<FineHost>} />
            </div>
            {canEdit ? (
              <div className="flex justify-end">
                <Button type="submit" disabled={save.isPending}>
                  {save.isPending ? <Loader2 className="size-4 animate-spin" aria-hidden /> : null}
                  {t("schedule.save")}
                </Button>
              </div>
            ) : null}
          </form>
        </Form>
      </CardContent>
    </Card>
  );
}
