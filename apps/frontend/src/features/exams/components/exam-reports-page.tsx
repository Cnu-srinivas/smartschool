"use client";

import { useTranslations } from "next-intl";

import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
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
import { useCan } from "@/lib/permissions";

import { useRankReport } from "../api";
import { useExamPicker } from "./exam-picker";
import { ResultStatusBadge } from "./result-status-badge";
import { ResultsPanel } from "./results-panel";

export function ExamReportsPage() {
  const t = useTranslations("exams");
  const can = useCan();
  const { pickers, selection } = useExamPicker();
  const tabs = [
    { key: "marks", perm: "exam_marks_report:view" },
    { key: "rank", perm: "rank_report:view" },
  ] as const;
  const visible = tabs.filter((tab) => can(tab.perm));
  return (
    <RequirePermission perm={["exam_marks_report:view", "rank_report:view"]}>
      <PageHeader title={t("reports_title")} description={t("reports_description")} />
      {pickers}
      {!selection.exam ? (
        <EmptyState title={t("pick_exam")} />
      ) : (
        <Tabs defaultValue={visible[0]?.key}>
          <TabsList>
            {visible.map((tab) => (
              <TabsTrigger key={tab.key} value={tab.key}>
                {t(`report_${tab.key}`)}
              </TabsTrigger>
            ))}
          </TabsList>
          <TabsContent value="marks">
            <ResultsPanel exam={selection.exam} classSectionId={selection.classSectionId} report />
          </TabsContent>
          <TabsContent value="rank">
            <RankReportView examId={selection.exam.id} classSectionId={selection.classSectionId} />
          </TabsContent>
        </Tabs>
      )}
    </RequirePermission>
  );
}

function RankReportView({
  examId,
  classSectionId,
}: {
  examId: number;
  classSectionId: number | null;
}) {
  const t = useTranslations("exams");
  const report = useRankReport(examId, classSectionId);
  if (classSectionId === null) return <EmptyState title={t("pick_class_section")} />;
  if (report.isPending) return <Skeleton className="h-32 w-full" />;
  if (report.error)
    return <ErrorState error={report.error} onRetry={() => void report.refetch()} />;
  if (!report.data.ranks_generated_at) return <EmptyState title={t("ranks_not_generated")} />;
  return (
    <div className="mt-2 rounded-lg border">
      <Table aria-label={t("report_rank")}>
        <TableHeader>
          <TableRow>
            <TableHead>{t("rank")}</TableHead>
            <TableHead>{t("student")}</TableHead>
            <TableHead className="text-end">{t("percentage")}</TableHead>
            <TableHead className="text-end">{t("gpa")}</TableHead>
            <TableHead>{t("result")}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {report.data.rows.map((row) => (
            <TableRow key={row.exam_student_id}>
              <TableCell>{row.rank ?? "-"}</TableCell>
              <TableCell>
                {row.full_name}{" "}
                <span className="text-xs text-muted-foreground">{row.admission_no}</span>
              </TableCell>
              <TableCell className="text-end">{row.percentage ?? "-"}</TableCell>
              <TableCell className="text-end">{row.gpa ?? "-"}</TableCell>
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
