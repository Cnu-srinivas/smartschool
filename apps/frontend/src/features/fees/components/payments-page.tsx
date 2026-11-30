"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { Printer, Undo2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { DatePicker } from "@/components/form";
import { Money } from "@/components/money";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { usePermission } from "@/lib/permissions";

import { feesApi, openReceipt, useFeesMutation, usePayments } from "../api";
import { PAYMENT_METHODS, type Payment, type PaymentListParams } from "../schemas";
import { FilterSelect } from "./filters";

export function PaymentsPage() {
  const t = useTranslations("fees");
  const table = useDataTableState({ defaultSort: "-paid_at" });
  const [filters, setFilters] = useState<Omit<PaymentListParams, keyof typeof table.params>>({});
  const query = usePayments({ ...table.params, ...filters });
  const canReverse = usePermission("collect_fees", "delete");
  const [reversing, setReversing] = useState<Payment | null>(null);

  const setFilter = (patch: Partial<PaymentListParams>) => {
    setFilters((f) => ({ ...f, ...patch }));
    table.resetPage();
  };

  const columns = useMemo<ColumnDef<Payment>[]>(
    () => [
      {
        accessorKey: "receipt_no",
        header: t("receipt_no"),
        enableSorting: true,
        enableHiding: false,
      },
      {
        accessorKey: "paid_at",
        header: t("paid_at"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.paid_at} withTime />,
      },
      {
        accessorKey: "student_name",
        header: t("student"),
        cell: ({ row }) => (
          <div>
            {row.original.student_name}
            <div className="text-xs text-muted-foreground">
              {row.original.admission_no} · {row.original.class_section_label ?? "—"}
            </div>
          </div>
        ),
      },
      {
        accessorKey: "method",
        header: t("method"),
        meta: { csv: (row) => t(`methods.${row.method}`) },
        cell: ({ row }) => (
          <div>
            {t(`methods.${row.original.method}`)}
            {row.original.provider ? (
              <div className="text-xs text-muted-foreground">{row.original.provider}</div>
            ) : null}
          </div>
        ),
      },
      { accessorKey: "reference", header: t("reference") },
      { accessorKey: "collected_by_name", header: t("collected_by") },
      {
        accessorKey: "amount",
        header: t("amount"),
        enableSorting: true,
        cell: ({ row }) => <Money value={row.original.amount} />,
      },
      {
        accessorKey: "status",
        header: t("status"),
        cell: ({ row }) =>
          row.original.status === "reversed" ? (
            <StatusBadge status="reversed" tone="danger" label={t("reversed")} />
          ) : (
            <StatusBadge status="paid" />
          ),
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm={["search_fees_payment:view", "collect_fees:view"]}>
      <PageHeader title={t("payments.title")} description={t("payments.description")} />
      <DataTable
        label={t("payments.title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="fee-payments"
        searchPlaceholder={t("payments.search_placeholder")}
        toolbar={
          <>
            <DatePicker
              value={filters.date_from ?? null}
              onChange={(v) => setFilter({ date_from: v ?? undefined })}
              placeholder={t("date_from")}
            />
            <DatePicker
              value={filters.date_to ?? null}
              onChange={(v) => setFilter({ date_to: v ?? undefined })}
              placeholder={t("date_to")}
            />
            <FilterSelect
              label={t("method")}
              value={filters.method}
              onChange={(v) => setFilter({ method: v as PaymentListParams["method"] })}
              options={PAYMENT_METHODS.map((m) => ({ value: m, label: t(`methods.${m}`) }))}
            />
            <FilterSelect
              label={t("status")}
              value={filters.status}
              onChange={(v) => setFilter({ status: v as PaymentListParams["status"] })}
              options={[
                { value: "completed", label: t("completed") },
                { value: "reversed", label: t("reversed") },
              ]}
            />
          </>
        }
        rowActions={(payment) => (
          <RowActions
            actions={[
              {
                label: t("print_receipt"),
                icon: Printer,
                onSelect: () => void openReceipt(payment.id),
              },
              {
                label: t("payments.reverse"),
                icon: Undo2,
                destructive: true,
                onSelect: () => setReversing(payment),
                hidden: !canReverse,
                disabled: payment.status === "reversed",
              },
            ]}
          />
        )}
      />
      <ReverseDialog payment={reversing} onClose={() => setReversing(null)} />
    </RequirePermission>
  );
}

function ReverseDialog({ payment, onClose }: { payment: Payment | null; onClose: () => void }) {
  const t = useTranslations("fees");
  const tCommon = useTranslations("common");
  const [reason, setReason] = useState("");
  const reverse = useFeesMutation(({ id, reason: r }: { id: number; reason: string }) =>
    feesApi.reverse(id, r),
  );
  return (
    <Dialog
      open={payment !== null}
      onOpenChange={(open) => {
        if (!open) {
          setReason("");
          onClose();
        }
      }}
    >
      <DialogContent>
        <DialogHeader>
          <DialogTitle>
            {t("payments.reverse_title", { receipt: payment?.receipt_no ?? "" })}
          </DialogTitle>
          <DialogDescription>{t("payments.reverse_description")}</DialogDescription>
        </DialogHeader>
        <div className="space-y-2">
          <Label htmlFor="reverse-reason">{t("payments.reason")} *</Label>
          <Textarea
            id="reverse-reason"
            value={reason}
            maxLength={1000}
            onChange={(e) => setReason(e.target.value)}
          />
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            {tCommon("cancel")}
          </Button>
          <Button
            variant="destructive"
            disabled={!payment || reason.trim().length < 3 || reverse.isPending}
            onClick={() =>
              payment &&
              reverse.mutate(
                { id: payment.id, reason: reason.trim() },
                {
                  onSuccess: () => {
                    toast.success(t("payments.reversed_toast"));
                    setReason("");
                    onClose();
                  },
                },
              )
            }
          >
            {t("payments.reverse")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
