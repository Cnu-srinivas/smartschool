"use client";

import { Download } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { toast } from "sonner";

import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { DatePicker } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatCard } from "@/components/stat-card";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { isApiError } from "@/lib/api-client";

import {
  homeworkApi,
  useHomeworkReport,
  useHomeworkStudentReport,
  useHomeworkSubjects,
} from "../api";
import type { HomeworkReportParams } from "../schemas";
import { ClassSectionFilter, FilterSelect, StudentStateBadge, subjectOptions } from "./shared";

function useCsv() {
  const tErrors = useTranslations("errors");
  return (promise: Promise<void>) =>
    void promise.catch((error: unknown) =>
      toast.error(isApiError(error) ? error.message : tErrors("generic")),
    );
}

function StudentReportDialog({
  homeworkId,
  onOpenChange,
}: {
  homeworkId: number | null;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("homework");
  const csv = useCsv();
  const query = useHomeworkStudentReport(homeworkId);
  return (
    <Dialog open={homeworkId !== null} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>{query.data?.homework.title ?? t("homework")}</DialogTitle>
          {query.data ? (
            <DialogDescription>
              {query.data.homework.class_section} · {query.data.homework.subject}
            </DialogDescription>
          ) : null}
        </DialogHeader>
        {query.isPending ? (
          <Skeleton className="h-40 w-full" />
        ) : query.isError ? (
          <ErrorState error={query.error} onRetry={() => void query.refetch()} />
        ) : (
          <div className="space-y-3">
            <div className="flex justify-end">
              <Button
                variant="outline"
                size="sm"
                onClick={() => homeworkId && csv(homeworkApi.studentReportCsv(homeworkId))}
              >
                <Download aria-hidden />
                {t("export_csv")}
              </Button>
            </div>
            <div className="max-h-[60vh] overflow-auto rounded-md border">
              <Table aria-label={t("student_report")}>
                <TableHeader>
                  <TableRow>
                    <TableHead>{t("student")}</TableHead>
                    <TableHead>{t("state")}</TableHead>
                    <TableHead>{t("submitted_at")}</TableHead>
                    <TableHead>{t("marks")}</TableHead>
                    <TableHead>{t("grade")}</TableHead>
                    <TableHead>{t("remarks")}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {query.data.rows.map((row) => (
                    <TableRow key={row.student_id}>
                      <TableCell>
                        <div className="font-medium">{row.full_name}</div>
                        <div className="text-xs text-muted-foreground">{row.admission_no}</div>
                      </TableCell>
                      <TableCell>
                        <StudentStateBadge state={row.state} />
                      </TableCell>
                      <TableCell>
                        {row.submitted_at ? <DateText value={row.submitted_at} withTime /> : "—"}
                      </TableCell>
                      <TableCell className="tabular-nums">{row.marks ?? "—"}</TableCell>
                      <TableCell>{row.grade ?? "—"}</TableCell>
                      <TableCell className="max-w-56 truncate">{row.remarks ?? "—"}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}

export function HomeworkReportPage() {
  const t = useTranslations("homework");
  const csv = useCsv();
  const [classSectionId, setClassSectionId] = useState<number | undefined>();
  const [subjectId, setSubjectId] = useState<number | undefined>();
  const [dateFrom, setDateFrom] = useState<string | null>(null);
  const [dateTo, setDateTo] = useState<string | null>(null);
  const [detail, setDetail] = useState<number | null>(null);
  const subjects = useHomeworkSubjects(classSectionId ?? null);
  const params: HomeworkReportParams = {
    class_section_id: classSectionId,
    subject_id: subjectId,
    date_from: dateFrom ?? undefined,
    date_to: dateTo ?? undefined,
  };
  const query = useHomeworkReport(params);

  return (
    <RequirePermission perm="homework_evaluation_report:view">
      <PageHeader
        title={t("report_title")}
        description={t("report_description")}
        actions={
          <Button variant="outline" onClick={() => csv(homeworkApi.reportCsv(params))}>
            <Download aria-hidden />
            {t("export_csv")}
          </Button>
        }
      />
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <ClassSectionFilter
          label={t("class_section")}
          allLabel={t("all_classes")}
          value={classSectionId}
          onChange={(v) => {
            setClassSectionId(v);
            setSubjectId(undefined);
          }}
        />
        <FilterSelect
          label={t("subject")}
          allLabel={t("all_subjects")}
          disabled={!classSectionId}
          value={subjectId ? String(subjectId) : undefined}
          onChange={(v) => setSubjectId(v ? Number(v) : undefined)}
          options={subjectOptions(subjects.data)}
        />
        <DatePicker
          className="w-full sm:w-44"
          value={dateFrom}
          onChange={setDateFrom}
          placeholder={t("date_from")}
        />
        <DatePicker
          className="w-full sm:w-44"
          value={dateTo}
          onChange={setDateTo}
          placeholder={t("date_to")}
        />
      </div>
      {query.isPending ? (
        <Skeleton className="h-64 w-full" />
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : (
        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard label={t("homework")} value={String(query.data.totals.homework)} />
            <StatCard
              label={t("submitted")}
              value={`${query.data.totals.submitted}/${query.data.totals.students}`}
              hint={t("submission_rate_value", { rate: query.data.totals.submission_rate })}
            />
            <StatCard label={t("late_count")} value={String(query.data.totals.late)} />
            <StatCard label={t("evaluated")} value={String(query.data.totals.evaluated)} />
          </div>
          {query.data.rows.length === 0 ? (
            <EmptyState title={t("report_empty")} description={t("report_empty_hint")} />
          ) : (
            <div className="overflow-x-auto rounded-md border">
              <Table aria-label={t("report_title")}>
                <TableHeader>
                  <TableRow>
                    <TableHead>{t("title")}</TableHead>
                    <TableHead>{t("class_section")}</TableHead>
                    <TableHead>{t("subject")}</TableHead>
                    <TableHead>{t("due_date")}</TableHead>
                    <TableHead className="text-end">{t("students")}</TableHead>
                    <TableHead className="text-end">{t("submitted")}</TableHead>
                    <TableHead className="text-end">{t("late_count")}</TableHead>
                    <TableHead className="text-end">{t("pending")}</TableHead>
                    <TableHead className="text-end">{t("evaluated")}</TableHead>
                    <TableHead className="text-end">{t("submission_rate")}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {query.data.rows.map((row) => (
                    <TableRow key={row.homework_id}>
                      <TableCell>
                        <button
                          type="button"
                          className="text-start font-medium hover:underline"
                          onClick={() => setDetail(row.homework_id)}
                        >
                          {row.title}
                        </button>
                      </TableCell>
                      <TableCell>{row.class_section}</TableCell>
                      <TableCell>{row.subject}</TableCell>
                      <TableCell>
                        <DateText value={row.due_date} />
                      </TableCell>
                      <TableCell className="text-end tabular-nums">{row.students}</TableCell>
                      <TableCell className="text-end tabular-nums">{row.submitted}</TableCell>
                      <TableCell className="text-end tabular-nums">{row.late}</TableCell>
                      <TableCell className="text-end tabular-nums">{row.pending}</TableCell>
                      <TableCell className="text-end tabular-nums">{row.evaluated}</TableCell>
                      <TableCell className="text-end tabular-nums">
                        {row.submission_rate}%
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </div>
      )}
      <StudentReportDialog homeworkId={detail} onOpenChange={(open) => !open && setDetail(null)} />
    </RequirePermission>
  );
}
