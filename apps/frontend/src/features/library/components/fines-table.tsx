"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { BadgeCheck, CircleSlash } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { Money } from "@/components/money";
import { usePermission } from "@/lib/permissions";

import { libraryApi, useFines, useLibraryMutation } from "../api";
import type { Fine, FineStatus } from "../schemas";
import { FilterSelect, FineStatusBadge } from "./common";
import { WaiveDialog } from "./loan-dialogs";

/** Library fines with pay / waive (settled in the library, never posted into fees). */
export function FinesTable({ memberId }: { memberId?: number }) {
  const t = useTranslations("library");
  const canEdit = usePermission("book_issue_return", "edit");
  const table = useDataTableState({ defaultSort: "-created_at", defaultSize: 10 });
  const [status, setStatus] = useState<FineStatus | undefined>("unpaid");
  const query = useFines({ ...table.params, status, member_id: memberId });
  const [paying, setPaying] = useState<Fine | null>(null);
  const [waiving, setWaiving] = useState<Fine | null>(null);
  const pay = useLibraryMutation((id: number) => libraryApi.payFine(id));
  const waive = useLibraryMutation(({ id, reason }: { id: number; reason: string }) =>
    libraryApi.waiveFine(id, reason),
  );

  const columns = useMemo<ColumnDef<Fine>[]>(
    () => [
      {
        id: "member",
        header: t("fields.member"),
        enableHiding: false,
        meta: { csv: (row: Fine) => `${row.member_name} (${row.card_no})` },
        cell: ({ row }) => (
          <div className="min-w-0">
            <Link
              href={`/admin/library/members/${row.original.member_id}`}
              className="hover:underline"
            >
              {row.original.member_name}
            </Link>
            <p className="text-xs text-muted-foreground">{row.original.card_no}</p>
          </div>
        ),
      },
      {
        accessorKey: "book_title",
        header: t("fields.book"),
        cell: ({ row }) => (
          <div className="min-w-0">
            <p className="truncate">{row.original.book_title}</p>
            <p className="text-xs text-muted-foreground" dir="ltr">
              {row.original.accession_no}
            </p>
          </div>
        ),
      },
      {
        accessorKey: "reason",
        header: t("fines.reason"),
        meta: { csv: (row: Fine) => row.reason },
        cell: ({ row }) => (
          <span>
            {t(`fine_reason.${row.original.reason}`)}
            {row.original.days_overdue ? (
              <span className="block text-xs text-muted-foreground">
                {t("loans.days_late", { days: row.original.days_overdue })}
              </span>
            ) : null}
          </span>
        ),
      },
      {
        accessorKey: "amount",
        header: t("fines.amount"),
        enableSorting: true,
        meta: { cellClassName: "text-end", headerClassName: "text-end" },
        cell: ({ row }) => <Money value={row.original.amount} />,
      },
      {
        accessorKey: "status",
        header: t("status"),
        enableSorting: true,
        cell: ({ row }) => (
          <div className="flex flex-col items-start gap-1">
            <FineStatusBadge status={row.original.status} />
            {row.original.note ? (
              <span className="text-xs text-muted-foreground">{row.original.note}</span>
            ) : null}
          </div>
        ),
      },
      {
        accessorKey: "created_at",
        header: t("fines.charged_on"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.created_at} />,
      },
      {
        accessorKey: "settled_on",
        header: t("fines.settled_on"),
        enableSorting: true,
        cell: ({ row }) =>
          row.original.settled_on ? <DateText value={row.original.settled_on} /> : "—",
      },
    ],
    [t],
  );

  return (
    <>
      <DataTable
        label={t("fines.title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        searchPlaceholder={t("fines.search")}
        exportFileName="library-fines"
        toolbar={
          <FilterSelect
            label={t("status")}
            value={status}
            onChange={(v) => {
              setStatus(v as FineStatus | undefined);
              table.resetPage();
            }}
            options={(["unpaid", "paid", "waived"] as const).map((s) => ({
              value: s,
              label: t(`fine_status.${s}`),
            }))}
          />
        }
        rowActions={(row) =>
          row.status === "unpaid" ? (
            <RowActions
              actions={[
                {
                  label: t("fines.mark_paid"),
                  icon: BadgeCheck,
                  onSelect: () => setPaying(row),
                  hidden: !canEdit,
                },
                {
                  label: t("fines.waive"),
                  icon: CircleSlash,
                  onSelect: () => setWaiving(row),
                  hidden: !canEdit,
                },
              ]}
            />
          ) : null
        }
      />
      {paying ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setPaying(null)}
          title={t("fines.pay_title")}
          description={t("fines.pay_description", { member: paying.member_name })}
          confirmLabel={t("fines.mark_paid")}
          pending={pay.isPending}
          onConfirm={() =>
            pay.mutate(paying.id, {
              onSuccess: () => {
                toast.success(t("fines.paid"));
                setPaying(null);
              },
            })
          }
        />
      ) : null}
      <WaiveDialog
        open={waiving !== null}
        pending={waive.isPending}
        onClose={() => setWaiving(null)}
        onSubmit={(reason) =>
          waiving &&
          waive.mutate(
            { id: waiving.id, reason },
            {
              onSuccess: () => {
                toast.success(t("fines.waived"));
                setWaiving(null);
              },
            },
          )
        }
      />
    </>
  );
}
