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
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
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
import { useCan } from "@/lib/permissions";

import { useAllClassSections } from "@/features/academics/api";
import { OptionSelect } from "@/features/attendance/components/option-select";

import { onlineExamsApi, useOnlineExamOptions, useOnlineExamReport, type ReportName } from "../api";
import type { AttemptsReport, ExamResults, ExamsReport } from "../schemas";
import { ResultsTable } from "./exam-results-panel";
import { ExamStatusBadge } from "./shared";

const REPORTS = [
  { name: "exam-wise", perm: "online_exam_wise_report:view" },
  { name: "exams", perm: "online_exams_report:view" },
  { name: "attempts", perm: "online_exams_attempt_report:view" },
  { name: "ranks", perm: "online_exams_rank_report:view" },
] as const;

function CsvButton({
  name,
  query,
  disabled,
}: {
  name: ReportName;
  query: QueryParams;
  disabled?: boolean;
}) {
  const t = useTranslations("onlineExams");
  const tErrors = useTranslations("errors");
  const [busy, setBusy] = useState(false);
  return (
    <Button
      variant="outline"
      disabled={disabled || busy}
      onClick={() => {
        setBusy(true);
        void onlineExamsApi
          .downloadReport(name, query)
          .catch(() => toast.error(tErrors("generic")))
          .finally(() => setBusy(false));
      }}
    >
      <Download data-icon="inline-start" aria-hidden />
      {t("download_csv")}
    </Button>
  );
}

function ExamAndSectionFilters({
  examId,
  onExam,
  classSectionId,
  onClassSection,
}: {
  examId: number | null;
  onExam: (id: number | null) => void;
  classSectionId: number | null;
  onClassSection: (id: number | null) => void;
}) {
  const t = useTranslations("onlineExams");
  const exams = useOnlineExamOptions();
  const sections = useAllClassSections();
  return (
    <>
      <OptionSelect
        label={t("exam")}
        className="sm:w-64"
        placeholder={t("choose_exam")}
        options={exams.data?.map((e) => ({ id: e.id, label: e.name }))}
        value={examId}
        onChange={onExam}
      />
      <OptionSelect
        label={t("class_section")}
        allowEmpty
        emptyLabel={t("all_class_sections")}
        options={sections.data?.map((s) => ({ id: s.id, label: s.label }))}
        value={classSectionId}
        onChange={onClassSection}
      />
    </>
  );
}

function ResultReport({ name }: { name: "exam-wise" | "ranks" }) {
  const t = useTranslations("onlineExams");
  const [examId, setExamId] = useState<number | null>(null);
  const [classSectionId, setClassSectionId] = useState<number | null>(null);
  const query: QueryParams = {
    exam_id: examId ?? undefined,
    class_section_id: classSectionId ?? undefined,
  };
  const report = useOnlineExamReport<ExamResults>(name, query, examId !== null);
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <ExamAndSectionFilters
          examId={examId}
          onExam={setExamId}
          classSectionId={classSectionId}
          onClassSection={setClassSectionId}
        />
        <CsvButton name={name} query={query} disabled={examId === null} />
      </div>
      {examId === null ? (
        <EmptyState title={t("choose_exam")} description={t("choose_exam_hint")} />
      ) : report.isPending ? (
        <Skeleton className="h-48 w-full" />
      ) : report.isError ? (
        <ErrorState error={report.error} onRetry={() => void report.refetch()} />
      ) : (
        <ResultsTable rows={report.data.rows} />
      )}
    </div>
  );
}

function ExamsReportView() {
  const t = useTranslations("onlineExams");
  const [from, setFrom] = useState<string | null>(null);
  const [to, setTo] = useState<string | null>(null);
  const query: QueryParams = { date_from: from ?? undefined, date_to: to ?? undefined };
  const report = useOnlineExamReport<ExamsReport>("exams", query);
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <DatePicker
          value={from}
          onChange={setFrom}
          placeholder={t("date_from")}
          aria-describedby={undefined}
          className="w-44"
        />
        <DatePicker value={to} onChange={setTo} placeholder={t("date_to")} className="w-44" />
        <CsvButton name="exams" query={query} />
      </div>
      {report.isPending ? (
        <Skeleton className="h-48 w-full" />
      ) : report.isError ? (
        <ErrorState error={report.error} onRetry={() => void report.refetch()} />
      ) : report.data.rows.length === 0 ? (
        <EmptyState title={t("no_results")} />
      ) : (
        <div className="overflow-x-auto rounded-md border">
          <Table aria-label={t("report_exams")}>
            <TableHeader>
              <TableRow>
                <TableHead>{t("exam")}</TableHead>
                <TableHead>{t("starts_at")}</TableHead>
                <TableHead>{t("status_label")}</TableHead>
                <TableHead className="text-end">{t("questions")}</TableHead>
                <TableHead className="text-end">{t("students")}</TableHead>
                <TableHead className="text-end">{t("attempted")}</TableHead>
                <TableHead className="text-end">{t("passed")}</TableHead>
                <TableHead className="text-end">{t("failed")}</TableHead>
                <TableHead className="text-end">{t("pending_evaluation")}</TableHead>
                <TableHead className="text-end">{t("average")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {report.data.rows.map((row) => (
                <TableRow key={row.exam_id}>
                  <TableCell className="font-medium">{row.title}</TableCell>
                  <TableCell>
                    <DateText value={row.starts_at} withTime />
                  </TableCell>
                  <TableCell>
                    <ExamStatusBadge status={row.status} />
                  </TableCell>
                  <TableCell className="text-end tabular-nums">{row.question_count}</TableCell>
                  <TableCell className="text-end tabular-nums">{row.assigned}</TableCell>
                  <TableCell className="text-end tabular-nums">{row.attempted}</TableCell>
                  <TableCell className="text-end tabular-nums">{row.passed}</TableCell>
                  <TableCell className="text-end tabular-nums">{row.failed}</TableCell>
                  <TableCell className="text-end tabular-nums">{row.pending_evaluation}</TableCell>
                  <TableCell className="text-end tabular-nums">
                    {row.average_percentage === null ? "—" : `${row.average_percentage}%`}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </div>
  );
}

function AttemptsReportView() {
  const t = useTranslations("onlineExams");
  const [from, setFrom] = useState<string | null>(null);
  const [to, setTo] = useState<string | null>(null);
  const [examId, setExamId] = useState<number | null>(null);
  const [classSectionId, setClassSectionId] = useState<number | null>(null);
  const exams = useOnlineExamOptions();
  const sections = useAllClassSections();
  const query: QueryParams = {
    date_from: from ?? undefined,
    date_to: to ?? undefined,
    exam_id: examId ?? undefined,
    class_section_id: classSectionId ?? undefined,
  };
  const report = useOnlineExamReport<AttemptsReport>("attempts", query);
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <DatePicker value={from} onChange={setFrom} placeholder={t("date_from")} className="w-44" />
        <DatePicker value={to} onChange={setTo} placeholder={t("date_to")} className="w-44" />
        <OptionSelect
          label={t("exam")}
          className="sm:w-64"
          allowEmpty
          emptyLabel={t("all_exams")}
          options={exams.data?.map((e) => ({ id: e.id, label: e.name }))}
          value={examId}
          onChange={setExamId}
        />
        <OptionSelect
          label={t("class_section")}
          allowEmpty
          emptyLabel={t("all_class_sections")}
          options={sections.data?.map((s) => ({ id: s.id, label: s.label }))}
          value={classSectionId}
          onChange={setClassSectionId}
        />
        <CsvButton name="attempts" query={query} />
      </div>
      {report.isPending ? (
        <Skeleton className="h-48 w-full" />
      ) : report.isError ? (
        <ErrorState error={report.error} onRetry={() => void report.refetch()} />
      ) : report.data.rows.length === 0 ? (
        <EmptyState title={t("no_results")} />
      ) : (
        <>
          {report.data.truncated ? (
            <p className="text-sm text-muted-foreground">{t("report_truncated")}</p>
          ) : null}
          <div className="overflow-x-auto rounded-md border">
            <Table aria-label={t("report_attempts")}>
              <TableHeader>
                <TableRow>
                  <TableHead>{t("exam")}</TableHead>
                  <TableHead>{t("student")}</TableHead>
                  <TableHead>{t("class_section")}</TableHead>
                  <TableHead className="text-end">{t("attempt_no")}</TableHead>
                  <TableHead>{t("started_at")}</TableHead>
                  <TableHead>{t("submitted_at")}</TableHead>
                  <TableHead className="text-end">{t("score")}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {report.data.rows.map((row) => (
                  <TableRow key={row.id}>
                    <TableCell>{row.exam_title}</TableCell>
                    <TableCell>
                      {row.student_name}
                      <span className="block text-xs text-muted-foreground">
                        {row.admission_no}
                      </span>
                    </TableCell>
                    <TableCell>{row.class_section_label}</TableCell>
                    <TableCell className="text-end tabular-nums">{row.attempt_no}</TableCell>
                    <TableCell>
                      <DateText value={row.started_at} withTime />
                    </TableCell>
                    <TableCell>
                      {row.submitted_at ? <DateText value={row.submitted_at} withTime /> : "—"}
                      {row.auto_submitted ? (
                        <Badge variant="outline" className="ms-1">
                          {t("auto_submitted")}
                        </Badge>
                      ) : null}
                      {row.status === "in_progress" ? (
                        <Badge variant="outline" className="ms-1">
                          {t("attempt_status.in_progress")}
                        </Badge>
                      ) : null}
                    </TableCell>
                    <TableCell className="text-end tabular-nums">
                      {row.score === null ? "—" : `${row.score} / ${row.max_score ?? "—"}`}
                      {row.pending_evaluation ? (
                        <span className="block text-xs text-muted-foreground">
                          {t("result_status.pending_evaluation")}
                        </span>
                      ) : null}
                    </TableCell>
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

export function OnlineExamReportsPage() {
  const t = useTranslations("onlineExams");
  const can = useCan();
  const visible = REPORTS.filter((r) => can(r.perm));
  const [tab, setTab] = useState<string>(visible[0]?.name ?? "exam-wise");

  return (
    <RequirePermission perm={REPORTS.map((r) => r.perm)}>
      <PageHeader title={t("reports_title")} description={t("reports_description")} />
      <Tabs value={tab} onValueChange={setTab}>
        <TabsList>
          {visible.map((r) => (
            <TabsTrigger key={r.name} value={r.name}>
              {t(`report_${r.name.replace("-", "_")}`)}
            </TabsTrigger>
          ))}
        </TabsList>
        {visible.map((r) => (
          <TabsContent key={r.name} value={r.name} className="pt-3">
            {r.name === "exams" ? (
              <ExamsReportView />
            ) : r.name === "attempts" ? (
              <AttemptsReportView />
            ) : (
              <ResultReport name={r.name} />
            )}
          </TabsContent>
        ))}
      </Tabs>
    </RequirePermission>
  );
}
