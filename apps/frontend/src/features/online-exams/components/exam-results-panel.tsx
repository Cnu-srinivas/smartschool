"use client";

import { Award, Download, EyeOff, Send, Trophy, Users } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { StatCard } from "@/components/stat-card";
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

import { useAllClassSections } from "@/features/academics/api";
import { OptionSelect } from "@/features/attendance/components/option-select";

import { onlineExamsApi, useExamMutations, useExamResults } from "../api";
import type { OnlineExam, ResultRow } from "../schemas";
import { ResultStatusBadge } from "./shared";

export function ExamResultsPanel({ exam }: { exam: OnlineExam }) {
  const t = useTranslations("onlineExams");
  const tErrors = useTranslations("errors");
  const [classSectionId, setClassSectionId] = useState<number | null>(null);
  const sections = useAllClassSections();
  const query = useExamResults(exam.id, classSectionId);
  const { publishResults } = useExamMutations(exam.id);
  const [confirming, setConfirming] = useState<"publish" | "unpublish" | null>(null);
  const windowClosed = new Date(exam.ends_at).getTime() <= Date.now();

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <OptionSelect
          label={t("class_section")}
          allowEmpty
          emptyLabel={t("all_class_sections")}
          options={sections.data?.map((s) => ({ id: s.id, label: s.label }))}
          value={classSectionId}
          onChange={setClassSectionId}
        />
        <div className="flex flex-wrap gap-2">
          <Button
            variant="outline"
            onClick={() =>
              void onlineExamsApi
                .downloadResults(exam.id)
                .catch(() => toast.error(tErrors("generic")))
            }
          >
            <Download data-icon="inline-start" aria-hidden />
            {t("download_csv")}
          </Button>
          <Can perm="online_exam:edit">
            {exam.results_published ? (
              <Button variant="outline" onClick={() => setConfirming("unpublish")}>
                <EyeOff data-icon="inline-start" aria-hidden />
                {t("unpublish_results")}
              </Button>
            ) : (
              <Button
                disabled={!exam.is_published || !windowClosed}
                title={!windowClosed ? t("publish_results_wait") : undefined}
                onClick={() => setConfirming("publish")}
              >
                <Send data-icon="inline-start" aria-hidden />
                {t("publish_results")}
              </Button>
            )}
          </Can>
        </div>
      </div>
      {!exam.results_published && !windowClosed ? (
        <p className="text-sm text-muted-foreground">{t("publish_results_wait")}</p>
      ) : null}
      {query.isPending ? (
        <Skeleton className="h-64 w-full" />
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <StatCard
              label={t("attempted")}
              icon={Users}
              value={`${query.data.summary.attempted} / ${query.data.summary.assigned}`}
              hint={t("in_progress_count", { count: query.data.summary.in_progress })}
            />
            <StatCard
              label={t("passed")}
              icon={Award}
              value={query.data.summary.passed}
              hint={t("failed_count", { count: query.data.summary.failed })}
            />
            <StatCard
              label={t("pending_evaluation")}
              value={query.data.summary.pending_evaluation}
            />
            <StatCard
              label={t("average")}
              icon={Trophy}
              value={
                query.data.summary.average_percentage === null
                  ? "—"
                  : `${query.data.summary.average_percentage}%`
              }
              hint={
                query.data.summary.highest_score === null
                  ? undefined
                  : t("highest_score", { score: query.data.summary.highest_score })
              }
            />
          </div>
          <ResultsTable rows={query.data.rows} />
        </>
      )}
      <ConfirmDialog
        open={confirming !== null}
        onOpenChange={(open) => !open && setConfirming(null)}
        title={confirming === "unpublish" ? t("unpublish_results") : t("publish_results")}
        description={
          confirming === "unpublish"
            ? t("unpublish_results_description")
            : t("publish_results_description")
        }
        confirmLabel={confirming === "unpublish" ? t("unpublish_results") : t("publish_results")}
        pending={publishResults.isPending}
        onConfirm={() =>
          publishResults.mutate(
            { id: exam.id, publish: confirming === "publish" },
            {
              onSuccess: () => {
                toast.success(
                  confirming === "publish" ? t("results_published") : t("results_unpublished"),
                );
                setConfirming(null);
                void query.refetch();
              },
            },
          )
        }
      />
    </div>
  );
}

export function ResultsTable({ rows }: { rows: ResultRow[] }) {
  const t = useTranslations("onlineExams");
  if (rows.length === 0) return <EmptyState title={t("no_results")} />;
  return (
    <div className="overflow-x-auto rounded-md border">
      <Table aria-label={t("results")}>
        <TableHeader>
          <TableRow>
            <TableHead className="w-16">{t("rank")}</TableHead>
            <TableHead>{t("admission_no")}</TableHead>
            <TableHead>{t("student")}</TableHead>
            <TableHead>{t("class_section")}</TableHead>
            <TableHead className="text-end">{t("attempts")}</TableHead>
            <TableHead className="text-end">{t("score")}</TableHead>
            <TableHead className="text-end">{t("percentage")}</TableHead>
            <TableHead>{t("status_label")}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((row) => (
            <TableRow key={row.exam_student_id}>
              <TableCell className="tabular-nums">{row.rank ?? "—"}</TableCell>
              <TableCell>{row.admission_no}</TableCell>
              <TableCell>{row.student_name}</TableCell>
              <TableCell>{row.class_section_label}</TableCell>
              <TableCell className="text-end tabular-nums">{row.attempts_used}</TableCell>
              <TableCell className="text-end tabular-nums">
                {row.score === null ? "—" : `${row.score} / ${row.max_score}`}
              </TableCell>
              <TableCell className="text-end tabular-nums">
                {row.percentage === null ? "—" : `${row.percentage}%`}
              </TableCell>
              <TableCell>
                <ResultStatusBadge status={row.status} />
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
