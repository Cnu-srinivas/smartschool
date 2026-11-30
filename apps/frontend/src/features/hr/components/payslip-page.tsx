"use client";

import { FileDown } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { toast } from "sonner";

import { DateText } from "@/components/date-text";
import { ErrorState } from "@/components/error-state";
import { Money } from "@/components/money";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableRow } from "@/components/ui/table";
import { usePermission } from "@/lib/permissions";

import { hrApi, usePayrollMutation, usePayslip } from "../api";
import type { PayslipLine } from "../schemas";
import { useMonthName } from "./month-picker";
import { PayDialog, PayslipStatusBadge } from "./payslip-components";

function Lines({
  rows,
  total,
  totalLabel,
}: {
  rows: { label: string; amount: string }[];
  total: string;
  totalLabel: string;
}) {
  return (
    <Table>
      <TableBody>
        {rows.map((row) => (
          <TableRow key={row.label}>
            <TableCell>{row.label}</TableCell>
            <TableCell className="text-end">
              <Money value={row.amount} />
            </TableCell>
          </TableRow>
        ))}
        <TableRow className="font-semibold">
          <TableCell>{totalLabel}</TableCell>
          <TableCell className="text-end">
            <Money value={total} />
          </TableCell>
        </TableRow>
      </TableBody>
    </Table>
  );
}

export function PayslipPage({ payslipId }: { payslipId: number }) {
  const t = useTranslations("hr");
  const monthName = useMonthName();
  const query = usePayslip(payslipId);
  const canEdit = usePermission("staff_payroll", "edit");
  const [paying, setPaying] = useState(false);
  const finalize = usePayrollMutation((id: number) => hrApi.finalize(id));

  const lineLabel = (line: PayslipLine) =>
    line.calc_type === "percent_of_basic" ? `${line.name} (${line.rate}%)` : line.name;

  return (
    <RequirePermission perm="staff_payroll:view">
      {query.isPending ? (
        <Skeleton className="h-96 w-full" />
      ) : query.error ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : (
        (() => {
          const slip = query.data;
          const earnings = [
            { label: t("basic_salary"), amount: slip.basic },
            ...slip.lines
              .filter((l) => l.kind === "earning")
              .map((l) => ({ label: lineLabel(l), amount: l.amount })),
          ];
          const deductions = [
            ...slip.lines
              .filter((l) => l.kind === "deduction")
              .map((l) => ({ label: lineLabel(l), amount: l.amount })),
            { label: t("lwp_line", { days: slip.lwp_days }), amount: slip.lwp_deduction },
            { label: t("tax_line", { percent: slip.tax_percent }), amount: slip.tax },
          ];
          return (
            <>
              <PageHeader
                title={t("payslip_title", {
                  name: slip.staff_name,
                  period: `${monthName(slip.month)} ${slip.year}`,
                })}
                description={
                  <span className="flex flex-wrap items-center gap-2">
                    {slip.employee_id}
                    {slip.department_name ? ` · ${slip.department_name}` : ""}
                    {slip.designation_name ? ` · ${slip.designation_name}` : ""}
                    <PayslipStatusBadge status={slip.status} />
                  </span>
                }
                actions={
                  <>
                    <Button variant="outline" onClick={() => void hrApi.openPayslipPdf(slip.id)}>
                      <FileDown className="size-4" aria-hidden />
                      {t("download_pdf")}
                    </Button>
                    {canEdit && slip.status === "draft" ? (
                      <Button
                        disabled={finalize.isPending}
                        onClick={() =>
                          finalize.mutate(slip.id, { onSuccess: () => toast.success(t("saved")) })
                        }
                      >
                        {t("finalize")}
                      </Button>
                    ) : null}
                    {canEdit && slip.status === "finalized" ? (
                      <Button onClick={() => setPaying(true)}>{t("mark_paid")}</Button>
                    ) : null}
                  </>
                }
              />
              <div className="grid gap-4 md:grid-cols-2">
                <Card>
                  <CardHeader>
                    <CardTitle className="text-base">{t("earnings")}</CardTitle>
                  </CardHeader>
                  <CardContent>
                    <Lines rows={earnings} total={slip.gross} totalLabel={t("gross")} />
                  </CardContent>
                </Card>
                <Card>
                  <CardHeader>
                    <CardTitle className="text-base">{t("deductions")}</CardTitle>
                  </CardHeader>
                  <CardContent>
                    <Lines
                      rows={deductions}
                      total={slip.total_deductions}
                      totalLabel={t("total_deductions")}
                    />
                  </CardContent>
                </Card>
              </div>
              <Card className="mt-4">
                <CardContent className="flex flex-wrap items-center justify-between gap-4 pt-6">
                  <div className="text-sm text-muted-foreground">
                    {t("working_days_summary", { days: slip.working_days, lwp: slip.lwp_days })}
                    {slip.paid_on ? (
                      <span className="block">
                        {t("paid_summary", {
                          method: slip.payment_method ? t(`method_${slip.payment_method}`) : "",
                        })}{" "}
                        <DateText value={slip.paid_on} />
                        {slip.payment_reference ? ` · ${slip.payment_reference}` : ""}
                      </span>
                    ) : null}
                  </div>
                  <div className="text-xl font-semibold">
                    {t("net")}: <Money value={slip.net} />
                  </div>
                </CardContent>
              </Card>
              <PayDialog payslip={paying ? slip : null} onClose={() => setPaying(false)} />
            </>
          );
        })()
      )}
    </RequirePermission>
  );
}
