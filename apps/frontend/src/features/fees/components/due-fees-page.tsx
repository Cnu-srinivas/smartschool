"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";

import { DataTable, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { Money } from "@/components/money";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";

import { useInvoices } from "../api";
import type { InvoiceSummary } from "../schemas";
import { ClassSectionFilter } from "./filters";

export function DueFeesPage() {
  const t = useTranslations("fees");
  const table = useDataTableState({ defaultSort: "-created_at" });
  const [classSectionId, setClassSectionId] = useState<number | undefined>();
  const query = useInvoices({
    ...table.params,
    only_due: true,
    status: "active",
    class_section_id: classSectionId,
  });
  const today = new Date().toISOString().slice(0, 10);

  const columns = useMemo<ColumnDef<InvoiceSummary>[]>(
    () => [
      {
        accessorKey: "student_name",
        header: t("student"),
        enableHiding: false,
        cell: ({ row }) => (
          <div>
            {row.original.student_name}
            <div className="text-xs text-muted-foreground">{row.original.admission_no}</div>
          </div>
        ),
      },
      { accessorKey: "class_section_label", header: t("class_section") },
      {
        accessorKey: "title",
        header: t("invoice"),
        enableSorting: true,
        cell: ({ row }) => (
          <div>
            {row.original.title}
            <div className="text-xs text-muted-foreground">{row.original.invoice_no}</div>
          </div>
        ),
      },
      {
        accessorKey: "next_due_date",
        header: t("due_date"),
        cell: ({ row }) => (
          <div className="flex items-center gap-2">
            <DateText value={row.original.next_due_date} />
            {row.original.next_due_date && row.original.next_due_date < today ? (
              <StatusBadge status="overdue" />
            ) : null}
          </div>
        ),
      },
      {
        accessorKey: "total_amount",
        header: t("total"),
        cell: ({ row }) => <Money value={row.original.total_amount} />,
      },
      {
        accessorKey: "total_balance",
        header: t("balance"),
        cell: ({ row }) => <Money value={row.original.total_balance} className="font-medium" />,
      },
    ],
    [t, today],
  );

  return (
    <RequirePermission perm={["search_due_fees:view", "collect_fees:view"]}>
      <PageHeader title={t("due.title")} description={t("due.description")} />
      <DataTable
        label={t("due.title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="due-fees"
        toolbar={
          <ClassSectionFilter
            value={classSectionId}
            onChange={(v) => {
              setClassSectionId(v);
              table.resetPage();
            }}
          />
        }
      />
    </RequirePermission>
  );
}
