"use client";

import { ArrowLeft, CalendarClock, Clock, Eye, EyeOff, Pencil, Send, Users } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { Suspense, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DateText } from "@/components/date-text";
import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { StatCard } from "@/components/stat-card";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Can, useCan } from "@/lib/permissions";

import { useExamMutations, useOnlineExam } from "../api";
import { ExamAttemptsPanel } from "./exam-attempts-panel";
import { ExamFormSheet } from "./exam-form-sheet";
import { ExamQuestionsPanel } from "./exam-questions-panel";
import { ExamResultsPanel } from "./exam-results-panel";
import { ExamStudentsPanel } from "./exam-students-panel";
import { ExamStatusBadge, SanitizedHtml } from "./shared";

const TABS = ["questions", "students", "attempts", "results"] as const;
type Tab = (typeof TABS)[number];

export function ExamDetailPage({ examId }: { examId: number }) {
  // useSearchParams (the ?tab= state) needs a Suspense boundary in the App Router.
  return (
    <Suspense fallback={<Skeleton className="h-64 w-full" />}>
      <ExamDetail examId={examId} />
    </Suspense>
  );
}

function ExamDetail({ examId }: { examId: number }) {
  const t = useTranslations("onlineExams");
  const query = useOnlineExam(examId);
  const { publish } = useExamMutations(examId);
  const can = useCan();
  const router = useRouter();
  const pathname = usePathname();
  const search = useSearchParams();
  const requested = search.get("tab") as Tab | null;
  const tab: Tab = requested && TABS.includes(requested) ? requested : "questions";
  const [editing, setEditing] = useState(false);
  const [confirmUnpublish, setConfirmUnpublish] = useState(false);

  if (query.isPending) {
    return (
      <div className="space-y-4" role="status" aria-label={t("loading")}>
        <Skeleton className="h-10 w-72" />
        <Skeleton className="h-28 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  const exam = query.data;

  const visibleTabs = TABS.filter((name) => {
    if (name === "questions")
      return can("online_exam_question:view") || can("online_exam_question:edit");
    if (name === "students") return can("online_exam_student:view");
    if (name === "attempts") return can("online_exam:view") || can("online_exam_student:view");
    return can("online_exam:view");
  });
  const activeTab = visibleTabs.includes(tab) ? tab : (visibleTabs[0] ?? "questions");

  return (
    <div className="space-y-4">
      <PageHeader
        title={
          <span className="flex flex-wrap items-center gap-2">
            {exam.title}
            <ExamStatusBadge status={exam.status} />
          </span>
        }
        description={
          <Link
            href="/admin/online-exams"
            className="inline-flex items-center gap-1 hover:underline"
          >
            <ArrowLeft className="size-4 rtl:rotate-180" aria-hidden />
            {t("back_to_exams")}
          </Link>
        }
        actions={
          <Can perm="online_exam:edit">
            <Button
              variant="outline"
              disabled={exam.results_published}
              onClick={() => setEditing(true)}
            >
              <Pencil data-icon="inline-start" aria-hidden />
              {t("edit_exam")}
            </Button>
            {exam.is_published ? (
              <Button
                variant="outline"
                disabled={exam.attempt_count > 0 || exam.results_published || publish.isPending}
                onClick={() => setConfirmUnpublish(true)}
              >
                <EyeOff data-icon="inline-start" aria-hidden />
                {t("unpublish")}
              </Button>
            ) : (
              <Button
                disabled={publish.isPending}
                onClick={() =>
                  publish.mutate(
                    { id: exam.id, publish: true },
                    { onSuccess: () => toast.success(t("exam_published")) },
                  )
                }
              >
                <Send data-icon="inline-start" aria-hidden />
                {t("publish")}
              </Button>
            )}
          </Can>
        }
      />
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard
          label={t("window")}
          icon={CalendarClock}
          value={<DateText value={exam.starts_at} withTime className="text-base" />}
          hint={
            <>
              {t("until")} <DateText value={exam.ends_at} withTime />
            </>
          }
        />
        <StatCard
          label={t("duration")}
          icon={Clock}
          value={t("minutes", { count: exam.duration_minutes })}
          hint={t("attempts_allowed_value", { count: exam.attempts_allowed })}
        />
        <StatCard
          label={t("questions")}
          icon={Eye}
          value={exam.question_count}
          hint={t("total_marks_value", { marks: exam.total_marks, pass: exam.passing_percent })}
        />
        <StatCard
          label={t("students")}
          icon={Users}
          value={exam.student_count}
          hint={t("attempts_count", { count: exam.attempt_count })}
        />
      </div>
      {exam.instructions_html ? (
        <details className="rounded-lg border p-3">
          <summary className="cursor-pointer text-sm font-medium">{t("instructions")}</summary>
          <SanitizedHtml html={exam.instructions_html} className="pt-2" />
        </details>
      ) : null}
      <Tabs
        value={activeTab}
        onValueChange={(value) => router.replace(`${pathname}?tab=${value}`, { scroll: false })}
      >
        <TabsList>
          {visibleTabs.map((name) => (
            <TabsTrigger key={name} value={name}>
              {t(`tab_${name}`)}
            </TabsTrigger>
          ))}
        </TabsList>
        <TabsContent value="questions" className="pt-3">
          <ExamQuestionsPanel exam={exam} />
        </TabsContent>
        <TabsContent value="students" className="pt-3">
          <ExamStudentsPanel exam={exam} />
        </TabsContent>
        <TabsContent value="attempts" className="pt-3">
          <ExamAttemptsPanel exam={exam} />
        </TabsContent>
        <TabsContent value="results" className="pt-3">
          <ExamResultsPanel exam={exam} />
        </TabsContent>
      </Tabs>
      <ExamFormSheet exam={editing ? exam : null} onClose={() => setEditing(false)} />
      <ConfirmDialog
        open={confirmUnpublish}
        onOpenChange={setConfirmUnpublish}
        title={t("unpublish_title")}
        description={t("unpublish_description")}
        confirmLabel={t("unpublish")}
        pending={publish.isPending}
        onConfirm={() =>
          publish.mutate(
            { id: exam.id, publish: false },
            {
              onSuccess: () => {
                toast.success(t("exam_unpublished"));
                setConfirmUnpublish(false);
              },
            },
          )
        }
      />
    </div>
  );
}
