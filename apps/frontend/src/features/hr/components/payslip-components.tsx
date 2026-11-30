"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { format } from "date-fns";
import { CheckCircle2, Eye, FileDown, RotateCcw, Trash2, Wallet } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { type ReactNode, useEffect, useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import {
  DateField,
  EntityFormDialog,
  SelectField,
  TextField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";
import { Money } from "@/components/money";
import { StatusBadge } from "@/components/status-badge";
import { usePermission } from "@/lib/permissions";

import { hrApi, usePayrollMutation, usePayslips } from "../api";
import {
  PAYMENT_METHODS,
  paymentFormSchema,
  type PaymentFormValues,
  type Payslip,
  type PayslipListParams,
  type PayslipStatus,
} from "../schemas";
import { useMonthName } from "./month-picker";

export function PayslipStatusBadge({ status }: { status: PayslipStatus }) {
  const t = useTranslations("hr");
  return <StatusBadge status={status} label={t(`payslip_${status}`)} />;
}

export function PayDialog({ payslip, onClose }: { payslip: Payslip | null; onClose: () => void }) {
  const t = useTranslations("hr");
  const pay = usePayrollMutation((values: PaymentFormValues & { id: number }) =>
    hrApi.pay(values.id, {
      payment_method: values.payment_method,
      paid_on: values.paid_on,
      reference: values.reference || undefined,
      note: values.note || undefined,
    }),
  );
  const form = useForm<PaymentFormValues>({
    resolver: zodResolver(paymentFormSchema),
    defaultValues: { payment_method: "bank_transfer", paid_on: "", reference: "", note: "" },
  });
  useEffect(() => {
    if (payslip) {
      form.reset({
        payment_method: "bank_transfer",
        paid_on: format(new Date(), "yyyy-MM-dd"),
        reference: "",
        note: "",
      });
    }
  }, [payslip, form]);

  return (
    <EntityFormDialog
      open={payslip !== null}
      onOpenChange={(open) => !open && onClose()}
      title={t("mark_paid_title", { name: payslip?.staff_name ?? "" })}
      description={payslip ? <Money value={payslip.net} /> : null}
      form={form}
      pending={pay.isPending}
      submitLabel={t("mark_paid")}
      onSubmit={(values) =>
        payslip &&
        pay.mutate(
          { ...values, id: payslip.id },
          {
            onSuccess: () => {
              toast.success(t("payslip_marked_paid"));
              onClose();
            },
            onError: (error) =>
              applyServerErrors(error, form.setError, [
                "payment_method",
                "paid_on",
                "reference",
                "note",
              ]),
          },
        )
      }
    >
      <SelectField
        control={form.control}
        name="payment_method"
        label={t("payment_method")}
        required
        options={PAYMENT_METHODS.map((m) => ({ value: m, label: t(`method_${m}`) }))}
      />
      <DateField control={form.control} name="paid_on" label={t("paid_on")} required />
      <TextField control={form.control} name="reference" label={t("payment_reference")} />
      <TextareaField control={form.control} name="note" label={t("note")} />
    </EntityFormDialog>
  );
}

type Pending = { kind: "finalize" | "revert" | "delete"; payslip: Payslip } | null;

/** Payslip list with lifecycle actions (finalize, pay, revert, delete, PDF). */
export function PayslipsTable({
  filters,
  showStaff = true,
  toolbar,
}: {
  filters: Omit<PayslipListParams, "page" | "size" | "sort" | "q">;
  showStaff?: boolean;
  toolbar?: ReactNode;
}) {
  const t = useTranslations("hr");
  const router = useRouter();
  const monthName = useMonthName();
  const table = useDataTableState({ defaultSort: "staff_name" });
  const query = usePayslips({ ...table.params, ...filters });
  const canEdit = usePermission("staff_payroll", "edit");
  const canDelete = usePermission("staff_payroll", "delete");
  const [paying, setPaying] = useState<Payslip | null>(null);
  const [pending, setPending] = useState<Pending>(null);
  const action = usePayrollMutation(
    async ({ kind, id }: { kind: "finalize" | "revert" | "delete"; id: number }): Promise<void> => {
      if (kind === "finalize") await hrApi.finalize(id);
      else if (kind === "revert") await hrApi.revert(id);
      else await hrApi.deletePayslip(id);
    },
  );

  const columns = useMemo<ColumnDef<Payslip>[]>(() => {
    const cols: ColumnDef<Payslip>[] = [];
    if (showStaff) {
      cols.push({
        accessorKey: "staff_name",
        header: t("staff"),
        enableSorting: true,
        enableHiding: false,
        cell: ({ row }) => (
          <Link
            href={`/admin/hr/payroll/payslips/${row.original.id}`}
            className="font-medium hover:underline"
          >
            {row.original.staff_name}
            <span className="block text-xs text-muted-foreground">{row.original.employee_id}</span>
          </Link>
        ),
      });
      cols.push({ accessorKey: "department_name", header: t("department") });
    }
    cols.push(
      {
        id: "period",
        header: t("period"),
        enableSorting: true,
        meta: {
          label: t("period"),
          csv: (row) => `${row.year}-${String(row.month).padStart(2, "0")}`,
        },
        cell: ({ row }) => `${monthName(row.original.month)} ${row.original.year}`,
      },
      {
        accessorKey: "gross",
        header: t("gross"),
        cell: ({ row }) => <Money value={row.original.gross} />,
      },
      {
        accessorKey: "total_deductions",
        header: t("total_deductions"),
        cell: ({ row }) => <Money value={row.original.total_deductions} />,
      },
      {
        accessorKey: "net",
        header: t("net"),
        enableSorting: true,
        cell: ({ row }) => <Money value={row.original.net} className="font-semibold" />,
      },
      {
        accessorKey: "status",
        header: t("status"),
        enableSorting: true,
        cell: ({ row }) => <PayslipStatusBadge status={row.original.status} />,
      },
      {
        accessorKey: "paid_on",
        header: t("paid_on"),
        cell: ({ row }) => (row.original.paid_on ? <DateText value={row.original.paid_on} /> : "—"),
      },
    );
    return cols;
  }, [t, showStaff, monthName]);

  const confirmText = {
    finalize: {
      title: t("finalize_title"),
      description: t("finalize_description"),
      label: t("finalize"),
    },
    revert: { title: t("revert_title"), description: t("revert_description"), label: t("revert") },
    delete: {
      title: t("delete_payslip_title"),
      description: t("delete_payslip_description"),
      label: t("delete"),
    },
  };

  return (
    <>
      <DataTable
        label={t("payslips")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        searchable={showStaff}
        searchPlaceholder={t("search_staff")}
        toolbar={toolbar}
        exportFileName="payslips"
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: t("view"),
                icon: Eye,
                onSelect: () => router.push(`/admin/hr/payroll/payslips/${row.id}`),
              },
              {
                label: t("download_pdf"),
                icon: FileDown,
                onSelect: () => void hrApi.openPayslipPdf(row.id),
              },
              {
                label: t("finalize"),
                icon: CheckCircle2,
                hidden: !canEdit || row.status !== "draft",
                onSelect: () => setPending({ kind: "finalize", payslip: row }),
              },
              {
                label: t("mark_paid"),
                icon: Wallet,
                hidden: !canEdit || row.status !== "finalized",
                onSelect: () => setPaying(row),
              },
              {
                label: t("revert"),
                icon: RotateCcw,
                hidden: !canDelete || row.status === "draft",
                onSelect: () => setPending({ kind: "revert", payslip: row }),
              },
              {
                label: t("delete"),
                icon: Trash2,
                destructive: true,
                hidden: !canDelete || row.status !== "draft",
                onSelect: () => setPending({ kind: "delete", payslip: row }),
              },
            ]}
          />
        )}
      />
      <PayDialog payslip={paying} onClose={() => setPaying(null)} />
      <ConfirmDialog
        open={pending !== null}
        onOpenChange={(open) => !open && setPending(null)}
        title={pending ? confirmText[pending.kind].title : ""}
        description={pending ? confirmText[pending.kind].description : undefined}
        confirmLabel={pending ? confirmText[pending.kind].label : undefined}
        destructive={pending?.kind !== "finalize"}
        pending={action.isPending}
        onConfirm={() =>
          pending &&
          action.mutate(
            { kind: pending.kind, id: pending.payslip.id },
            {
              onSuccess: () => {
                toast.success(t("saved"));
                setPending(null);
              },
              onError: () => setPending(null),
            },
          )
        }
      />
    </>
  );
}
