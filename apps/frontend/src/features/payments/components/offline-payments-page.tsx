"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { Check, FileImage, Printer, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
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
import { openReceipt } from "@/features/fees/api";
import { FilterSelect } from "@/features/fees/components/filters";
import { usePermission } from "@/lib/permissions";

import {
  openSlip,
  paymentsApi,
  useOfflineSubmissions,
  usePaymentsMutation,
  type OfflineListParams,
} from "../api";
import type { OfflineSubmission } from "../schemas";

type Review = { kind: "approve" | "reject"; row: OfflineSubmission } | null;

export function OfflinePaymentsPage() {
  const t = useTranslations("payments");
  const table = useDataTableState({ defaultSort: "-created_at" });
  const [status, setStatus] = useState<OfflineListParams["status"]>("pending");
  const query = useOfflineSubmissions({ ...table.params, status });
  const canReview = usePermission("offline_bank_payment", "edit");
  const [review, setReview] = useState<Review>(null);

  const columns = useMemo<ColumnDef<OfflineSubmission>[]>(
    () => [
      {
        accessorKey: "created_at",
        header: t("submitted"),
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
      {
        accessorKey: "paid_on",
        header: t("paid_on"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.paid_on} />,
      },
      { accessorKey: "reference", header: t("reference") },
      { accessorKey: "bank_from", header: t("bank_from") },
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
            <StatusBadge status={row.original.status} />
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
    <RequirePermission perm="offline_bank_payment:view">
      <PageHeader title={t("offline.title")} description={t("offline.description")} />
      <DataTable
        label={t("offline.title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="offline-payments"
        toolbar={
          <FilterSelect
            label={t("status")}
            value={status}
            onChange={(v) => {
              setStatus(v as OfflineListParams["status"]);
              table.resetPage();
            }}
            options={(["pending", "approved", "rejected"] as const).map((s) => ({
              value: s,
              label: t(`offline.${s}`),
            }))}
          />
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: t("offline.view_slip"),
                icon: FileImage,
                onSelect: () => void openSlip(row.id),
              },
              {
                label: t("offline.approve"),
                icon: Check,
                onSelect: () => setReview({ kind: "approve", row }),
                hidden: !canReview || row.status !== "pending",
              },
              {
                label: t("offline.reject"),
                icon: X,
                destructive: true,
                onSelect: () => setReview({ kind: "reject", row }),
                hidden: !canReview || row.status !== "pending",
              },
              {
                label: t("print_receipt"),
                icon: Printer,
                onSelect: () => row.payment_id !== null && void openReceipt(row.payment_id),
                hidden: row.payment_id === null,
              },
            ]}
          />
        )}
      />
      <ReviewDialog review={review} onClose={() => setReview(null)} />
    </RequirePermission>
  );
}

function ReviewDialog({ review, onClose }: { review: Review; onClose: () => void }) {
  const t = useTranslations("payments");
  const tCommon = useTranslations("common");
  const [note, setNote] = useState("");
  const approve = usePaymentsMutation((id: number) =>
    paymentsApi.approve(id, { note: note.trim() || null }),
  );
  const reject = usePaymentsMutation((id: number) => paymentsApi.reject(id, note.trim()));
  const isReject = review?.kind === "reject";
  const mutation = isReject ? reject : approve;
  const close = () => {
    setNote("");
    onClose();
  };
  return (
    <Dialog open={review !== null} onOpenChange={(open) => !open && close()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>
            {isReject ? t("offline.reject_title") : t("offline.approve_title")}
          </DialogTitle>
          <DialogDescription>
            {review ? (
              <>
                {review.row.student_name} · <Money value={review.row.amount} /> ·{" "}
                {review.row.reference}
              </>
            ) : null}
          </DialogDescription>
        </DialogHeader>
        {!isReject ? <p className="text-sm">{t("offline.approve_hint")}</p> : null}
        <div className="space-y-2">
          <Label htmlFor="review-note">
            {t("offline.note")}
            {isReject ? " *" : ""}
          </Label>
          <Textarea id="review-note" value={note} onChange={(e) => setNote(e.target.value)} />
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={close}>
            {tCommon("cancel")}
          </Button>
          <Button
            variant={isReject ? "destructive" : "default"}
            disabled={mutation.isPending || (isReject && note.trim().length < 3)}
            onClick={() =>
              review &&
              mutation.mutate(review.row.id, {
                onSuccess: (r) => {
                  toast.success(
                    isReject
                      ? t("offline.rejected_toast")
                      : t("offline.approved_toast", { receipt: r.receipt_no ?? "" }),
                  );
                  close();
                },
              })
            }
          >
            {isReject ? t("offline.reject") : t("offline.approve")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
