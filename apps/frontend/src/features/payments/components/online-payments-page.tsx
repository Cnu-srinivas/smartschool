"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { Printer, RefreshCw } from "lucide-react";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { Money } from "@/components/money";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { openReceipt } from "@/features/fees/api";
import { FilterSelect } from "@/features/fees/components/filters";
import { usePermission } from "@/lib/permissions";

import { paymentsApi, useIntents, usePaymentsMutation, type IntentListParams } from "../api";
import type { PaymentIntent } from "../schemas";

const STATUSES = ["created", "pending", "succeeded", "failed", "expired"] as const;
const TONES = {
  succeeded: "success",
  pending: "warning",
  created: "neutral",
  failed: "danger",
  expired: "neutral",
} as const;

export function OnlinePaymentsPage() {
  const t = useTranslations("payments");
  const table = useDataTableState({ defaultSort: "-created_at" });
  const [filters, setFilters] = useState<Pick<IntentListParams, "status" | "provider">>({});
  const query = useIntents({ ...table.params, ...filters });
  const canRecheck = usePermission("collect_fees", "add");
  const recheck = usePaymentsMutation(paymentsApi.recheck);

  const columns = useMemo<ColumnDef<PaymentIntent>[]>(
    () => [
      {
        accessorKey: "created_at",
        header: t("started"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.created_at} withTime />,
      },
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
      { accessorKey: "provider", header: t("provider") },
      { accessorKey: "public_ref", header: t("reference") },
      { accessorKey: "provider_payment_id", header: t("provider_payment_id") },
      {
        accessorKey: "amount",
        header: t("amount"),
        enableSorting: true,
        cell: ({ row }) => <Money value={row.original.amount} />,
      },
      {
        accessorKey: "status",
        header: t("status"),
        cell: ({ row }) => (
          <div>
            <StatusBadge
              status={row.original.status}
              label={t(`online.status.${row.original.status}`)}
              tone={TONES[row.original.status]}
            />
            {row.original.failure_reason ? (
              <div className="text-xs text-destructive">{row.original.failure_reason}</div>
            ) : null}
            {row.original.receipt_no ? (
              <div className="text-xs text-muted-foreground">{row.original.receipt_no}</div>
            ) : null}
          </div>
        ),
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm={["search_fees_payment:view", "online_fees_collection_report:view"]}>
      <PageHeader title={t("online.title")} description={t("online.description")} />
      <DataTable
        label={t("online.title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="online-payments"
        searchPlaceholder={t("online.search_placeholder")}
        toolbar={
          <>
            <FilterSelect
              label={t("status")}
              value={filters.status}
              onChange={(v) => {
                setFilters((f) => ({ ...f, status: v as IntentListParams["status"] }));
                table.resetPage();
              }}
              options={STATUSES.map((s) => ({ value: s, label: t(`online.status.${s}`) }))}
            />
            <FilterSelect
              label={t("provider")}
              value={filters.provider}
              onChange={(v) => {
                setFilters((f) => ({ ...f, provider: v as IntentListParams["provider"] }));
                table.resetPage();
              }}
              options={["stripe", "razorpay", "paypal"].map((p) => ({ value: p, label: p }))}
            />
          </>
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: t("online.recheck"),
                icon: RefreshCw,
                hidden: !canRecheck || row.status !== "pending",
                onSelect: () =>
                  recheck.mutate(row.id, {
                    onSuccess: (r) =>
                      toast.success(
                        t("online.rechecked", { status: t(`online.status.${r.status}`) }),
                      ),
                  }),
              },
              {
                label: t("print_receipt"),
                icon: Printer,
                hidden: row.fee_payment_id === null,
                onSelect: () => row.fee_payment_id !== null && void openReceipt(row.fee_payment_id),
              },
            ]}
          />
        )}
      />
    </RequirePermission>
  );
}
