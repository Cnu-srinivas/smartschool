"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { Download } from "lucide-react";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";

import { DataTable, useDataTableState } from "@/components/data-table";
import { DatePicker } from "@/components/form";
import { DateText } from "@/components/date-text";
import { Money } from "@/components/money";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import type { PermissionKey } from "@/config/resources";
import { useCan } from "@/lib/permissions";

import { FilterSelect } from "@/features/library/components/common";

import { inventoryApi, useInventoryReport, useLookups } from "../api";
import type {
  InventoryReportParams,
  Issue,
  RecipientType,
  StockEntry,
  StockReportRow,
} from "../schemas";
import { IssueStatusBadge } from "./issues-page";

type ReportKey = "stock" | "stock-in" | "issues";

const REPORTS: { key: ReportKey; perm: PermissionKey }[] = [
  { key: "stock", perm: "stock_report:view" },
  { key: "stock-in", perm: "add_item_report:view" },
  { key: "issues", perm: "issue_item_report:view" },
];

export function InventoryReportsPage() {
  const t = useTranslations("inventory.reports");
  const can = useCan();
  const visible = REPORTS.filter((r) => can(r.perm));
  return (
    <RequirePermission perm={REPORTS.map((r) => r.perm)}>
      <PageHeader title={t("title")} description={t("description")} />
      {visible.length ? (
        <Tabs defaultValue={visible[0]?.key} className="space-y-4">
          <TabsList className="flex-wrap">
            {visible.map((r) => (
              <TabsTrigger key={r.key} value={r.key}>
                {t(`${r.key}.title`)}
              </TabsTrigger>
            ))}
          </TabsList>
          {visible.map((r) => (
            <TabsContent key={r.key} value={r.key} className="space-y-3">
              <p className="text-sm text-muted-foreground">{t(`${r.key}.description`)}</p>
              {r.key === "stock" ? (
                <StockReport />
              ) : r.key === "stock-in" ? (
                <StockInReport />
              ) : (
                <IssueReport />
              )}
            </TabsContent>
          ))}
        </Tabs>
      ) : null}
    </RequirePermission>
  );
}

/** Shared filter state: period, store/supplier/category and the CSV export. */
function useReportFilters() {
  const [from, setFrom] = useState<string | undefined>();
  const [to, setTo] = useState<string | undefined>();
  const [storeId, setStoreId] = useState<number | undefined>();
  const [supplierId, setSupplierId] = useState<number | undefined>();
  const [categoryId, setCategoryId] = useState<number | undefined>();
  return {
    values: {
      date_from: from,
      date_to: to,
      store_id: storeId,
      supplier_id: supplierId,
      category_id: categoryId,
    } as InventoryReportParams,
    setFrom,
    setTo,
    setStoreId,
    setSupplierId,
    setCategoryId,
  };
}

function Filters({
  filters,
  onChange,
  withStore = true,
  withSupplier = false,
}: {
  filters: ReturnType<typeof useReportFilters>;
  onChange: () => void;
  withStore?: boolean;
  withSupplier?: boolean;
}) {
  const t = useTranslations("inventory");
  const lookups = useLookups();
  const wrap =
    <V,>(setter: (v: V) => void) =>
    (value: V) => {
      setter(value);
      onChange();
    };
  const toId = (v: string | undefined) => (v ? Number(v) : undefined);
  const v = filters.values;
  return (
    <>
      <DatePicker
        className="w-full sm:w-44"
        value={v.date_from ?? null}
        onChange={(d) => wrap(filters.setFrom)(d ?? undefined)}
        placeholder={t("date_from")}
        aria-label={t("date_from")}
      />
      <DatePicker
        className="w-full sm:w-44"
        value={v.date_to ?? null}
        onChange={(d) => wrap(filters.setTo)(d ?? undefined)}
        placeholder={t("date_to")}
        aria-label={t("date_to")}
      />
      <FilterSelect
        label={t("fields.category")}
        allLabel={t("all_categories")}
        value={v.category_id ? String(v.category_id) : undefined}
        onChange={(x) => wrap(filters.setCategoryId)(toId(x))}
        options={(lookups.data?.categories ?? []).map((c) => ({
          value: String(c.id),
          label: c.name,
        }))}
      />
      {withStore ? (
        <FilterSelect
          label={t("fields.store")}
          allLabel={t("all_stores")}
          value={v.store_id ? String(v.store_id) : undefined}
          onChange={(x) => wrap(filters.setStoreId)(toId(x))}
          options={(lookups.data?.stores ?? []).map((s) => ({
            value: String(s.id),
            label: s.name,
          }))}
        />
      ) : null}
      {withSupplier ? (
        <FilterSelect
          label={t("fields.supplier")}
          allLabel={t("all_suppliers")}
          value={v.supplier_id ? String(v.supplier_id) : undefined}
          onChange={(x) => wrap(filters.setSupplierId)(toId(x))}
          options={(lookups.data?.suppliers ?? []).map((s) => ({
            value: String(s.id),
            label: s.name,
          }))}
        />
      ) : null}
    </>
  );
}

function CsvButton({ onClick }: { onClick: () => void }) {
  const t = useTranslations("inventory");
  return (
    <Button variant="outline" className="sm:ms-auto" onClick={onClick}>
      <Download data-icon="inline-start" aria-hidden />
      {t("reports.export_csv")}
    </Button>
  );
}

function numColumn(key: keyof StockReportRow, label: string): ColumnDef<StockReportRow> {
  return {
    accessorKey: key,
    header: label,
    meta: { cellClassName: "tabular-nums text-end", headerClassName: "text-end" },
  };
}

function StockReport() {
  const t = useTranslations("inventory");
  const table = useDataTableState({ defaultSort: "item_name" });
  const filters = useReportFilters();
  const params = { ...filters.values, supplier_id: undefined };
  const query = useInventoryReport(
    "stock",
    { ...table.params, ...params },
    inventoryApi.stockReport,
  );
  const columns = useMemo<ColumnDef<StockReportRow>[]>(
    () => [
      {
        id: "item_name",
        accessorKey: "item_name",
        header: t("fields.item"),
        enableSorting: true,
        enableHiding: false,
        cell: ({ row }) => (
          <div className="min-w-0">
            <p className="font-medium">{row.original.item_name}</p>
            <p className="text-xs text-muted-foreground">{row.original.unit}</p>
          </div>
        ),
      },
      {
        id: "category_name",
        accessorKey: "category_name",
        header: t("fields.category"),
        enableSorting: true,
      },
      numColumn("opening", t("reports.opening")),
      numColumn("stock_in", t("reports.stock_in")),
      numColumn("issued", t("reports.issued")),
      numColumn("returned", t("reports.returned")),
      numColumn("adjusted", t("reports.adjusted")),
      {
        accessorKey: "closing",
        header: t("reports.closing"),
        meta: {
          csv: (row: StockReportRow) => row.closing,
          cellClassName: "text-end",
          headerClassName: "text-end",
        },
        cell: ({ row }) => (
          <span className="flex items-center justify-end gap-2 font-medium tabular-nums">
            {row.original.closing}
            {row.original.low_stock ? <Badge variant="destructive">{t("items.low")}</Badge> : null}
          </span>
        ),
      },
    ],
    [t],
  );
  return (
    <DataTable
      label={t("reports.stock.title")}
      columns={columns}
      data={query.data}
      state={table}
      isLoading={query.isPending}
      isFetching={query.isFetching}
      error={query.error}
      onRetry={() => void query.refetch()}
      getRowId={(row) => String(row.item_id)}
      searchPlaceholder={t("reports.search_items")}
      toolbar={
        <>
          <Filters filters={filters} onChange={table.resetPage} />
          <CsvButton
            onClick={() => void inventoryApi.reportCsv("stock", { ...params, q: table.params.q })}
          />
        </>
      }
    />
  );
}

function StockInReport() {
  const t = useTranslations("inventory");
  const table = useDataTableState({ defaultSort: "-entry_date" });
  const filters = useReportFilters();
  const query = useInventoryReport(
    "stock-in",
    { ...table.params, ...filters.values },
    inventoryApi.stockInReport,
  );
  const columns = useMemo<ColumnDef<StockEntry>[]>(
    () => [
      {
        accessorKey: "entry_date",
        header: t("fields.date"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.entry_date} />,
      },
      {
        id: "item_name",
        accessorKey: "item_name",
        header: t("fields.item"),
        enableSorting: true,
        enableHiding: false,
      },
      { accessorKey: "category_name", header: t("fields.category") },
      { accessorKey: "store_name", header: t("fields.store") },
      {
        accessorKey: "supplier_name",
        header: t("fields.supplier"),
        cell: ({ row }) => row.original.supplier_name ?? "—",
      },
      {
        accessorKey: "quantity",
        header: t("fields.quantity"),
        enableSorting: true,
        meta: { cellClassName: "tabular-nums" },
        cell: ({ row }) => `${row.original.quantity} ${row.original.unit}`,
      },
      {
        accessorKey: "unit_price",
        header: t("fields.unit_price"),
        meta: { cellClassName: "text-end", headerClassName: "text-end" },
        cell: ({ row }) => <Money value={row.original.unit_price} />,
      },
      {
        accessorKey: "total_amount",
        header: t("fields.total"),
        enableSorting: true,
        meta: { cellClassName: "text-end", headerClassName: "text-end" },
        cell: ({ row }) => <Money value={row.original.total_amount} />,
      },
      {
        accessorKey: "reference",
        header: t("fields.reference"),
        cell: ({ row }) => row.original.reference ?? "—",
      },
    ],
    [t],
  );
  return (
    <DataTable
      label={t("reports.stock-in.title")}
      columns={columns}
      data={query.data}
      state={table}
      isLoading={query.isPending}
      isFetching={query.isFetching}
      error={query.error}
      onRetry={() => void query.refetch()}
      getRowId={(row) => String(row.id)}
      searchPlaceholder={t("stock.search")}
      toolbar={
        <>
          <Filters filters={filters} onChange={table.resetPage} withSupplier />
          <CsvButton
            onClick={() =>
              void inventoryApi.reportCsv("stock-in", { ...filters.values, q: table.params.q })
            }
          />
        </>
      }
    />
  );
}

function IssueReport() {
  const t = useTranslations("inventory");
  const table = useDataTableState({ defaultSort: "-issued_on" });
  const filters = useReportFilters();
  const [recipientType, setRecipientType] = useState<RecipientType | undefined>();
  const [overdue, setOverdue] = useState(false);
  const params: InventoryReportParams = {
    date_from: filters.values.date_from,
    date_to: filters.values.date_to,
    category_id: filters.values.category_id,
    recipient_type: recipientType,
    overdue: overdue || undefined,
  };
  const query = useInventoryReport(
    "issues",
    { ...table.params, ...params },
    inventoryApi.issueReport,
  );
  const columns = useMemo<ColumnDef<Issue>[]>(
    () => [
      {
        accessorKey: "issued_on",
        header: t("fields.issued_on"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.issued_on} />,
      },
      {
        id: "item_name",
        accessorKey: "item_name",
        header: t("fields.item"),
        enableSorting: true,
        enableHiding: false,
      },
      {
        id: "recipient",
        header: t("issues.issued_to"),
        meta: { csv: (row: Issue) => row.recipient_name },
        cell: ({ row }) => (
          <div>
            <p>{row.original.recipient_name}</p>
            <p className="text-xs text-muted-foreground">
              {t(`recipient_types.${row.original.recipient_type}`)}
            </p>
          </div>
        ),
      },
      {
        accessorKey: "quantity",
        header: t("fields.quantity"),
        enableSorting: true,
        meta: { cellClassName: "tabular-nums" },
        cell: ({ row }) =>
          `${row.original.quantity - row.original.returned_quantity}/${row.original.quantity} ${row.original.unit}`,
      },
      {
        accessorKey: "expected_return_on",
        header: t("fields.expected_return_on"),
        enableSorting: true,
        cell: ({ row }) =>
          row.original.expected_return_on ? (
            <DateText value={row.original.expected_return_on} />
          ) : (
            "—"
          ),
      },
      {
        accessorKey: "status",
        header: t("status"),
        meta: { csv: (row: Issue) => row.status },
        cell: ({ row }) => <IssueStatusBadge issue={row.original} />,
      },
      {
        accessorKey: "issued_by",
        header: t("reports.issued_by"),
        cell: ({ row }) => row.original.issued_by ?? "—",
      },
    ],
    [t],
  );
  return (
    <DataTable
      label={t("reports.issues.title")}
      columns={columns}
      data={query.data}
      state={table}
      isLoading={query.isPending}
      isFetching={query.isFetching}
      error={query.error}
      onRetry={() => void query.refetch()}
      getRowId={(row) => String(row.id)}
      searchPlaceholder={t("issues.search")}
      toolbar={
        <>
          <Filters filters={filters} onChange={table.resetPage} withStore={false} />
          <FilterSelect
            label={t("issues.recipient_type")}
            value={recipientType}
            onChange={(v) => {
              setRecipientType(v as RecipientType | undefined);
              table.resetPage();
            }}
            options={(["staff", "student", "department"] as const).map((r) => ({
              value: r,
              label: t(`recipient_types.${r}`),
            }))}
          />
          <div className="flex items-center gap-2">
            <Checkbox
              id="inventory-overdue-only"
              checked={overdue}
              onCheckedChange={(checked) => {
                setOverdue(checked === true);
                table.resetPage();
              }}
            />
            <Label htmlFor="inventory-overdue-only">{t("reports.overdue_only")}</Label>
          </div>
          <CsvButton
            onClick={() => void inventoryApi.reportCsv("issues", { ...params, q: table.params.q })}
          />
        </>
      }
    />
  );
}
