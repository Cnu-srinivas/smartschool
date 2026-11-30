"use client";

import { Download, Settings2 } from "lucide-react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { toast } from "sonner";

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
import { toIsoDate } from "@/lib/format";
import { Can, usePermission } from "@/lib/permissions";

import {
  downloadServerCsv,
  useAttendanceClassSections,
  useAttendanceSheet,
  useAttendanceSubjects,
  useAttendanceTypes,
} from "../api";
import type { AttendanceType, Sheet, SheetQuery } from "../schemas";
import { AttendanceGrid } from "./attendance-grid";
import { OptionSelect } from "./option-select";

interface AttendancePageProps {
  mode: "daily" | "period";
  /** Attendance-by-date screens: read-only view + CSV. */
  readOnly?: boolean;
}

export function AttendancePage({ mode, readOnly = false }: AttendancePageProps) {
  const t = useTranslations("attendance");
  const [classSectionId, setClassSectionId] = useState<number | null>(null);
  const [date, setDate] = useState<string>(() => toIsoDate(new Date()));
  const [periodId, setPeriodId] = useState<number | null>(mode === "period" ? 1 : null);
  const [subjectId, setSubjectId] = useState<number | null>(null);
  const [periodLabel, setPeriodLabel] = useState("");
  const sections = useAttendanceClassSections();
  const subjects = useAttendanceSubjects(mode === "period" && !readOnly);
  const types = useAttendanceTypes();
  const canAdd = usePermission("student_attendance", "add");
  const canEdit = usePermission("student_attendance", "edit");

  const query: SheetQuery | null = useMemo(
    () =>
      classSectionId !== null && date && (mode === "daily" || periodId !== null)
        ? {
            class_section_id: classSectionId,
            date,
            period_id: mode === "period" ? periodId : undefined,
          }
        : null,
    [classSectionId, date, mode, periodId],
  );
  const sheet = useAttendanceSheet(query, readOnly);

  const title = readOnly
    ? mode === "period"
      ? t("period_by_date_title")
      : t("by_date_title")
    : mode === "period"
      ? t("period_title")
      : t("title");

  const exportCsv = () => {
    if (!query) return;
    downloadServerCsv("/attendance/by-date", { ...query }, `attendance-${date}`).catch(() =>
      toast.error(t("export_failed")),
    );
  };

  return (
    <RequirePermission perm={readOnly ? "attendance_by_date:view" : "student_attendance:view"}>
      <PageHeader
        title={title}
        description={readOnly ? t("by_date_description") : t("description")}
        actions={
          <>
            {readOnly ? (
              <Button variant="outline" onClick={exportCsv} disabled={!sheet.data}>
                <Download data-icon="inline-start" aria-hidden />
                {t("export_csv")}
              </Button>
            ) : null}
            <Can perm="student_attendance:edit">
              <Button variant="outline" asChild>
                <Link href="/admin/attendance/settings">
                  <Settings2 data-icon="inline-start" aria-hidden />
                  {t("settings_title")}
                </Link>
              </Button>
            </Can>
          </>
        }
      />
      <div className="mb-4 flex flex-wrap items-end gap-2">
        <OptionSelect
          label={t("class_section")}
          options={sections.data}
          value={classSectionId}
          onChange={setClassSectionId}
        />
        <DatePicker
          value={date}
          onChange={(value) => setDate(value ?? toIsoDate(new Date()))}
          clearable={false}
          className="w-full sm:w-48"
          aria-label={t("date")}
        />
        {mode === "period" ? (
          <>
            <Input
              type="number"
              min={1}
              max={20}
              className="w-full sm:w-28"
              aria-label={t("period")}
              placeholder={t("period")}
              value={periodId ?? ""}
              onChange={(e) => setPeriodId(e.target.value ? Number(e.target.value) : null)}
            />
            {!readOnly ? (
              <>
                <OptionSelect
                  label={t("subject")}
                  options={subjects.data}
                  value={subjectId}
                  onChange={setSubjectId}
                  allowEmpty
                  emptyLabel={t("no_subject")}
                />
                <Input
                  className="w-full sm:w-40"
                  aria-label={t("period_label")}
                  placeholder={t("period_label")}
                  maxLength={50}
                  value={periodLabel}
                  onChange={(e) => setPeriodLabel(e.target.value)}
                />
              </>
            ) : null}
          </>
        ) : null}
      </div>
      {query === null ? (
        <EmptyState title={t("pick_class_section")} description={t("pick_class_section_hint")} />
      ) : sheet.isPending || types.isPending ? (
        <div className="flex flex-col gap-2">
          {Array.from({ length: 6 }, (_, i) => (
            <Skeleton key={i} className="h-10 w-full" />
          ))}
        </div>
      ) : sheet.error || types.error ? (
        <ErrorState error={sheet.error ?? types.error} onRetry={() => void sheet.refetch()} />
      ) : sheet.data && sheet.data.rows.length === 0 ? (
        <EmptyState title={t("no_students")} description={t("no_students_hint")} />
      ) : sheet.data && types.data ? (
        readOnly ? (
          <ReadOnlySheet sheet={sheet.data} types={types.data} />
        ) : (
          <AttendanceGrid
            key={`${sheet.data.class_section_id}-${sheet.data.date}-${sheet.data.period_id}-${sheet.dataUpdatedAt}`}
            sheet={sheet.data}
            types={types.data}
            period={{
              period_id: mode === "period" ? periodId : null,
              subject_id: subjectId,
              period_label: periodLabel.trim() || null,
            }}
            canAdd={canAdd}
            canEdit={canEdit}
          />
        )
      ) : null}
    </RequirePermission>
  );
}

function ReadOnlySheet({ sheet, types }: { sheet: Sheet; types: readonly AttendanceType[] }) {
  const t = useTranslations("attendance");
  const byId = new Map(types.map((type) => [type.id, type]));
  const counts = new Map<string, number>();
  for (const row of sheet.rows) {
    const name = row.attendance_type_id
      ? (byId.get(row.attendance_type_id)?.name ?? "?")
      : t("not_marked");
    counts.set(name, (counts.get(name) ?? 0) + 1);
  }
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-2 text-sm" aria-live="polite">
        {[...counts.entries()].map(([name, n]) => (
          <span key={name} className="rounded-md bg-muted px-2 py-1">
            {name}: {n}
          </span>
        ))}
      </div>
      <div className="rounded-lg border">
        <Table
          aria-label={t("sheet_label", { section: sheet.class_section_label, date: sheet.date })}
        >
          <TableHeader>
            <TableRow>
              <TableHead className="w-16">{t("roll_no")}</TableHead>
              <TableHead>{t("student")}</TableHead>
              <TableHead>{t("status")}</TableHead>
              <TableHead>{t("remark")}</TableHead>
              <TableHead>{t("in_time")}</TableHead>
              <TableHead>{t("out_time")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {sheet.rows.map((row) => {
              const type = row.attendance_type_id ? byId.get(row.attendance_type_id) : undefined;
              return (
                <TableRow key={row.enrollment_id}>
                  <TableCell>{row.roll_no ?? "-"}</TableCell>
                  <TableCell>
                    <div className="font-medium">{row.full_name}</div>
                    <div className="text-xs text-muted-foreground">{row.admission_no}</div>
                  </TableCell>
                  <TableCell>
                    {type ? (
                      <StatusBadge
                        status={type.code}
                        label={type.name}
                        tone={
                          type.is_holiday ? "info" : type.counts_as_present ? "success" : "danger"
                        }
                      />
                    ) : (
                      <span className="text-muted-foreground">{t("not_marked")}</span>
                    )}
                  </TableCell>
                  <TableCell>{row.remark ?? ""}</TableCell>
                  <TableCell>{row.in_time?.slice(0, 5) ?? ""}</TableCell>
                  <TableCell>{row.out_time?.slice(0, 5) ?? ""}</TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </div>
    </div>
  );
}
