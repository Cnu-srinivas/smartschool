"use client";

import { Eye, EyeOff } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { toast } from "sonner";

import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Can, useCan } from "@/lib/permissions";

import { OptionSelect } from "@/features/attendance/components/option-select";

import { useExam, useExamClassSections, useExamMutations } from "../api";
import { ExamStudentsPanel } from "./exam-students-panel";
import { MarksEntry } from "./marks-entry";
import { ResultsPanel } from "./results-panel";
import { ScheduleEditor } from "./schedule-editor";

export function ExamPage({ examId }: { examId: number }) {
  const t = useTranslations("exams");
  const exam = useExam(examId);
  const sections = useExamClassSections();
  const { publish } = useExamMutations();
  const can = useCan();
  const [cs, setCs] = useState<number | null>(null);

  const tabs = [
    { key: "schedule", perm: "exam_subject:view" },
    { key: "students", perm: "exam_student:view" },
    { key: "marks", perm: "exam_marks:view" },
    { key: "results", perm: "exam_result:view" },
  ] as const;
  const visible = tabs.filter((tab) => can(tab.perm));

  return (
    <RequirePermission
      perm={["exam:view", "exam_subject:view", "exam_marks:view", "exam_result:view"]}
    >
      {exam.isPending ? (
        <Skeleton className="h-40 w-full" />
      ) : exam.error ? (
        <ErrorState error={exam.error} onRetry={() => void exam.refetch()} />
      ) : (
        <>
          <PageHeader
            title={`${exam.data.exam_group_name ?? ""} · ${exam.data.name}`}
            description={exam.data.exam_type ? t(`type_${exam.data.exam_type}`) : undefined}
            actions={
              <>
                <StatusBadge status={exam.data.is_published ? "published" : "draft"} />
                <Can perm="exam_publish:edit">
                  <Button
                    variant={exam.data.is_published ? "outline" : "default"}
                    disabled={publish.isPending}
                    onClick={() =>
                      publish.mutate(
                        { id: examId, publish: !exam.data.is_published },
                        {
                          onSuccess: (e) =>
                            toast.success(e.is_published ? t("published") : t("unpublished")),
                        },
                      )
                    }
                  >
                    {exam.data.is_published ? (
                      <EyeOff data-icon="inline-start" aria-hidden />
                    ) : (
                      <Eye data-icon="inline-start" aria-hidden />
                    )}
                    {exam.data.is_published ? t("unpublish") : t("publish")}
                  </Button>
                </Can>
              </>
            }
          />
          {exam.data.is_published ? (
            <Alert className="mb-4">
              <AlertDescription>{t("locked_hint")}</AlertDescription>
            </Alert>
          ) : null}
          <div className="mb-4">
            <OptionSelect
              label={t("class_section")}
              options={sections.data}
              value={cs}
              onChange={setCs}
            />
          </div>
          <Tabs defaultValue={visible[0]?.key}>
            <TabsList>
              {visible.map((tab) => (
                <TabsTrigger key={tab.key} value={tab.key}>
                  {t(`tab_${tab.key}`)}
                </TabsTrigger>
              ))}
            </TabsList>
            <TabsContent value="schedule">
              <ScheduleEditor exam={exam.data} classSectionId={cs} />
            </TabsContent>
            <TabsContent value="students">
              <ExamStudentsPanel exam={exam.data} classSectionId={cs} />
            </TabsContent>
            <TabsContent value="marks">
              <MarksEntry exam={exam.data} classSectionId={cs} />
            </TabsContent>
            <TabsContent value="results">
              <ResultsPanel exam={exam.data} classSectionId={cs} />
            </TabsContent>
          </Tabs>
        </>
      )}
    </RequirePermission>
  );
}
