"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import {
  DateField,
  EntityFormSheet,
  MoneyField,
  NumberField,
  SelectField,
  SwitchField,
  TextField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";
import { Money } from "@/components/money";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Can, useCan } from "@/lib/permissions";

import { feesApi, useFeeDiscounts, useFeeTypeOptions, useFeesMutation } from "../api";
import { discountFormSchema, type DiscountFormValues, type FeeDiscount } from "../schemas";

const EMPTY: DiscountFormValues = {
  name: "",
  code: "",
  description: "",
  kind: "percentage",
  value: "",
  fee_type_ids: [],
  valid_from: "",
  valid_until: "",
  max_uses: null,
  is_active: true,
};

export function DiscountsPage() {
  const t = useTranslations("fees");
  const tCommon = useTranslations("common");
  const table = useDataTableState({ defaultSort: "name" });
  const query = useFeeDiscounts(table.params);
  const can = useCan();
  const [editing, setEditing] = useState<FeeDiscount | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<FeeDiscount | null>(null);
  const remove = useFeesMutation(feesApi.deleteDiscount);

  const columns = useMemo<ColumnDef<FeeDiscount>[]>(
    () => [
      { accessorKey: "name", header: t("name"), enableSorting: true, enableHiding: false },
      { accessorKey: "code", header: t("code"), enableSorting: true },
      {
        accessorKey: "value",
        header: t("discounts.value"),
        cell: ({ row }) =>
          row.original.kind === "percentage" ? (
            <span className="tabular-nums">{row.original.value}%</span>
          ) : (
            <Money value={row.original.value} />
          ),
      },
      {
        accessorKey: "valid_until",
        header: t("discounts.valid_until"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.valid_until} />,
      },
      {
        id: "uses",
        header: t("discounts.uses"),
        cell: ({ row }) =>
          `${row.original.used_count}${row.original.max_uses ? ` / ${row.original.max_uses}` : ""}`,
      },
      {
        accessorKey: "is_active",
        header: t("status"),
        cell: ({ row }) => <StatusBadge status={row.original.is_active ? "active" : "inactive"} />,
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm="fees_discount:view">
      <PageHeader
        title={t("discounts.title")}
        description={t("discounts.description")}
        actions={
          <Can perm="fees_discount:add">
            <Button onClick={() => setEditing(null)}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("discounts.create")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("discounts.title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="fee-discounts"
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: tCommon("edit"),
                icon: Pencil,
                onSelect: () => setEditing(row),
                hidden: !can("fees_discount:edit"),
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setDeleting(row),
                hidden: !can("fees_discount:delete"),
                disabled: row.used_count > 0,
              },
            ]}
          />
        )}
      />
      <DiscountForm
        open={editing !== undefined}
        discount={editing ?? null}
        onOpenChange={(open) => !open && setEditing(undefined)}
      />
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_title", { name: deleting.name })}
          description={t("delete_description")}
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

function DiscountForm({
  open,
  discount,
  onOpenChange,
}: {
  open: boolean;
  discount: FeeDiscount | null;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("fees");
  const types = useFeeTypeOptions();
  const form = useForm<DiscountFormValues>({
    resolver: zodResolver(discountFormSchema),
    defaultValues: EMPTY,
  });
  const save = useFeesMutation((values: DiscountFormValues) => {
    const body = {
      ...values,
      description: values.description || null,
      valid_from: values.valid_from || null,
      valid_until: values.valid_until || null,
    };
    return discount ? feesApi.updateDiscount(discount.id, body) : feesApi.createDiscount(body);
  });
  useEffect(() => {
    if (open)
      form.reset(
        discount
          ? {
              ...discount,
              description: discount.description ?? "",
              valid_from: discount.valid_from ?? "",
              valid_until: discount.valid_until ?? "",
            }
          : EMPTY,
      );
  }, [open, discount, form]);

  return (
    <EntityFormSheet
      open={open}
      onOpenChange={onOpenChange}
      title={discount ? t("discounts.edit_title") : t("discounts.create_title")}
      form={form}
      pending={save.isPending}
      onSubmit={(values) =>
        save.mutate(values, {
          onSuccess: () => {
            toast.success(discount ? t("saved") : t("created"));
            onOpenChange(false);
          },
          onError: (error) =>
            applyServerErrors(error, form.setError, ["name", "code", "value", "valid_until"]),
        })
      }
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField control={form.control} name="name" label={t("name")} required />
        <TextField control={form.control} name="code" label={t("code")} required />
      </div>
      <TextareaField control={form.control} name="description" label={t("description")} />
      <div className="grid gap-4 sm:grid-cols-2">
        <SelectField
          control={form.control}
          name="kind"
          label={t("discounts.kind")}
          options={[
            { value: "percentage", label: t("discounts.percentage") },
            { value: "fixed", label: t("discounts.fixed") },
          ]}
        />
        <MoneyField control={form.control} name="value" label={t("discounts.value")} required />
        <DateField control={form.control} name="valid_from" label={t("discounts.valid_from")} />
        <DateField control={form.control} name="valid_until" label={t("discounts.valid_until")} />
        <NumberField
          control={form.control}
          name="max_uses"
          label={t("discounts.max_uses")}
          description={t("discounts.max_uses_hint")}
          min={1}
        />
      </div>
      <Controller
        control={form.control}
        name="fee_type_ids"
        render={({ field }) => (
          <fieldset className="space-y-2">
            <legend className="text-sm font-medium">{t("discounts.fee_types")}</legend>
            <p className="text-xs text-muted-foreground">{t("discounts.fee_types_hint")}</p>
            <div className="grid gap-2 sm:grid-cols-2">
              {(types.data?.items ?? []).map((ft) => (
                <label key={ft.id} className="flex items-center gap-2 text-sm">
                  <Checkbox
                    checked={field.value.includes(ft.id)}
                    onCheckedChange={(on) =>
                      field.onChange(
                        on === true
                          ? [...field.value, ft.id]
                          : field.value.filter((id) => id !== ft.id),
                      )
                    }
                  />
                  {ft.name}
                </label>
              ))}
            </div>
          </fieldset>
        )}
      />
      <SwitchField control={form.control} name="is_active" label={t("active")} />
    </EntityFormSheet>
  );
}
