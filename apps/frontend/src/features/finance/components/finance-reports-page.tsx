"use client";

import { Download } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState, type ReactNode } from "react";
import { toast } from "sonner";

import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { AsyncCombobox, DatePicker } from "@/components/form";
import { Money } from "@/components/money";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatCard } from "@/components/stat-card";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import type { PermissionKey } from "@/config/resources";
import { ClassSectionFilter, FilterSelect } from "@/features/fees/components/filters";
import { PAYMENT_METHODS, type StudentFeeSearchRow } from "@/features/fees/schemas";
import type { QueryParams } from "@/lib/api-types";
import { useCan } from "@/lib/permissions";

import { financeApi, useReport } from "../api";
import type {
  BalanceReport,
  DailyCollectionReport,
  FeeCollectionReport,
  FeeStatement,
  GroupTotal,
  IncomeExpenseReport,
  LedgerReport,
} from "../schemas";

type ReportKey =
  | "fee-collection"
  | "daily-collection"
  | "balances"
  | "fee-statement"
  | "online-collection"
  | "income"
  | "expense"
  | "income-vs-expense";

const REPORTS: { key: ReportKey; perms: PermissionKey[]; all?: boolean }[] = [
  { key: "fee-collection", perms: ["fees_collection_report:view"] },
  { key: "daily-collection", perms: ["daily_collection_report:view"] },
  {
    key: "balances",
    perms: [
      "balance_fees_report:view",
      "balance_fees_statement:view",
      "balance_fees_report_with_remark:view",
    ],
  },
  { key: "fee-statement", perms: ["fees_statement:view"] },
  { key: "online-collection", perms: ["online_fees_collection_report:view"] },
  { key: "income", perms: ["income_report:view", "income_group_report:view"] },
  { key: "expense", perms: ["expense_report:view", "expense_group_report:view"] },
  { key: "income-vs-expense", perms: ["income_report:view", "expense_report:view"], all: true },
];

const ALL_REPORT_PERMS = [...new Set(REPORTS.flatMap((r) => r.perms))];

function firstOfMonth(): string {
  const d = new Date();
  return new Date(Date.UTC(d.getFullYear(), d.getMonth(), 1)).toISOString().slice(0, 10);
}

export function FinanceReportsPage() {
  const t = useTranslations("finance");
  const can = useCan();
  const visible = REPORTS.filter((r) => (r.all ? r.perms.every(can) : r.perms.some(can)));
  const [tab, setTab] = useState<ReportKey | undefined>(visible[0]?.key);
  return (
    <RequirePermission perm={ALL_REPORT_PERMS}>
      <PageHeader title={t("reports.title")} description={t("reports.description")} />
      {visible.length === 0 ? (
        <EmptyState title={t("reports.none")} />
      ) : (
        <Tabs value={tab} onValueChange={(v) => setTab(v as ReportKey)}>
          <TabsList className="flex h-auto flex-wrap">
            {visible.map((r) => (
              <TabsTrigger key={r.key} value={r.key}>
                {t(`reports.${r.key}.title`)}
              </TabsTrigger>
            ))}
          </TabsList>
          {visible.map((r) => (
            <TabsContent key={r.key} value={r.key} className="pt-4">
              <ReportPanel report={r.key} />
            </TabsContent>
          ))}
        </Tabs>
      )}
    </RequirePermission>
  );
}

function ReportPanel({ report }: { report: ReportKey }) {
  const t = useTranslations("finance");
  const tFees = useTranslations("fees");
  const [dateFrom, setDateFrom] = useState<string | null>(firstOfMonth());
  const [dateTo, setDateTo] = useState<string | null>(new Date().toISOString().slice(0, 10));
  const [classSectionId, setClassSectionId] = useState<number | undefined>();
  const [method, setMethod] = useState<string | undefined>();
  const [groupBy, setGroupBy] = useState<string>(report === "online-collection" ? "day" : "method");
  const [studentId, setStudentId] = useState<number | null>(null);
  const [submitted, setSubmitted] = useState<{ path: string; params: QueryParams } | null>(null);

  const usesDates = !["balances", "fee-statement"].includes(report);
  const params: QueryParams = {
    ...(usesDates ? { date_from: dateFrom, date_to: dateTo } : {}),
    ...(report === "fee-collection"
      ? { method, class_section_id: classSectionId, group_by: groupBy }
      : {}),
    ...(report === "online-collection" ? { group_by: groupBy } : {}),
    ...(report === "balances" ? { class_section_id: classSectionId } : {}),
  };
  const path = report === "fee-statement" ? `fee-statement/${studentId ?? 0}` : report;
  const ready =
    report === "fee-statement" ? studentId !== null : !usesDates || Boolean(dateFrom && dateTo);
  const query = useReport<unknown>(
    submitted?.path ?? path,
    submitted?.params ?? {},
    submitted !== null,
  );

  const exportCsv = async () => {
    try {
      await financeApi.reportCsv(path, params, `${report}.csv`);
    } catch {
      toast.error(t("reports.export_failed"));
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        {usesDates ? (
          <>
            <Field label={t("date_from")} id={`${report}-from`}>
              <DatePicker
                id={`${report}-from`}
                value={dateFrom}
                onChange={setDateFrom}
                clearable={false}
              />
            </Field>
            <Field label={t("date_to")} id={`${report}-to`}>
              <DatePicker
                id={`${report}-to`}
                value={dateTo}
                onChange={setDateTo}
                clearable={false}
              />
            </Field>
          </>
        ) : null}
        {report === "fee-collection" || report === "balances" ? (
          <ClassSectionFilter value={classSectionId} onChange={setClassSectionId} />
        ) : null}
        {report === "fee-collection" ? (
          <FilterSelect
            label={tFees("method")}
            value={method}
            onChange={setMethod}
            options={PAYMENT_METHODS.map((m) => ({ value: m, label: tFees(`methods.${m}`) }))}
          />
        ) : null}
        {report === "fee-collection" || report === "online-collection" ? (
          <FilterSelect
            label={t("reports.group_by")}
            allLabel={t("reports.group.none")}
            value={groupBy === "none" ? undefined : groupBy}
            onChange={(v) => setGroupBy(v ?? "none")}
            options={["method", "collector", "class", "day", "fee_type", "source"].map((g) => ({
              value: g,
              label: t(`reports.group.${g}`),
            }))}
          />
        ) : null}
        {report === "fee-statement" ? (
          <div className="w-80">
            <AsyncCombobox<StudentFeeSearchRow>
              endpoint="/fee-collection/students"
              toOption={(s) => ({
                value: s.student_id,
                label: `${s.full_name} (${s.admission_no})`,
              })}
              value={studentId}
              onChange={(v) => setStudentId(typeof v === "number" ? v : null)}
              placeholder={t("reports.pick_student")}
              aria-label={t("reports.pick_student")}
            />
          </div>
        ) : null}
        <Button disabled={!ready} onClick={() => setSubmitted({ path, params })}>
          {t("reports.run")}
        </Button>
        {report !== "fee-statement" ? (
          <Button variant="outline" disabled={!ready} onClick={() => void exportCsv()}>
            <Download data-icon="inline-start" aria-hidden />
            {t("reports.csv")}
          </Button>
        ) : null}
      </div>
      {submitted === null ? (
        <EmptyState title={t("reports.run_hint")} />
      ) : query.isPending ? (
        <Skeleton className="h-64 w-full" />
      ) : query.error ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : (
        <ReportResult report={report} data={query.data} />
      )}
    </div>
  );
}

function Field({ label, id, children }: { label: string; id: string; children: ReactNode }) {
  return (
    <div className="space-y-2">
      <Label htmlFor={id}>{label}</Label>
      {children}
    </div>
  );
}

function Groups({ groups }: { groups: GroupTotal[] }) {
  const t = useTranslations("finance");
  if (groups.length === 0) return null;
  return (
    <SimpleTable
      label={t("reports.groups")}
      headers={[t("reports.group_label"), t("reports.count"), t("amount")]}
      rows={groups.map((g) => [g.label, g.count, <Money key={g.key} value={g.amount} />])}
    />
  );
}

function SimpleTable({
  label,
  headers,
  rows,
}: {
  label: string;
  headers: string[];
  rows: ReactNode[][];
}) {
  const t = useTranslations("finance");
  if (rows.length === 0) return <EmptyState title={t("reports.no_rows")} />;
  return (
    <Table aria-label={label}>
      <TableHeader>
        <TableRow>
          {headers.map((h) => (
            <TableHead key={h}>{h}</TableHead>
          ))}
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((cells, i) => (
          <TableRow key={i}>
            {cells.map((c, j) => (
              <TableCell key={j}>{c}</TableCell>
            ))}
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

function ReportResult({ report, data }: { report: ReportKey; data: unknown }) {
  const t = useTranslations("finance");
  const tFees = useTranslations("fees");
  switch (report) {
    case "fee-collection":
    case "online-collection": {
      const r = data as FeeCollectionReport;
      return (
        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-3">
            <StatCard
              label={t("reports.total_collected")}
              value={<Money value={r.total} />}
              hint={t("reports.payments", { count: r.count })}
            />
            <StatCard
              label={t("reports.reversed")}
              value={<Money value={r.reversed_total} />}
              hint={t("reports.payments", { count: r.reversed_count })}
            />
          </div>
          {report === "online-collection" ? (
            <p className="text-sm text-muted-foreground">{t("reports.online-collection.hint")}</p>
          ) : null}
          <Groups groups={r.groups} />
          <SimpleTable
            label={t(`reports.${report}.title`)}
            headers={[
              tFees("receipt_no"),
              tFees("paid_at"),
              tFees("student"),
              tFees("class_section"),
              tFees("method"),
              tFees("collected_by"),
              t("amount"),
            ]}
            rows={r.rows.map((row) => [
              row.receipt_no,
              row.paid_at.slice(0, 16).replace("T", " "),
              `${row.student_name} (${row.admission_no})`,
              row.class_section_label ?? "—",
              `${tFees(`methods.${row.method}` as never)}${row.provider ? ` · ${row.provider}` : ""}`,
              row.collected_by ?? t("reports.gateway"),
              <Money key={row.payment_id} value={row.amount} />,
            ])}
          />
        </div>
      );
    }
    case "daily-collection": {
      const r = data as DailyCollectionReport;
      return (
        <div className="space-y-4">
          <StatCard label={t("reports.total_collected")} value={<Money value={r.total} />} />
          <SimpleTable
            label={t("reports.daily-collection.title")}
            headers={[t("date"), t("reports.count"), t("reports.by_method"), t("amount")]}
            rows={r.rows.map((row) => [
              row.day,
              row.count,
              Object.entries(row.by_method)
                .map(([m, v]) => `${tFees(`methods.${m}` as never)}: ${v}`)
                .join(" · "),
              <Money key={row.day} value={row.total} />,
            ])}
          />
        </div>
      );
    }
    case "balances": {
      const r = data as BalanceReport;
      return (
        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-4">
            <StatCard label={tFees("total")} value={<Money value={r.total_amount} />} />
            <StatCard label={tFees("paid")} value={<Money value={r.total_paid} />} />
            <StatCard label={tFees("balance")} value={<Money value={r.total_balance} />} />
            <StatCard
              label={t("reports.accrued_fine")}
              value={<Money value={r.total_accrued_fine} />}
              hint={r.as_of}
            />
          </div>
          <SimpleTable
            label={t("reports.balances.title")}
            headers={[
              tFees("student"),
              tFees("class_section"),
              tFees("total"),
              tFees("discount"),
              tFees("paid"),
              tFees("balance"),
              t("reports.overdue"),
              t("reports.accrued_fine"),
            ]}
            rows={r.rows.map((row) => [
              `${row.full_name} (${row.admission_no})`,
              row.class_section_label,
              <Money key="t" value={row.total_amount} />,
              <Money key="d" value={row.total_discount} />,
              <Money key="p" value={row.total_paid} />,
              <Money key="b" value={row.balance} className="font-medium" />,
              <Money key="o" value={row.overdue_balance} />,
              <Money key="f" value={row.accrued_fine} />,
            ])}
          />
        </div>
      );
    }
    case "fee-statement": {
      const r = data as FeeStatement;
      return (
        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-3">
            <StatCard
              label={tFees("student")}
              value={r.account.full_name}
              hint={r.account.admission_no}
            />
            <StatCard label={tFees("paid")} value={<Money value={r.total_paid} />} />
            <StatCard label={tFees("balance")} value={<Money value={r.account.total_balance} />} />
          </div>
          <SimpleTable
            label={tFees("collect.invoices")}
            headers={[
              tFees("invoice"),
              tFees("total"),
              tFees("discount"),
              tFees("paid"),
              tFees("balance"),
            ]}
            rows={r.account.invoices.map((inv) => [
              `${inv.invoice_no} · ${inv.title}`,
              <Money key="t" value={inv.total_amount} />,
              <Money key="d" value={inv.total_discount} />,
              <Money key="p" value={inv.total_paid} />,
              <Money key="b" value={inv.total_balance} />,
            ])}
          />
          <SimpleTable
            label={tFees("payments.title")}
            headers={[
              tFees("receipt_no"),
              tFees("paid_at"),
              tFees("method"),
              tFees("status"),
              t("amount"),
            ]}
            rows={r.payments.map((p) => [
              p.receipt_no,
              p.paid_at.slice(0, 10),
              tFees(`methods.${p.method}` as never),
              p.status === "reversed" ? tFees("reversed") : tFees("completed"),
              <Money key={p.payment_id} value={p.amount} />,
            ])}
          />
        </div>
      );
    }
    case "income":
    case "expense": {
      const r = data as LedgerReport;
      return (
        <div className="space-y-4">
          <StatCard label={t("reports.total")} value={<Money value={r.total} />} />
          <Groups groups={r.by_head} />
          <SimpleTable
            label={t(`reports.${report}.title`)}
            headers={[t("date"), t("head"), t("name"), t("invoice_no"), t("amount")]}
            rows={r.rows.map((row) => [
              row.entry_date,
              row.head_name,
              row.name,
              row.invoice_no ?? "",
              <Money key={row.id} value={row.amount} />,
            ])}
          />
        </div>
      );
    }
    case "income-vs-expense": {
      const r = data as IncomeExpenseReport;
      return (
        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-4">
            <StatCard label={t("reports.manual_income")} value={<Money value={r.total_income} />} />
            <StatCard
              label={t("reports.fee_collections")}
              value={<Money value={r.fee_collections} />}
              hint={t("reports.fee_collections_hint")}
            />
            <StatCard
              label={t("reports.expense_total")}
              value={<Money value={r.total_expense} />}
            />
            <StatCard label={t("reports.net")} value={<Money value={r.net} />} />
          </div>
          <SimpleTable
            label={t("reports.income-vs-expense.title")}
            headers={[
              t("reports.month"),
              t("reports.manual_income"),
              t("reports.fee_collections"),
              t("reports.expense_total"),
              t("reports.net"),
            ]}
            rows={r.months.map((m) => [
              m.month,
              <Money key="i" value={m.income} />,
              <Money key="f" value={m.fee_collections} />,
              <Money key="e" value={m.expense} />,
              <Money key="n" value={m.net} className="font-medium" />,
            ])}
          />
          <div className="grid gap-4 md:grid-cols-2">
            <Groups groups={r.income_by_head} />
            <Groups groups={r.expense_by_head} />
          </div>
        </div>
      );
    }
  }
}
