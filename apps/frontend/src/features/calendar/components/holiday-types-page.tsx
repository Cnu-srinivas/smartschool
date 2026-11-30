"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import {
  EntityFormDialog,
  NumberField,
  SwitchField,
  TextField,
  applyServerErrors,
} from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Can, useCan } from "@/lib/permissions";

import { calendarApi, useCalendarMutation, useHolidayTypes } from "../api";
import { holidayTypeFormSchema, type HolidayType, type HolidayTypeFormValues } from "../schemas";
import { ColorField } from "./fields";

const EMPTY: HolidayTypeFormValues = {
  name: "",
  color: "#16a34a",
  counts_as_holiday: false,
  is_active: true,
  sort_order: 0,
};

export function ColorDot({ color, className }: { color: string; className?: string }) {
  return (
    <span
      className={className ?? "inline-block size-3 shrink-0 rounded-full"}
      style={{ backgroundColor: color }}
      aria-hidden
    />
  );
}

/** Holiday types (Holiday, Vacation, Activity, ...): colour and "counts as a day off". */
export function HolidayTypesPage() {
  const t = useTranslations("calendar");
  const tCommon = useTranslations("common");
  const can = useCan();
  const table = useDataTableState({ defaultSort: "sort_order" });
  const query = useHolidayTypes(table.params);
  const [editing, setEditing] = useState<HolidayType | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<HolidayType | null>(null);
  const remove = useCalendarMutation((id: number) => calendarApi.deleteHolidayType(id));

  const columns = useMemo<ColumnDef<HolidayType>[]>(
    () => [
      {
        accessorKey: "name",
        header: t("holiday_types.name"),
        enableSorting: true,
        enableHiding: false,
        cell: ({ row }) => (
          <span className="inline-flex items-center gap-2 font-medium">
            <ColorDot color={row.original.color} />
            {row.original.name}
          </span>
        ),
      },
      {
        accessorKey: "counts_as_holiday",
        header: t("holiday_types.counts_as_holiday"),
        meta: { csv: (row) => (row.counts_as_holiday ? tCommon("yes") : tCommon("no")) },
        cell: ({ row }) =>
          row.original.counts_as_holiday ? (
            <StatusBadge status="info" tone="info" label={t("holiday_types.day_off")} />
          ) : (
            <span className="text-muted-foreground">{t("holiday_types.working_day")}</span>
          ),
      },
      {
        accessorKey: "entry_count",
        header: t("holiday_types.entries"),
        cell: ({ row }) => <span className="tabular-nums">{row.original.entry_count}</span>,
      },
      {
        accessorKey: "sort_order",
        header: t("holiday_types.sort_order"),
        enableSorting: true,
      },
      {
        accessorKey: "is_active",
        header: t("status"),
        meta: { csv: (row) => (row.is_active ? t("active") : t("inactive")) },
        cell: ({ row }) => <StatusBadge status={row.original.is_active ? "active" : "inactive"} />,
      },
    ],
    [t, tCommon],
  );

  return (
    <RequirePermission perm="holiday_type:view">
      <PageHeader
        title={t("holiday_types.title")}
        description={t("holiday_types.description")}
        actions={
          <Can perm="holiday_type:add">
            <Button onClick={() => setEditing(null)}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("holiday_types.add")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("holiday_types.title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="holiday-types"
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: tCommon("edit"),
                icon: Pencil,
                onSelect: () => setEditing(row),
                hidden: !can("holiday_type:edit"),
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setDeleting(row),
                hidden: !can("holiday_type:delete"),
              },
            ]}
          />
        )}
      />
      <HolidayTypeDialog type={editing} onClose={() => setEditing(undefined)} />
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_title", { name: deleting.name })}
          description={
            deleting.entry_count > 0
              ? t("holiday_types.in_use", { count: deleting.entry_count })
              : t("delete_description")
          }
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
    </RequirePermission>
  );
}

function HolidayTypeDialog({
  type,
  onClose,
}: {
  type: HolidayType | null | undefined;
  onClose: () => void;
}) {
  const t = useTranslations("calendar");
  const open = type !== undefined;
  const form = useForm<HolidayTypeFormValues>({
    resolver: zodResolver(holidayTypeFormSchema),
    defaultValues: EMPTY,
  });
  const save = useCalendarMutation((values: HolidayTypeFormValues) =>
    type ? calendarApi.updateHolidayType(type.id, values) : calendarApi.createHolidayType(values),
  );
  useEffect(() => {
    if (open)
      form.reset(
        type
          ? {
              name: type.name,
              color: type.color,
              counts_as_holiday: type.counts_as_holiday,
              is_active: type.is_active,
              sort_order: type.sort_order,
            }
          : EMPTY,
      );
  }, [open, type, form]);

  return (
    <EntityFormDialog
      open={open}
      onOpenChange={(next) => !next && onClose()}
      title={type ? t("holiday_types.edit") : t("holiday_types.add")}
      form={form}
      pending={save.isPending}
      onSubmit={(values) =>
        save.mutate(values, {
          onSuccess: () => {
            toast.success(type ? t("saved") : t("created"));
            onClose();
          },
          onError: (error) =>
            applyServerErrors(error, form.setError, ["name", "color", "sort_order"]),
        })
      }
    >
      <TextField control={form.control} name="name" label={t("holiday_types.name")} required />
      <ColorField control={form.control} name="color" label={t("color")} />
      <SwitchField
        control={form.control}
        name="counts_as_holiday"
        label={t("holiday_types.counts_as_holiday")}
        description={t("holiday_types.counts_hint")}
      />
      <NumberField
        control={form.control}
        name="sort_order"
        label={t("holiday_types.sort_order")}
        min={0}
        max={1000}
      />
      <SwitchField control={form.control} name="is_active" label={t("active")} />
    </EntityFormDialog>
  );
}
