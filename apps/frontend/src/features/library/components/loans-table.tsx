"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { AlertTriangle, CornerDownLeft, RefreshCw } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { Money } from "@/components/money";
import { usePermission } from "@/lib/permissions";
import { useFormatters } from "@/lib/use-formatters";

import { libraryApi, useLibraryMutation, useLoans } from "../api";
import type { Loan, LoanListParams, LoanStatus, MemberType } from "../schemas";
import { FilterSelect, LoanStatusBadge, MemberTypeFilter } from "./common";
import { LostDialog, ReturnDialog } from "./loan-dialogs";

type StatusFilter = "open" | "overdue" | LoanStatus;

/** Loans list with return / renew / lost actions (issue desk and member page). */
export function LoansTable({
  memberId,
  defaultStatus = "open",
  showMember = true,
}: {
  memberId?: number;
  /** "all" = no status filter. */
  defaultStatus?: StatusFilter | "all";
  showMember?: boolean;
}) {
  const t = useTranslations("library");
  const { money, date } = useFormatters();
  const canEdit = usePermission("book_issue_return", "edit");
  const table = useDataTableState({ defaultSort: "-issued_on", defaultSize: 10 });
  const [status, setStatus] = useState<StatusFilter | undefined>(
    defaultStatus === "all" ? undefined : defaultStatus,
  );
  const [memberType, setMemberType] = useState<MemberType | undefined>();
  const params: LoanListParams = {
    ...table.params,
    member_id: memberId,
    member_type: memberType,
    status: status === "open" || status === "overdue" ? "issued" : status,
    overdue: status === "overdue" ? true : undefined,
  };
  const query = useLoans(params);
  const [returning, setReturning] = useState<Loan | null>(null);
  const [losing, setLosing] = useState<Loan | null>(null);
  const [renewing, setRenewing] = useState<Loan | null>(null);
  const returnLoan = useLibraryMutation(
    ({ id, body }: { id: number; body: Record<string, unknown> }) =>
      libraryApi.returnLoan(id, body),
  );
  const lostLoan = useLibraryMutation(
    ({ id, body }: { id: number; body: Record<string, unknown> }) => libraryApi.lostLoan(id, body),
  );
  const renew = useLibraryMutation((id: number) => libraryApi.renewLoan(id));

  const fineToast = (loan: Loan) => {
    const charged = loan.fines.filter((f) => f.status === "unpaid");
    if (charged.length === 0) return;
    const total = charged.reduce((sum, f) => sum + Number(f.amount), 0).toFixed(2);
    toast.warning(t("fines.charged", { amount: money(total) }));
  };

  const columns = useMemo<ColumnDef<Loan>[]>(
    () => [
      {
        id: "book_title",
        accessorKey: "book_title",
        header: t("fields.book"),
        enableSorting: true,
        enableHiding: false,
        cell: ({ row }) => (
          <div className="min-w-0">
            <Link
              href={`/admin/library/books/${row.original.book_id}`}
              className="font-medium hover:underline"
            >
              {row.original.book_title}
            </Link>
            <p className="text-xs text-muted-foreground" dir="ltr">
              {row.original.accession_no}
            </p>
          </div>
        ),
      },
      ...(showMember
        ? [
            {
              id: "member",
              header: t("fields.member"),
              meta: { csv: (row: Loan) => `${row.member_name} (${row.card_no})` },
              cell: ({ row }) => (
                <div className="min-w-0">
                  <Link
                    href={`/admin/library/members/${row.original.member_id}`}
                    className="hover:underline"
                  >
                    {row.original.member_name}
                  </Link>
                  <p className="text-xs text-muted-foreground">
                    {t(`member_types.${row.original.member_type}`)} · {row.original.card_no}
                  </p>
                </div>
              ),
            } as ColumnDef<Loan>,
          ]
        : []),
      {
        accessorKey: "issued_on",
        header: t("fields.issued_on"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.issued_on} />,
      },
      {
        accessorKey: "due_on",
        header: t("fields.due_on"),
        enableSorting: true,
        cell: ({ row }) => (
          <span
            className={
              row.original.days_overdue > 0 && row.original.status === "issued"
                ? "text-destructive"
                : undefined
            }
          >
            <DateText value={row.original.due_on} />
            {row.original.renew_count > 0 ? (
              <span className="ms-1 text-xs text-muted-foreground">
                {t("loans.renewed", { count: row.original.renew_count })}
              </span>
            ) : null}
          </span>
        ),
      },
      {
        accessorKey: "returned_on",
        header: t("fields.returned_on"),
        enableSorting: true,
        cell: ({ row }) =>
          row.original.returned_on ? <DateText value={row.original.returned_on} /> : "—",
      },
      {
        accessorKey: "status",
        header: t("status"),
        enableSorting: true,
        meta: { csv: (row: Loan) => row.status },
        cell: ({ row }) => (
          <div className="flex flex-col items-start gap-1">
            <LoanStatusBadge loan={row.original} />
            {row.original.status === "issued" && row.original.days_overdue > 0 ? (
              <span className="text-xs text-muted-foreground">
                {t("loans.days_late", { days: row.original.days_overdue })}
              </span>
            ) : null}
          </div>
        ),
      },
      {
        id: "fine",
        header: t("fields.fine"),
        meta: {
          csv: (row: Loan) =>
            row.status === "issued"
              ? row.fine_estimate
              : row.fines.reduce((s, f) => s + Number(f.amount), 0).toFixed(2),
          cellClassName: "text-end",
          headerClassName: "text-end",
        },
        cell: ({ row }) => {
          if (row.original.status === "issued") {
            return Number(row.original.fine_estimate) > 0 ? (
              <span className="text-destructive" title={t("loans.fine_estimate_hint")}>
                <Money value={row.original.fine_estimate} />
              </span>
            ) : (
              "—"
            );
          }
          const total = row.original.fines.reduce((s, f) => s + Number(f.amount), 0);
          return total > 0 ? <Money value={total.toFixed(2)} /> : "—";
        },
      },
    ],
    [t, showMember],
  );

  return (
    <>
      <DataTable
        label={t("loans.title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        searchPlaceholder={t("loans.search")}
        exportFileName="library-loans"
        toolbar={
          <>
            <FilterSelect
              label={t("status")}
              allLabel={t("loans.all_loans")}
              value={status}
              onChange={(v) => {
                setStatus(v as StatusFilter | undefined);
                table.resetPage();
              }}
              options={[
                { value: "open", label: t("loans.open") },
                { value: "overdue", label: t("loan_status.overdue") },
                { value: "returned", label: t("loan_status.returned") },
                { value: "lost", label: t("loan_status.lost") },
              ]}
            />
            {memberId ? null : (
              <MemberTypeFilter
                value={memberType}
                onChange={(v) => {
                  setMemberType(v);
                  table.resetPage();
                }}
              />
            )}
          </>
        }
        rowActions={(row) =>
          row.status === "issued" ? (
            <RowActions
              actions={[
                {
                  label: t("return.action"),
                  icon: CornerDownLeft,
                  onSelect: () => setReturning(row),
                  hidden: !canEdit,
                },
                {
                  label: t("loans.renew"),
                  icon: RefreshCw,
                  onSelect: () => setRenewing(row),
                  hidden: !canEdit,
                },
                {
                  label: t("lost.action"),
                  icon: AlertTriangle,
                  destructive: true,
                  onSelect: () => setLosing(row),
                  hidden: !canEdit,
                },
              ]}
            />
          ) : null
        }
      />
      <ReturnDialog
        loan={returning}
        pending={returnLoan.isPending}
        onClose={() => setReturning(null)}
        onSubmit={(body, setError) =>
          returning &&
          returnLoan.mutate(
            { id: returning.id, body },
            {
              onSuccess: (loan) => {
                toast.success(t("return.done", { title: loan.book_title }));
                fineToast(loan);
                setReturning(null);
              },
              onError: setError,
            },
          )
        }
      />
      <LostDialog
        loan={losing}
        pending={lostLoan.isPending}
        onClose={() => setLosing(null)}
        onSubmit={(body, setError) =>
          losing &&
          lostLoan.mutate(
            { id: losing.id, body },
            {
              onSuccess: (loan) => {
                toast.success(t("lost.done", { title: loan.book_title }));
                fineToast(loan);
                setLosing(null);
              },
              onError: setError,
            },
          )
        }
      />
      {renewing ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setRenewing(null)}
          title={t("loans.renew_title", { title: renewing.book_title })}
          description={t("loans.renew_description")}
          confirmLabel={t("loans.renew")}
          pending={renew.isPending}
          onConfirm={() =>
            renew.mutate(renewing.id, {
              onSuccess: (loan) => {
                toast.success(t("loans.renewed_until", { date: date(loan.due_on) }));
                setRenewing(null);
              },
            })
          }
        />
      ) : null}
    </>
  );
}
