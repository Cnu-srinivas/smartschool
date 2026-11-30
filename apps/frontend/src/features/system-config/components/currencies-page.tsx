"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { Pencil } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { toast } from "sonner";

import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import {
  EntityFormDialog,
  NumberField,
  SelectField,
  SwitchField,
  TextField,
  applyServerErrors,
} from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { usePermission } from "@/lib/permissions";

import { useCurrencies, useUpdateCurrency } from "../api";
import { convertFromBase, formatConverted } from "../currency";
import { makeCurrencySchema, type Currency, type CurrencyFormValues } from "../schemas";

/** "83.500000" -> "83.5", "1.000000" -> "1". */
export function trimRate(rate: string): string {
  return rate.includes(".") ? rate.replace(/0+$/, "").replace(/\.$/, "") : rate;
}

function toForm(currency: Currency): CurrencyFormValues {
  return {
    name: currency.name,
    symbol: currency.symbol,
    decimal_places: currency.decimal_places,
    symbol_position: currency.symbol_position,
    exchange_rate: trimRate(currency.exchange_rate),
    is_active: currency.is_active,
  };
}

function CurrencyDialog({
  currency,
  onOpenChange,
}: {
  currency: Currency | null;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("systemConfig");
  const mutation = useUpdateCurrency();
  const schema = useMemo(() => makeCurrencySchema(t("invalid_rate")), [t]);
  const form = useForm<CurrencyFormValues>({
    resolver: zodResolver(schema),
    defaultValues: currency ? toForm(currency) : undefined,
  });
  useEffect(() => {
    if (currency) form.reset(toForm(currency));
  }, [currency, form]);
  const [rate, places, symbol, position] = useWatch({
    control: form.control,
    name: ["exchange_rate", "decimal_places", "symbol", "symbol_position"],
  });
  const sample = convertFromBase("100.00", rate, places);
  const isBase = currency?.is_base ?? false;

  return (
    <EntityFormDialog
      open={currency !== null}
      onOpenChange={onOpenChange}
      title={currency ? t("edit_currency", { code: currency.code }) : ""}
      form={form}
      pending={mutation.isPending}
      onSubmit={(values) => {
        if (!currency) return;
        const body = isBase
          ? { ...values, exchange_rate: undefined, is_active: undefined }
          : values;
        mutation.mutate(
          { id: currency.id, body },
          {
            onSuccess: () => {
              toast.success(t("saved"));
              onOpenChange(false);
            },
            onError: (error) =>
              applyServerErrors(error, form.setError, [
                "name",
                "symbol",
                "decimal_places",
                "exchange_rate",
                "is_active",
              ]),
          },
        );
      }}
    >
      <TextField control={form.control} name="name" label={t("currency_name")} required />
      <div className="grid grid-cols-2 gap-4">
        <TextField control={form.control} name="symbol" label={t("symbol")} required />
        <NumberField
          control={form.control}
          name="decimal_places"
          label={t("decimal_places")}
          min={0}
          max={4}
          required
        />
      </div>
      <SelectField
        control={form.control}
        name="symbol_position"
        label={t("symbol_position")}
        options={[
          { value: "before", label: t("position_before") },
          { value: "after", label: t("position_after") },
        ]}
      />
      <TextField
        control={form.control}
        name="exchange_rate"
        label={t("exchange_rate")}
        description={isBase ? t("base_rate_fixed") : t("exchange_rate_hint")}
        inputMode="decimal"
        dir="ltr"
        disabled={isBase}
        required
      />
      <SwitchField
        control={form.control}
        name="is_active"
        label={t("active_for_display")}
        description={isBase ? t("base_always_active") : t("active_for_display_hint")}
        disabled={isBase}
      />
      {sample !== null ? (
        <p className="text-sm text-muted-foreground">
          {t("conversion_sample", {
            amount: formatConverted(sample, symbol, position),
          })}
        </p>
      ) : null}
    </EntityFormDialog>
  );
}

export function CurrenciesPage() {
  const t = useTranslations("systemConfig");
  const table = useDataTableState({ defaultSort: "code" });
  const [active, setActive] = useState<"all" | "active" | "inactive">("all");
  const query = useCurrencies({
    ...table.params,
    is_active: active === "all" ? undefined : active === "active",
  });
  const canEdit = usePermission("currency", "edit");
  const [editing, setEditing] = useState<Currency | null>(null);

  const columns = useMemo<ColumnDef<Currency>[]>(
    () => [
      {
        accessorKey: "code",
        header: t("code"),
        enableSorting: true,
        enableHiding: false,
        cell: ({ row }) => (
          <span className="flex items-center gap-2 font-medium">
            {row.original.code}
            {row.original.is_base ? <StatusBadge status="current" label={t("base")} /> : null}
          </span>
        ),
      },
      { accessorKey: "name", header: t("currency_name"), enableSorting: true },
      { accessorKey: "symbol", header: t("symbol") },
      { accessorKey: "decimal_places", header: t("decimal_places") },
      {
        accessorKey: "exchange_rate",
        header: t("exchange_rate"),
        enableSorting: true,
        cell: ({ row }) => (
          <span className="tabular-nums" dir="ltr">
            {row.original.exchange_rate}
          </span>
        ),
      },
      {
        accessorKey: "is_active",
        header: t("status"),
        enableSorting: true,
        meta: { csv: (row: Currency) => (row.is_active ? t("active") : t("inactive")) },
        cell: ({ row }) => <StatusBadge status={row.original.is_active ? "active" : "inactive"} />,
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm="currency:view">
      <PageHeader title={t("currencies_title")} description={t("currencies_description")} />
      <DataTable
        label={t("currencies_title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        exportFileName="currencies"
        toolbar={
          <Select
            value={active}
            onValueChange={(value) => {
              setActive(value as typeof active);
              table.resetPage();
            }}
          >
            <SelectTrigger className="w-40" aria-label={t("status")}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">{t("all")}</SelectItem>
              <SelectItem value="active">{t("active")}</SelectItem>
              <SelectItem value="inactive">{t("inactive")}</SelectItem>
            </SelectContent>
          </Select>
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              { label: t("edit"), icon: Pencil, onSelect: () => setEditing(row), hidden: !canEdit },
            ]}
          />
        )}
      />
      <CurrencyDialog currency={editing} onOpenChange={(open) => !open && setEditing(null)} />
    </RequirePermission>
  );
}
