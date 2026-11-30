"use client";

import { Download, FileText, ListOrdered } from "lucide-react";
import { useTranslations } from "next-intl";
import { toast } from "sonner";

import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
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
import { Can } from "@/lib/permissions";
import { cn } from "@/lib/utils";

import { downloadExamCsv, downloadPdf, useExamResults, useGenerateRanks } from "../api";
import type { Exam, ExamResults } from "../schemas";
import { ResultStatusBadge } from "./result-status-badge";

export function ResultsPanel({
  exam,
  classSectionId,
  report = false,
}: {
  exam: Exam;
  classSectionId: number | null;
  /** Reports menu: uses the exam_marks_report endpoint and hides actions. */
  report?: boolean;
}) {
  const t = useTranslations("exams");
  const results = useExamResults(exam.id, classSectionId, report);
  const ranks = useGenerateRanks();

  if (classSectionId === null) return <EmptyState title={t("pick_class_section")} />;
  if (results.isPending) return <Skeleton className="h-48 w-full" />;
  if (results.error)
    return <ErrorState error={results.error} onRetry={() => void results.refetch()} />;
  const data = results.data;
  const params = { class_section_id: classSectionId };
  const fail = () => toast.error(t("download_failed"));

  return (
    <div className="flex flex-col gap-3 pt-2">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm" aria-live="polite">
          {t("summary_counts", {
            passed: data.passed,
            failed: data.failed,
            incomplete: data.incomplete,
          })}
        </span>
        <div className="ms-auto flex flex-wrap gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() =>
              downloadExamCsv(
                `/exams/${exam.id}/${report ? "marks-report" : "results"}`,
                params,
                `results-${exam.name}`,
              ).catch(fail)
            }
          >
            <Download data-icon="inline-start" aria-hidden />
            {t("export_csv")}
          </Button>
          {!report ? (
            <>
              <Can perm="generate_rank:edit">
                <Button
                  variant="outline"
                  size="sm"
                  disabled={ranks.isPending}
                  onClick={() =>
                    ranks.mutate(
                      { examId: exam.id, cs: classSectionId },
                      { onSuccess: () => toast.success(t("ranks_generated")) },
                    )
                  }
                >
                  <ListOrdered data-icon="inline-start" aria-hidden />
                  {t("generate_ranks")}
                </Button>
              </Can>
              <Can perm="print_marksheet:view">
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() =>
                    downloadPdf(`/exams/${exam.id}/marksheets.pdf`, params).catch(fail)
                  }
                >
                  <FileText data-icon="inline-start" aria-hidden />
                  {t("marksheets_pdf")}
                </Button>
              </Can>
            </>
          ) : null}
        </div>
      </div>
      {data.rows.length === 0 ? (
        <EmptyState title={t("no_results")} />
      ) : (
        <ResultsTable
          data={data}
          examId={exam.id}
          classSectionId={classSectionId}
          showPdf={!report}
        />
      )}
    </div>
  );
}

export function ResultsTable({
  data,
  examId,
  classSectionId,
  showPdf,
}: {
  data: ExamResults;
  examId: number;
  classSectionId: number;
  showPdf: boolean;
}) {
  const t = useTranslations("exams");
  const gradeOnly = data.exam_type === "grade_only";
  const gpa = data.exam_type === "gpa";
  return (
    <div className="overflow-x-auto rounded-lg border">
      <Table aria-label={t("results_label", { section: data.class_section_label })}>
        <TableHeader>
          <TableRow>
            <TableHead>{t("rank")}</TableHead>
            <TableHead>{t("student")}</TableHead>
            {data.subjects.map((s) => (
              <TableHead key={s.exam_subject_id} className="text-end">
                {s.name}
                {!gradeOnly ? (
                  <span className="block text-xs font-normal text-muted-foreground">
                    /{s.max_marks}
                  </span>
                ) : null}
              </TableHead>
            ))}
            {!gradeOnly ? <TableHead className="text-end">{t("total")}</TableHead> : null}
            {!gradeOnly ? <TableHead className="text-end">{t("percentage")}</TableHead> : null}
            {gpa ? <TableHead className="text-end">{t("gpa")}</TableHead> : null}
            <TableHead>{t("grade")}</TableHead>
            <TableHead>{t("division")}</TableHead>
            <TableHead>{t("result")}</TableHead>
            {showPdf ? <TableHead className="w-12" /> : null}
          </TableRow>
        </TableHeader>
        <TableBody>
          {data.rows.map((row) => (
            <TableRow key={row.exam_student_id}>
              <TableCell>
                {row.rank ?? "-"}
                {row.stored_rank !== null && row.stored_rank !== row.rank ? (
                  <span className="ms-1 text-xs text-muted-foreground" title={t("stored_rank")}>
                    ({row.stored_rank})
                  </span>
                ) : null}
              </TableCell>
              <TableCell>
                <div className="font-medium">{row.full_name}</div>
                <div className="text-xs text-muted-foreground">{row.admission_no}</div>
              </TableCell>
              {row.subjects.map((s) => (
                <TableCell
                  key={s.exam_subject_id}
                  className={cn("text-end", s.passed === false && "text-destructive")}
                >
                  {s.status === "present"
                    ? gradeOnly
                      ? (s.grade ?? "-")
                      : s.marks
                    : s.status === "missing"
                      ? "—"
                      : t(`mark_${s.status}`)}
                  {!gradeOnly && s.grade && s.status === "present" ? (
                    <span className="ms-1 text-xs text-muted-foreground">{s.grade}</span>
                  ) : null}
                </TableCell>
              ))}
              {!gradeOnly ? (
                <TableCell className="text-end">
                  {row.total_obtained}/{row.total_max}
                </TableCell>
              ) : null}
              {!gradeOnly ? (
                <TableCell className="text-end">{row.percentage ?? "-"}</TableCell>
              ) : null}
              {gpa ? <TableCell className="text-end">{row.gpa ?? "-"}</TableCell> : null}
              <TableCell>{row.grade ?? "-"}</TableCell>
              <TableCell>{row.division ?? "-"}</TableCell>
              <TableCell>
                <ResultStatusBadge status={row.status} />
              </TableCell>
              {showPdf ? (
                <TableCell>
                  <Can perm="print_marksheet:view">
                    <Button
                      size="icon-sm"
                      variant="ghost"
                      aria-label={t("marksheet_for", { name: row.full_name })}
                      onClick={() =>
                        downloadPdf(`/exams/${examId}/marksheets.pdf`, {
                          class_section_id: classSectionId,
                          exam_student_id: row.exam_student_id,
                        }).catch(() => toast.error(t("download_failed")))
                      }
                    >
                      <FileText aria-hidden />
                    </Button>
                  </Can>
                </TableCell>
              ) : null}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
