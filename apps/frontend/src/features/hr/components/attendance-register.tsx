"use client";

import { useTranslations } from "next-intl";

import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";

import { useAttendanceReport } from "../api";

/** Month x day register (codes per day + totals per type). */
export function AttendanceRegister({
  year,
  month,
  departmentId,
  staffId,
}: {
  year: number;
  month: number;
  departmentId?: number;
  staffId?: number;
}) {
  const t = useTranslations("hr");
  const query = useAttendanceReport({
    year,
    month,
    department_id: departmentId,
    staff_id: staffId,
  });
  if (query.isPending) return <Skeleton className="h-40 w-full" />;
  if (query.error) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  const report = query.data;
  if (report.rows.length === 0) return <EmptyState title={t("no_attendance")} />;
  const days = Array.from({ length: report.days_in_month }, (_, i) => String(i + 1));
  return (
    <div className="overflow-x-auto rounded-md border">
      <Table aria-label={t("attendance_register")}>
        <TableHeader>
          <TableRow>
            <TableHead className="sticky start-0 bg-background">{t("name")}</TableHead>
            {days.map((d) => (
              <TableHead key={d} className="px-1 text-center text-xs">
                {d}
              </TableHead>
            ))}
            {report.types.map((type) => (
              <TableHead key={type.id} className="text-center text-xs" title={type.name}>
                {type.code}
              </TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>
          {report.rows.map((row) => (
            <TableRow key={row.staff_id}>
              <TableCell className="sticky start-0 bg-background whitespace-nowrap">
                {row.full_name}
                <span className="block text-xs text-muted-foreground">{row.employee_id}</span>
              </TableCell>
              {days.map((d) => (
                <TableCell key={d} className="px-1 text-center text-xs">
                  {row.days[d] ?? ""}
                </TableCell>
              ))}
              {report.types.map((type) => (
                <TableCell key={type.id} className="text-center text-xs tabular-nums">
                  {row.counts[type.code] ?? 0}
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
