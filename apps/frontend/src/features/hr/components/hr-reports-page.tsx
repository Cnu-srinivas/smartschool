"use client";

import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { Money } from "@/components/money";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatCard } from "@/components/stat-card";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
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
import { usePermission } from "@/lib/permissions";

import { hrApi, hrKeys, useMasterOptions } from "../api";
import { MonthPicker, currentYearMonth, useMonthName } from "./month-picker";
import { PayslipStatusBadge } from "./payslip-components";

const ALL = "all";

function DepartmentFilter({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const t = useTranslations("hr");
  const departments = useMasterOptions("departments");
  return (
    <Select value={value} onValueChange={onChange}>
      <SelectTrigger className="w-full sm:w-48" aria-label={t("department")}>
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        <SelectItem value={ALL}>{t("all_departments")}</SelectItem>
        {(departments.data ?? []).map((d) => (
          <SelectItem key={d.id} value={String(d.id)}>
            {d.name}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

export function HrReportsPage() {
  const t = useTranslations("hr");
  const canStaff = usePermission("staff_report", "view");
  const canPayroll = usePermission("payroll_report", "view");
  return (
    <RequirePermission perm={["staff_report:view", "payroll_report:view"]}>
      <PageHeader title={t("hr_reports")} description={t("hr_reports_description")} />
      <Tabs defaultValue={canStaff ? "staff" : "payroll"} className="space-y-4">
        <TabsList>
          {canStaff ? <TabsTrigger value="staff">{t("staff_report")}</TabsTrigger> : null}
          {canPayroll ? <TabsTrigger value="payroll">{t("payroll_report")}</TabsTrigger> : null}
        </TabsList>
        {canStaff ? (
          <TabsContent value="staff">
            <StaffReportTab />
          </TabsContent>
        ) : null}
        {canPayroll ? (
          <TabsContent value="payroll">
            <PayrollReportTab />
          </TabsContent>
        ) : null}
      </Tabs>
    </RequirePermission>
  );
}

function StaffReportTab() {
  const t = useTranslations("hr");
  const [status, setStatus] = useState("active");
  const [department, setDepartment] = useState(ALL);
  const params = { status, department_id: department === ALL ? undefined : Number(department) };
  const query = useQuery({
    queryKey: [...hrKeys.reports(), "staff", params],
    queryFn: () => hrApi.staffReport(params),
  });
  const leaveNames = [
    ...new Set((query.data?.rows ?? []).flatMap((r) => Object.keys(r.leave_allocations))),
  ].sort();

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <Select value={status} onValueChange={setStatus}>
          <SelectTrigger className="w-full sm:w-40" aria-label={t("status")}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="active">{t("active")}</SelectItem>
            <SelectItem value="disabled">{t("disabled_status")}</SelectItem>
            <SelectItem value="all">{t("all_statuses")}</SelectItem>
          </SelectContent>
        </Select>
        <DepartmentFilter value={department} onChange={setDepartment} />
        <Button
          variant="outline"
          className="ms-auto"
          onClick={() => void hrApi.staffReportCsv(params)}
        >
          <Download className="size-4" aria-hidden />
          {t("export_csv")}
        </Button>
      </div>
      {query.isPending ? (
        <Skeleton className="h-48 w-full" />
      ) : query.error ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : query.data.rows.length === 0 ? (
        <EmptyState title={t("no_staff_found")} />
      ) : (
        <div className="overflow-x-auto rounded-md border">
          <Table aria-label={t("staff_report")}>
            <TableHeader>
              <TableRow>
                <TableHead>{t("employee_id")}</TableHead>
                <TableHead>{t("name")}</TableHead>
                <TableHead>{t("department")}</TableHead>
                <TableHead>{t("designation")}</TableHead>
                <TableHead>{t("role")}</TableHead>
                <TableHead>{t("date_of_joining")}</TableHead>
                <TableHead className="text-end">{t("basic_salary")}</TableHead>
                <TableHead>{t("status")}</TableHead>
                {leaveNames.map((n) => (
                  <TableHead key={n} className="text-end">
                    {n}
                  </TableHead>
                ))}
              </TableRow>
            </TableHeader>
            <TableBody>
              {query.data.rows.map((r) => (
                <TableRow key={r.staff_id}>
                  <TableCell>{r.employee_id}</TableCell>
                  <TableCell>{r.full_name}</TableCell>
                  <TableCell>{r.department ?? "—"}</TableCell>
                  <TableCell>{r.designation ?? "—"}</TableCell>
                  <TableCell>{r.role ?? "—"}</TableCell>
                  <TableCell>
                    {r.date_of_joining ? <DateText value={r.date_of_joining} /> : "—"}
                  </TableCell>
                  <TableCell className="text-end">
                    <Money value={r.basic_salary} />
                  </TableCell>
                  <TableCell>
                    <StatusBadge status={r.is_active ? "active" : "disabled"} />
                  </TableCell>
                  {leaveNames.map((n) => (
                    <TableCell key={n} className="text-end tabular-nums">
                      {r.leave_allocations[n] ?? "—"}
                    </TableCell>
                  ))}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </div>
  );
}

function PayrollReportTab() {
  const t = useTranslations("hr");
  const monthName = useMonthName();
  const [period, setPeriod] = useState<{ year: number; month: number | null }>(currentYearMonth());
  const [department, setDepartment] = useState(ALL);
  const params = {
    year: period.year,
    month: period.month ?? undefined,
    department_id: department === ALL ? undefined : Number(department),
  };
  const query = useQuery({
    queryKey: [...hrKeys.reports(), "payroll", params],
    queryFn: () => hrApi.payrollReport(params),
  });

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <MonthPicker value={period} onChange={setPeriod} allowAllMonths />
        <DepartmentFilter value={department} onChange={setDepartment} />
        <Button
          variant="outline"
          className="ms-auto"
          onClick={() => void hrApi.payrollReportCsv(params)}
        >
          <Download className="size-4" aria-hidden />
          {t("export_csv")}
        </Button>
      </div>
      <p className="text-sm text-muted-foreground">{t("payroll_report_hint")}</p>
      {query.isPending ? (
        <Skeleton className="h-48 w-full" />
      ) : query.error ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : query.data.rows.length === 0 ? (
        <EmptyState title={t("no_payslips")} />
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-3">
            <StatCard label={t("gross")} value={<Money value={query.data.total_gross} />} />
            <StatCard
              label={t("total_deductions")}
              value={<Money value={query.data.total_deductions} />}
            />
            <StatCard label={t("net")} value={<Money value={query.data.total_net} />} />
          </div>
          <div className="overflow-x-auto rounded-md border">
            <Table aria-label={t("by_department")}>
              <TableHeader>
                <TableRow>
                  <TableHead>{t("department")}</TableHead>
                  <TableHead className="text-end">{t("payslips")}</TableHead>
                  <TableHead className="text-end">{t("gross")}</TableHead>
                  <TableHead className="text-end">{t("total_deductions")}</TableHead>
                  <TableHead className="text-end">{t("net")}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {query.data.by_department.map((g) => (
                  <TableRow key={g.department ?? "none"}>
                    <TableCell>{g.department ?? t("no_department")}</TableCell>
                    <TableCell className="text-end tabular-nums">{g.count}</TableCell>
                    <TableCell className="text-end">
                      <Money value={g.gross} />
                    </TableCell>
                    <TableCell className="text-end">
                      <Money value={g.total_deductions} />
                    </TableCell>
                    <TableCell className="text-end font-semibold">
                      <Money value={g.net} />
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
          <div className="overflow-x-auto rounded-md border">
            <Table aria-label={t("payroll_report")}>
              <TableHeader>
                <TableRow>
                  <TableHead>{t("staff")}</TableHead>
                  <TableHead>{t("period")}</TableHead>
                  <TableHead>{t("status")}</TableHead>
                  <TableHead className="text-end">{t("gross")}</TableHead>
                  <TableHead className="text-end">{t("tax")}</TableHead>
                  <TableHead className="text-end">{t("net")}</TableHead>
                  <TableHead>{t("paid_on")}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {query.data.rows.map((r) => (
                  <TableRow key={r.payslip_id}>
                    <TableCell>
                      {r.staff_name}
                      <span className="block text-xs text-muted-foreground">{r.employee_id}</span>
                    </TableCell>
                    <TableCell>{`${monthName(r.month)} ${r.year}`}</TableCell>
                    <TableCell>
                      <PayslipStatusBadge status={r.status} />
                    </TableCell>
                    <TableCell className="text-end">
                      <Money value={r.gross} />
                    </TableCell>
                    <TableCell className="text-end">
                      <Money value={r.tax} />
                    </TableCell>
                    <TableCell className="text-end font-semibold">
                      <Money value={r.net} />
                    </TableCell>
                    <TableCell>{r.paid_on ? <DateText value={r.paid_on} /> : "—"}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        </>
      )}
    </div>
  );
}
