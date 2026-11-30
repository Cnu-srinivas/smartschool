"use client";

import { useTranslations } from "next-intl";

import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";

import { useExamPicker } from "./exam-picker";
import { ResultsPanel } from "./results-panel";

export function ExamResultsPage() {
  const t = useTranslations("exams");
  const { pickers, selection } = useExamPicker();
  return (
    <RequirePermission perm="exam_result:view">
      <PageHeader title={t("results_title")} description={t("results_description")} />
      {pickers}
      {selection.exam ? (
        <ResultsPanel exam={selection.exam} classSectionId={selection.classSectionId} />
      ) : (
        <EmptyState title={t("pick_exam")} />
      )}
    </RequirePermission>
  );
}
