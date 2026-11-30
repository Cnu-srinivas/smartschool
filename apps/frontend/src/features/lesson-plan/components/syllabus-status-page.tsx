"use client";

import { CheckCircle2, Circle, ListChecks, Undo2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { toast } from "sonner";

import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { DatePicker } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { usePermission } from "@/lib/permissions";

import { lessonPlanApi, useLessonPlanMutation, useSyllabus } from "../api";
import type { SyllabusSubject, SyllabusTopic } from "../schemas";
import { PercentBar, ScopeFilters } from "./shared";

function today(): string {
  return new Date().toISOString().slice(0, 10);
}

function CompleteDialog({
  topic,
  onOpenChange,
}: {
  topic: SyllabusTopic | null;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("lessonPlan");
  const [date, setDate] = useState<string>(today());
  const save = useLessonPlanMutation(({ id, on }: { id: number; on: string }) =>
    lessonPlanApi.setTopicStatus(id, on),
  );
  return (
    <Dialog open={topic !== null} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{t("mark_completed")}</DialogTitle>
          <DialogDescription>{topic?.name}</DialogDescription>
        </DialogHeader>
        <div className="space-y-1">
          <label htmlFor="topic-completed-on" className="text-sm font-medium">
            {t("completed_on")}
          </label>
          <DatePicker
            id="topic-completed-on"
            value={date}
            onChange={(v) => setDate(v ?? today())}
            clearable={false}
          />
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            {t("cancel")}
          </Button>
          <Button
            disabled={save.isPending}
            onClick={() =>
              topic &&
              save.mutate(
                { id: topic.id, on: date },
                {
                  onSuccess: () => {
                    toast.success(t("topic_completed"));
                    onOpenChange(false);
                  },
                },
              )
            }
          >
            {t("mark_completed")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function SubjectCard({
  subject,
  canEdit,
  onComplete,
  onReopen,
}: {
  subject: SyllabusSubject;
  canEdit: boolean;
  onComplete: (topic: SyllabusTopic) => void;
  onReopen: (topic: SyllabusTopic) => void;
}) {
  const t = useTranslations("lessonPlan");
  return (
    <Card>
      <CardHeader className="space-y-2">
        <CardTitle className="flex flex-wrap items-center justify-between gap-2 text-base">
          <span>{subject.subject.name}</span>
          <span className="text-sm font-normal text-muted-foreground">
            {t("topics_progress", {
              done: subject.topics_completed,
              total: subject.topics_total,
            })}
          </span>
        </CardTitle>
        <PercentBar
          value={subject.percentage}
          label={t("completion_of", { name: subject.subject.name })}
        />
      </CardHeader>
      <CardContent className="space-y-4">
        {subject.lessons.map((lesson) => (
          <section key={lesson.id} className="space-y-2">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-medium">{lesson.name}</h3>
              <span className="text-xs text-muted-foreground tabular-nums">
                {lesson.percentage}%
              </span>
            </div>
            {lesson.topics.length === 0 ? (
              <p className="text-xs text-muted-foreground">{t("no_topics")}</p>
            ) : (
              <ul className="divide-y rounded-md border">
                {lesson.topics.map((topic) => (
                  <li key={topic.id} className="flex items-center justify-between gap-2 px-3 py-2">
                    <span className="flex min-w-0 items-center gap-2 text-sm">
                      {topic.is_completed ? (
                        <CheckCircle2 className="size-4 shrink-0 text-emerald-600" aria-hidden />
                      ) : (
                        <Circle className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                      )}
                      <span className="truncate">{topic.name}</span>
                      {topic.completed_on ? (
                        <span className="text-xs text-muted-foreground">
                          <DateText value={topic.completed_on} />
                        </span>
                      ) : null}
                    </span>
                    {canEdit ? (
                      topic.is_completed ? (
                        <Button variant="ghost" size="sm" onClick={() => onReopen(topic)}>
                          <Undo2 aria-hidden />
                          {t("mark_pending")}
                        </Button>
                      ) : (
                        <Button variant="outline" size="sm" onClick={() => onComplete(topic)}>
                          {t("mark_completed")}
                        </Button>
                      )
                    ) : null}
                  </li>
                ))}
              </ul>
            )}
          </section>
        ))}
      </CardContent>
    </Card>
  );
}

export function SyllabusStatusPage() {
  const t = useTranslations("lessonPlan");
  const canEdit = usePermission("syllabus_status", "edit");
  const [scope, setScope] = useState<{ classSectionId?: number; subjectId?: number }>({});
  const query = useSyllabus(scope.classSectionId ?? null, scope.subjectId);
  const [completing, setCompleting] = useState<SyllabusTopic | null>(null);
  const reopen = useLessonPlanMutation((id: number) => lessonPlanApi.setTopicStatus(id, null));

  return (
    <RequirePermission perm="syllabus_status:view">
      <PageHeader title={t("syllabus_status")} description={t("syllabus_status_description")} />
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <ScopeFilters
          classSectionId={scope.classSectionId}
          subjectId={scope.subjectId}
          onChange={setScope}
        />
      </div>
      {!scope.classSectionId ? (
        <EmptyState
          icon={ListChecks}
          title={t("choose_class")}
          description={t("choose_class_hint")}
        />
      ) : query.isPending ? (
        <Skeleton className="h-64 w-full" />
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : query.data.subjects.length === 0 ? (
        <EmptyState title={t("no_lessons")} description={t("no_lessons_hint")} />
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {query.data.subjects.map((subject) => (
            <SubjectCard
              key={subject.subject.id}
              subject={subject}
              canEdit={canEdit}
              onComplete={setCompleting}
              onReopen={(topic) =>
                reopen.mutate(topic.id, { onSuccess: () => toast.success(t("topic_reopened")) })
              }
            />
          ))}
        </div>
      )}
      <CompleteDialog topic={completing} onOpenChange={(open) => !open && setCompleting(null)} />
    </RequirePermission>
  );
}
