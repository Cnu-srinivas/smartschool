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
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import type { PermissionKey } from "@/config/resources";
import { useCan, usePermission } from "@/lib/permissions";

import { libraryApi, useInventoryReport, useLoanReport, useSubjects } from "../api";
import type {
  InventoryReportRow,
  LibraryReportParams,
  LoanReportKind,
  LoanReportRow,
  LoanStatus,
  MemberType,
} from "../schemas";
import { FilterSelect, LoanStatusBadge, MemberTypeFilter } from "./common";

type ReportKey = LoanReportKind | "inventory";

const REPORTS: { key: ReportKey; perm: PermissionKey }[] = [
  { key: "issued", perm: "book_issue_report:view" },
  { key: "due", perm: "book_due_report:view" },
  { key: "inventory", perm: "book_inventory_report:view" },
  { key: "history", perm: "book_issue_return_report:view" },
];

export function LibraryReportsPage() {
  const t = useTranslations("library.reports");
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
              {r.key === "inventory" ? <InventoryReport /> : <LoanReport kind={r.key} />}
            </TabsContent>
          ))}
        </Tabs>
      ) : null}
    </RequirePermission>
  );
}

function DateRange({
  from,
  to,
  onFrom,
  onTo,
}: {
  from: string | undefined;
  to: string | undefined;
  onFrom: (value: string | undefined) => void;
  onTo: (value: string | undefined) => void;
}) {
  const t = useTranslations("library.reports");
  return (
    <>
      <DatePicker
        className="w-full sm:w-44"
        value={from ?? null}
        onChange={(v) => onFrom(v ?? undefined)}
        placeholder={t("date_from")}
        aria-label={t("date_from")}
      />
      <DatePicker
        className="w-full sm:w-44"
        value={to ?? null}
        onChange={(v) => onTo(v ?? undefined)}
        placeholder={t("date_to")}
        aria-label={t("date_to")}
      />
    </>
  );
}

function LoanReport({ kind }: { kind: LoanReportKind }) {
  const t = useTranslations("library");
  const table = useDataTableState({ defaultSort: kind === "due" ? "due_on" : "-issued_on" });
  const [from, setFrom] = useState<string | undefined>();
  const [to, setTo] = useState<string | undefined>();
  const [memberType, setMemberType] = useState<MemberType | undefined>();
  const [status, setStatus] = useState<LoanStatus | undefined>();
  const [overdueOnly, setOverdueOnly] = useState(false);
  const filters: LibraryReportParams = {
    date_from: from,
    date_to: to,
    member_type: memberType,
    status: kind === "history" ? status : undefined,
    overdue_only: kind === "due" && overdueOnly ? true : undefined,
  };
  const query = useLoanReport(kind, { ...table.params, ...filters });
  const reset =
    <V,>(setter: (v: V) => void) =>
    (value: V) => {
      setter(value);
      table.resetPage();
    };

  const columns = useMemo<ColumnDef<LoanReportRow>[]>(
    () => [
      {
        id: "book_title",
        accessorKey: "book_title",
        header: t("fields.book"),
        enableSorting: true,
        enableHiding: false,
        cell: ({ row }) => (
          <div className="min-w-0">
            <p className="font-medium">{row.original.book_title}</p>
            <p className="text-xs text-muted-foreground" dir="ltr">
              {row.original.accession_no}
            </p>
          </div>
        ),
      },
      {
        id: "member",
        header: t("fields.member"),
        meta: { csv: (row: LoanReportRow) => `${row.member_name} (${row.card_no})` },
        cell: ({ row }) => (
          <div className="min-w-0">
            <p>{row.original.member_name}</p>
            <p className="text-xs text-muted-foreground">
              {[
                t(`member_types.${row.original.member_type}`),
                row.original.member_code,
                row.original.class_section,
              ]
                .filter(Boolean)
                .join(" · ")}
            </p>
          </div>
        ),
      },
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
        cell: ({ row }) => <DateText value={row.original.due_on} />,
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
        meta: { csv: (row: LoanReportRow) => row.status },
        cell: ({ row }) => <LoanStatusBadge loan={row.original} />,
      },
      {
        accessorKey: "days_overdue",
        header: t("reports.days_overdue"),
        meta: { cellClassName: "tabular-nums" },
      },
      {
        id: "fine",
        header: t("fields.fine"),
        meta: {
          csv: (row: LoanReportRow) =>
            row.status === "issued" ? row.fine_estimate : row.fines_charged,
          cellClassName: "text-end",
          headerClassName: "text-end",
        },
        cell: ({ row }) => (
          <Money
            value={
              row.original.status === "issued"
                ? row.original.fine_estimate
                : row.original.fines_charged
            }
          />
        ),
      },
    ],
    [t],
  );

  return (
    <DataTable
      label={t(`reports.${kind}.title`)}
      columns={columns}
      data={query.data}
      state={table}
      isLoading={query.isPending}
      isFetching={query.isFetching}
      error={query.error}
      onRetry={() => void query.refetch()}
      getRowId={(row) => String(row.loan_id)}
      searchPlaceholder={t("reports.search")}
      toolbar={
        <>
          <DateRange from={from} to={to} onFrom={reset(setFrom)} onTo={reset(setTo)} />
          <MemberTypeFilter value={memberType} onChange={reset(setMemberType)} />
          {kind === "history" ? (
            <FilterSelect
              label={t("status")}
              value={status}
              onChange={(v) => reset(setStatus)(v as LoanStatus | undefined)}
              options={(["issued", "returned", "lost"] as const).map((s) => ({
                value: s,
                label: t(`loan_status.${s}`),
              }))}
            />
          ) : null}
          {kind === "due" ? (
            <div className="flex items-center gap-2">
              <Checkbox
                id="overdue-only"
                checked={overdueOnly}
                onCheckedChange={(checked) => reset(setOverdueOnly)(checked === true)}
              />
              <Label htmlFor="overdue-only">{t("reports.overdue_only")}</Label>
            </div>
          ) : null}
          <Button
            variant="outline"
            className="sm:ms-auto"
            onClick={() => void libraryApi.loanReportCsv(kind, { ...filters, q: table.params.q })}
          >
            <Download data-icon="inline-start" aria-hidden />
            {t("reports.export_csv")}
          </Button>
        </>
      }
    />
  );
}

function countColumn(key: keyof InventoryReportRow, label: string): ColumnDef<InventoryReportRow> {
  return {
    accessorKey: key,
    header: label,
    meta: { cellClassName: "tabular-nums text-end", headerClassName: "text-end" },
  };
}

function InventoryReport() {
  const t = useTranslations("library");
  const table = useDataTableState({ defaultSort: "title" });
  const [from, setFrom] = useState<string | undefined>();
  const [to, setTo] = useState<string | undefined>();
  const [subject, setSubject] = useState<string | undefined>();
  const subjects = useSubjects(usePermission("book", "view"));
  const filters: LibraryReportParams = { date_from: from, date_to: to, subject };
  const query = useInventoryReport({ ...table.params, ...filters });
  const reset =
    <V,>(setter: (v: V) => void) =>
    (value: V) => {
      setter(value);
      table.resetPage();
    };
  const columns = useMemo<ColumnDef<InventoryReportRow>[]>(
    () => [
      {
        accessorKey: "title",
        header: t("fields.title"),
        enableSorting: true,
        enableHiding: false,
        cell: ({ row }) => (
          <div className="min-w-0">
            <p className="font-medium">{row.original.title}</p>
            <p className="text-xs text-muted-foreground">{row.original.author ?? ""}</p>
          </div>
        ),
      },
      {
        accessorKey: "subject",
        header: t("fields.subject"),
        enableSorting: true,
        cell: ({ row }) => row.original.subject ?? "—",
      },
      {
        accessorKey: "acquired_on",
        header: t("fields.acquired_on"),
        enableSorting: true,
        cell: ({ row }) =>
          row.original.acquired_on ? <DateText value={row.original.acquired_on} /> : "—",
      },
      countColumn("total_copies", t("reports.copies")),
      countColumn("available", t("copy_status.available")),
      countColumn("issued", t("copy_status.issued")),
      countColumn("lost", t("copy_status.lost")),
      countColumn("damaged", t("copy_status.damaged")),
      countColumn("withdrawn", t("copy_status.withdrawn")),
    ],
    [t],
  );
  return (
    <DataTable
      label={t("reports.inventory.title")}
      columns={columns}
      data={query.data}
      state={table}
      isLoading={query.isPending}
      isFetching={query.isFetching}
      error={query.error}
      onRetry={() => void query.refetch()}
      getRowId={(row) => String(row.book_id)}
      searchPlaceholder={t("books.search")}
      toolbar={
        <>
          <DateRange from={from} to={to} onFrom={reset(setFrom)} onTo={reset(setTo)} />
          <FilterSelect
            label={t("fields.subject")}
            allLabel={t("all_subjects")}
            value={subject}
            onChange={reset(setSubject)}
            options={(subjects.data ?? []).map((s) => ({ value: s, label: s }))}
          />
          <Button
            variant="outline"
            className="sm:ms-auto"
            onClick={() => void libraryApi.inventoryReportCsv({ ...filters, q: table.params.q })}
          >
            <Download data-icon="inline-start" aria-hidden />
            {t("reports.export_csv")}
          </Button>
        </>
      }
    />
  );
}
