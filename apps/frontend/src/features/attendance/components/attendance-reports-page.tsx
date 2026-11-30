"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { Download } from "lucide-react";
import { useTranslations } from "next-intl";
import { useMemo, useState, type ReactNode } from "react";
import { toast } from "sonner";

import { DataTable, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { DatePicker } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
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
import type { QueryParams } from "@/lib/api-types";
import { toIsoDate } from "@/lib/format";
import { useCan } from "@/lib/permissions";
import { cn } from "@/lib/utils";

import {
  attendanceApi,
  downloadServerCsv,
  useAttendanceClassSections,
  useAttendanceReport,
  useAttendanceTypes,
  usePunchLog,
} from "../api";
import type { PunchLog, TypeBrief } from "../schemas";
import { OptionSelect } from "./option-select";

const TABS = [
  { key: "register", perm: "attendance_report:view" },
  { key: "summary", perm: "student_attendance_type_report:view" },
  { key: "daily", perm: "daily_attendance_report:view" },
  { key: "period", perm: "student_period_attendance_report:view" },
  { key: "biometric", perm: "biometric_attendance_log:view" },
] as const;

export function AttendanceReportsPage() {
  const t = useTranslations("attendance");
  const can = useCan();
  const tabs = TABS.filter((tab) => can(tab.perm));
  return (
    <RequirePermission perm={TABS.map((tab) => tab.perm)}>
      <PageHeader title={t("reports_title")} description={t("reports_description")} />
      {tabs.length > 0 ? (
        <Tabs defaultValue={tabs[0]?.key}>
          <TabsList className="flex-wrap">
            {tabs.map((tab) => (
              <TabsTrigger key={tab.key} value={tab.key}>
                {t(`report_${tab.key}`)}
              </TabsTrigger>
            ))}
          </TabsList>
          <TabsContent value="register">
            <RegisterReport />
          </TabsContent>
          <TabsContent value="summary">
            <SummaryReport />
          </TabsContent>
          <TabsContent value="daily">
            <DailyReport />
          </TabsContent>
          <TabsContent value="period">
            <PeriodReport />
          </TabsContent>
          <TabsContent value="biometric">
            <BiometricLog />
          </TabsContent>
        </Tabs>
      ) : null}
    </RequirePermission>
  );
}

function monthStart(): string {
  const now = new Date();
  return toIsoDate(new Date(now.getFullYear(), now.getMonth(), 1));
}

function Filters({
  children,
  onExport,
  canExport,
}: {
  children: ReactNode;
  onExport: () => void;
  canExport: boolean;
}) {
  const t = useTranslations("attendance");
  return (
    <div className="my-4 flex flex-wrap items-end gap-2">
      {children}
      <Button variant="outline" className="ms-auto" disabled={!canExport} onClick={onExport}>
        <Download data-icon="inline-start" aria-hidden />
        {t("export_csv")}
      </Button>
    </div>
  );
}

function ReportBody<T>({
  query,
  isEmpty,
  children,
}: {
  query: {
    isPending: boolean;
    isFetching: boolean;
    error: unknown;
    data: T | undefined;
    refetch: () => unknown;
    fetchStatus: string;
  };
  isEmpty: (data: T) => boolean;
  children: (data: T) => ReactNode;
}) {
  const t = useTranslations("attendance");
  if (query.fetchStatus === "idle" && query.data === undefined) {
    return <EmptyState title={t("pick_filters")} />;
  }
  if (query.isPending) return <Skeleton className="h-48 w-full" />;
  if (query.error) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  if (query.data === undefined || isEmpty(query.data)) return <EmptyState title={t("no_data")} />;
  return <div className="overflow-x-auto rounded-lg border">{children(query.data)}</div>;
}

function useExport(path: string, params: QueryParams | null, name: string) {
  const t = useTranslations("attendance");
  return () => {
    if (!params) return;
    downloadServerCsv(path, params, name).catch(() => toast.error(t("export_failed")));
  };
}

function Pct({ value }: { value: string | null }) {
  return <span>{value === null ? "-" : `${value}%`}</span>;
}

function CountCells({ types, counts }: { types: TypeBrief[]; counts: Record<string, number> }) {
  return (
    <>
      {types.map((type) => (
        <TableCell key={type.id} className="text-end">
          {counts[type.code] ?? 0}
        </TableCell>
      ))}
    </>
  );
}

function RegisterReport() {
  const t = useTranslations("attendance");
  const sections = useAttendanceClassSections();
  const [cs, setCs] = useState<number | null>(null);
  const [month, setMonth] = useState(() => toIsoDate(new Date()).slice(0, 7));
  const params =
    cs && month
      ? { class_section_id: cs, year: Number(month.slice(0, 4)), month: Number(month.slice(5, 7)) }
      : null;
  const query = useAttendanceReport("register", attendanceApi.monthlyRegister, params);
  const onExport = useExport(
    "/attendance/reports/monthly-register",
    params,
    `attendance-register-${month}`,
  );
  return (
    <>
      <Filters onExport={onExport} canExport={Boolean(query.data)}>
        <OptionSelect
          label={t("class_section")}
          options={sections.data}
          value={cs}
          onChange={setCs}
        />
        <Input
          type="month"
          className="w-full sm:w-44"
          aria-label={t("month")}
          value={month}
          onChange={(e) => setMonth(e.target.value)}
        />
      </Filters>
      <ReportBody query={query} isEmpty={(d) => d.rows.length === 0}>
        {(data) => (
          <Table aria-label={t("report_register")} className="text-xs">
            <TableHeader>
              <TableRow>
                <TableHead>{t("student")}</TableHead>
                {data.days.map((day) => (
                  <TableHead
                    key={day.date}
                    className={cn(
                      "px-1 text-center",
                      (day.is_holiday || day.is_weekly_off) && "bg-muted",
                    )}
                    title={day.holiday_name ?? undefined}
                  >
                    {Number(day.date.slice(8, 10))}
                  </TableHead>
                ))}
                {data.types.map((type) => (
                  <TableHead key={type.id} className="text-end">
                    {type.short_code}
                  </TableHead>
                ))}
                <TableHead className="text-end">%</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.rows.map((row) => (
                <TableRow key={row.enrollment_id}>
                  <TableCell className="whitespace-nowrap">
                    {row.roll_no ? `${row.roll_no}. ` : ""}
                    {row.full_name}
                  </TableCell>
                  {row.marks.map((mark, i) => (
                    <TableCell
                      key={i}
                      className={cn(
                        "px-1 text-center",
                        (data.days[i]?.is_holiday || data.days[i]?.is_weekly_off) && "bg-muted",
                      )}
                    >
                      {mark ?? ""}
                    </TableCell>
                  ))}
                  <CountCells types={data.types} counts={row.counts} />
                  <TableCell className="text-end">
                    <Pct value={row.percentage} />
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </ReportBody>
    </>
  );
}

function SummaryReport() {
  const t = useTranslations("attendance");
  const sections = useAttendanceClassSections();
  const types = useAttendanceTypes();
  const [cs, setCs] = useState<number | null>(null);
  const [from, setFrom] = useState<string | null>(monthStart);
  const [to, setTo] = useState<string | null>(() => toIsoDate(new Date()));
  const [typeId, setTypeId] = useState<number | null>(null);
  const params =
    cs && from && to
      ? {
          class_section_id: cs,
          date_from: from,
          date_to: to,
          attendance_type_id: typeId ?? undefined,
        }
      : null;
  const query = useAttendanceReport("summary", attendanceApi.studentSummary, params);
  const onExport = useExport("/attendance/reports/student-summary", params, "attendance-summary");
  return (
    <>
      <Filters onExport={onExport} canExport={Boolean(query.data)}>
        <OptionSelect
          label={t("class_section")}
          options={sections.data}
          value={cs}
          onChange={setCs}
        />
        <DatePicker
          value={from}
          onChange={setFrom}
          className="w-full sm:w-44"
          aria-label={t("from_date")}
        />
        <DatePicker
          value={to}
          onChange={setTo}
          className="w-full sm:w-44"
          aria-label={t("to_date")}
        />
        <OptionSelect
          label={t("attendance_type")}
          options={types.data?.map((x) => ({ id: x.id, label: x.name }))}
          value={typeId}
          onChange={setTypeId}
          allowEmpty
          className="sm:w-44"
        />
      </Filters>
      <ReportBody query={query} isEmpty={(d) => d.rows.length === 0}>
        {(data) => (
          <Table aria-label={t("report_summary")}>
            <TableHeader>
              <TableRow>
                <TableHead>{t("student")}</TableHead>
                {data.types.map((type) => (
                  <TableHead key={type.id} className="text-end">
                    {type.name}
                  </TableHead>
                ))}
                <TableHead className="text-end">{t("working_days")}</TableHead>
                <TableHead className="text-end">{t("present_days")}</TableHead>
                <TableHead className="text-end">%</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.rows.map((row) => (
                <TableRow key={row.enrollment_id}>
                  <TableCell>
                    {row.full_name}
                    <div className="text-xs text-muted-foreground">{row.admission_no}</div>
                  </TableCell>
                  <CountCells types={data.types} counts={row.counts} />
                  <TableCell className="text-end">{row.working_days}</TableCell>
                  <TableCell className="text-end">{row.present_days}</TableCell>
                  <TableCell className="text-end">
                    <Pct value={row.percentage} />
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </ReportBody>
    </>
  );
}

function DailyReport() {
  const t = useTranslations("attendance");
  const [date, setDate] = useState<string | null>(() => toIsoDate(new Date()));
  const params = date ? { date } : null;
  const query = useAttendanceReport("daily", attendanceApi.dailySummary, params);
  const onExport = useExport(
    "/attendance/reports/daily-summary",
    params,
    `daily-attendance-${date ?? ""}`,
  );
  return (
    <>
      <Filters onExport={onExport} canExport={Boolean(query.data)}>
        <DatePicker
          value={date}
          onChange={setDate}
          className="w-full sm:w-44"
          aria-label={t("date")}
        />
      </Filters>
      <ReportBody query={query} isEmpty={(d) => d.rows.length === 0}>
        {(data) => (
          <Table aria-label={t("report_daily")}>
            <TableHeader>
              <TableRow>
                <TableHead>{t("class_section")}</TableHead>
                <TableHead className="text-end">{t("enrolled")}</TableHead>
                <TableHead className="text-end">{t("marked")}</TableHead>
                <TableHead className="text-end">{t("not_marked")}</TableHead>
                <TableHead className="text-end">{t("present")}</TableHead>
                <TableHead className="text-end">{t("absent")}</TableHead>
                <TableHead className="text-end">%</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.rows.map((row) => (
                <TableRow key={row.class_section_id}>
                  <TableCell>{row.class_section_label}</TableCell>
                  <TableCell className="text-end">{row.enrolled}</TableCell>
                  <TableCell className="text-end">{row.marked}</TableCell>
                  <TableCell className="text-end">{row.not_marked}</TableCell>
                  <TableCell className="text-end">{row.present}</TableCell>
                  <TableCell className="text-end">{row.absent}</TableCell>
                  <TableCell className="text-end">
                    <Pct value={row.percentage} />
                  </TableCell>
                </TableRow>
              ))}
              <TableRow className="font-medium">
                <TableCell>{t("total")}</TableCell>
                <TableCell className="text-end">{data.total_enrolled}</TableCell>
                <TableCell colSpan={2} />
                <TableCell className="text-end">{data.total_present}</TableCell>
                <TableCell className="text-end">{data.total_absent}</TableCell>
                <TableCell className="text-end">
                  <Pct value={data.percentage} />
                </TableCell>
              </TableRow>
            </TableBody>
          </Table>
        )}
      </ReportBody>
    </>
  );
}

function PeriodReport() {
  const t = useTranslations("attendance");
  const sections = useAttendanceClassSections();
  const [cs, setCs] = useState<number | null>(null);
  const [from, setFrom] = useState<string | null>(monthStart);
  const [to, setTo] = useState<string | null>(() => toIsoDate(new Date()));
  const params = cs && from && to ? { class_section_id: cs, date_from: from, date_to: to } : null;
  const query = useAttendanceReport("period", attendanceApi.periodSummary, params);
  const onExport = useExport("/attendance/reports/period-summary", params, "period-attendance");
  return (
    <>
      <Filters onExport={onExport} canExport={Boolean(query.data)}>
        <OptionSelect
          label={t("class_section")}
          options={sections.data}
          value={cs}
          onChange={setCs}
        />
        <DatePicker
          value={from}
          onChange={setFrom}
          className="w-full sm:w-44"
          aria-label={t("from_date")}
        />
        <DatePicker
          value={to}
          onChange={setTo}
          className="w-full sm:w-44"
          aria-label={t("to_date")}
        />
      </Filters>
      <ReportBody query={query} isEmpty={(d) => d.rows.length === 0}>
        {(data) => (
          <Table aria-label={t("report_period")}>
            <TableHeader>
              <TableRow>
                <TableHead>{t("student")}</TableHead>
                <TableHead>{t("subject")}</TableHead>
                {data.types.map((type) => (
                  <TableHead key={type.id} className="text-end">
                    {type.short_code}
                  </TableHead>
                ))}
                <TableHead className="text-end">{t("periods")}</TableHead>
                <TableHead className="text-end">%</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.rows.map((row) => (
                <TableRow key={`${row.enrollment_id}-${row.subject_id ?? 0}`}>
                  <TableCell>{row.full_name}</TableCell>
                  <TableCell>{row.subject_name ?? "-"}</TableCell>
                  <CountCells types={data.types} counts={row.counts} />
                  <TableCell className="text-end">{row.working_periods}</TableCell>
                  <TableCell className="text-end">
                    <Pct value={row.percentage} />
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </ReportBody>
    </>
  );
}

function BiometricLog() {
  const t = useTranslations("attendance");
  const table = useDataTableState({ defaultSort: "-punched_at" });
  const query = usePunchLog({ ...table.params });
  const columns = useMemo<ColumnDef<PunchLog>[]>(
    () => [
      {
        accessorKey: "punched_at",
        header: t("punched_at"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.punched_at} withTime />,
      },
      { accessorKey: "device_name", header: t("device_name") },
      { accessorKey: "user_code", header: t("user_code") },
      { accessorKey: "direction", header: t("direction") },
      {
        accessorKey: "status",
        header: t("status"),
        cell: ({ row }) => (
          <StatusBadge
            status={row.original.status}
            label={t(`punch_${row.original.status}`)}
            tone={["applied", "updated"].includes(row.original.status) ? "success" : "warning"}
          />
        ),
      },
    ],
    [t],
  );
  return (
    <div className="mt-4">
      <DataTable
        label={t("report_biometric")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="biometric-log"
        searchPlaceholder={t("user_code")}
      />
    </div>
  );
}
