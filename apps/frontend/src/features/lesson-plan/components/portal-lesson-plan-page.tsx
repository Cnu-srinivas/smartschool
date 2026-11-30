"use client";

import { CalendarRange, CheckCircle2, Circle, ListChecks } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { toast } from "sonner";

import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  FeatureDisabled,
  PortalErrorState,
  PortalSection,
  SectionSkeleton,
  usePortalFeature,
} from "@/features/portal/components/portal-section";

import {
  lessonPlanApi,
  usePortalLessonPlanMutation,
  usePortalPlan,
  usePortalPlans,
  usePortalSyllabus,
} from "../api";
import { addDays, weekStart } from "../schemas";
import { CommentThread, PlanBody } from "./entry-detail-sheet";
import { WeekNav, byDate } from "./lesson-plan-page";
import { PercentBar, shortTime } from "./shared";

function PlanDialog({
  studentId,
  entryId,
  onOpenChange,
}: {
  studentId: number;
  entryId: number | null;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("lessonPlan");
  const query = usePortalPlan(studentId, entryId);
  const add = usePortalLessonPlanMutation(
    studentId,
    ({ id, message }: { id: number; message: string }) =>
      lessonPlanApi.portalComment(studentId, id, message),
  );
  const remove = usePortalLessonPlanMutation(
    studentId,
    ({ id, commentId }: { id: number; commentId: number }) =>
      lessonPlanApi.portalDeleteComment(studentId, id, commentId),
  );
  const plan = query.data;
  return (
    <Dialog open={entryId !== null} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>
            {plan ? `${plan.lesson_name} — ${plan.topic_name}` : t("lesson_plan")}
          </DialogTitle>
          {plan ? (
            <DialogDescription>
              {plan.subject.name} · <DateText value={plan.plan_date} /> {shortTime(plan.time_from)}–
              {shortTime(plan.time_to)}
              {plan.staff_name ? ` · ${plan.staff_name}` : ""}
            </DialogDescription>
          ) : null}
        </DialogHeader>
        {query.isPending ? (
          <Skeleton className="h-40 w-full" />
        ) : query.isError ? (
          <PortalErrorState error={query.error} onRetry={() => void query.refetch()} />
        ) : plan ? (
          <div className="space-y-6">
            <PlanBody
              plan={plan}
              onDownload={(file) => lessonPlanApi.portalDownload(studentId, plan.id, file)}
            />
            <CommentThread
              comments={plan.comments}
              canAdd
              canDelete={(c) => c.is_mine}
              adding={add.isPending}
              onAdd={(message, done) =>
                add.mutate(
                  { id: plan.id, message },
                  {
                    onSuccess: () => {
                      toast.success(t("comment_added"));
                      done();
                    },
                  },
                )
              }
              onDelete={(c) =>
                remove.mutate(
                  { id: plan.id, commentId: c.id },
                  { onSuccess: () => toast.success(t("comment_deleted")) },
                )
              }
            />
          </div>
        ) : null}
      </DialogContent>
    </Dialog>
  );
}

function PlansTab({ studentId }: { studentId: number }) {
  const t = useTranslations("lessonPlan");
  const [start, setStart] = useState(() => weekStart(new Date().toISOString().slice(0, 10)));
  const [open, setOpen] = useState<number | null>(null);
  const query = usePortalPlans(studentId, { date_from: start, date_to: addDays(start, 6) });
  return (
    <div className="space-y-3">
      <WeekNav start={start} onChange={setStart} />
      {query.isPending ? (
        <SectionSkeleton />
      ) : query.isError ? (
        <PortalErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : query.data.items.length === 0 ? (
        <EmptyState icon={CalendarRange} title={t("no_plans")} description={t("portal_no_plans")} />
      ) : (
        byDate(query.data.items).map(([date, plans]) => (
          <section key={date} className="space-y-2">
            <h2 className="text-sm font-semibold">
              <DateText value={date} />
            </h2>
            {plans.map((plan) => (
              <Card key={plan.id} className="gap-1 py-3">
                <CardContent>
                  <button
                    type="button"
                    className="w-full text-start"
                    onClick={() => setOpen(plan.id)}
                  >
                    <p className="font-medium hover:underline">
                      {shortTime(plan.time_from)}–{shortTime(plan.time_to)} · {plan.subject.name}
                    </p>
                    <p className="text-sm text-muted-foreground">
                      {plan.lesson_name} — {plan.topic_name}
                      {plan.staff_name ? ` · ${plan.staff_name}` : ""}
                      {plan.comments_count > 0
                        ? ` · ${t("comments_count", { count: plan.comments_count })}`
                        : ""}
                    </p>
                  </button>
                </CardContent>
              </Card>
            ))}
          </section>
        ))
      )}
      <PlanDialog studentId={studentId} entryId={open} onOpenChange={(o) => !o && setOpen(null)} />
    </div>
  );
}

function SyllabusTab({ studentId }: { studentId: number }) {
  const t = useTranslations("lessonPlan");
  const query = usePortalSyllabus(studentId, true);
  if (query.isPending) return <SectionSkeleton />;
  if (query.isError)
    return <PortalErrorState error={query.error} onRetry={() => void query.refetch()} />;
  if (!query.data || query.data.subjects.length === 0)
    return (
      <EmptyState icon={ListChecks} title={t("no_lessons")} description={t("portal_no_syllabus")} />
    );
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      {query.data.subjects.map((subject) => (
        <Card key={subject.subject.id}>
          <CardHeader className="space-y-2">
            <CardTitle className="text-base">{subject.subject.name}</CardTitle>
            <PercentBar
              value={subject.percentage}
              label={t("completion_of", { name: subject.subject.name })}
            />
          </CardHeader>
          <CardContent className="space-y-3">
            {subject.lessons.map((lesson) => (
              <section key={lesson.id} className="space-y-1">
                <h3 className="text-sm font-medium">{lesson.name}</h3>
                <ul className="space-y-1">
                  {lesson.topics.map((topic) => (
                    <li key={topic.id} className="flex items-center gap-2 text-sm">
                      {topic.is_completed ? (
                        <CheckCircle2 className="size-4 text-emerald-600" aria-hidden />
                      ) : (
                        <Circle className="size-4 text-muted-foreground" aria-hidden />
                      )}
                      <span>{topic.name}</span>
                      <span className="sr-only">
                        {topic.is_completed ? t("completed") : t("pending")}
                      </span>
                      {topic.completed_on ? (
                        <span className="text-xs text-muted-foreground">
                          <DateText value={topic.completed_on} />
                        </span>
                      ) : null}
                    </li>
                  ))}
                </ul>
              </section>
            ))}
          </CardContent>
        </Card>
      ))}
    </div>
  );
}

export function PortalLessonPlanPage() {
  const t = useTranslations("lessonPlan");
  const tPortal = useTranslations("portal");
  const plans = usePortalFeature("lesson_plan", "lesson_plan");
  const syllabus = usePortalFeature("syllabus_status", "lesson_plan");
  if (plans === false && syllabus === false)
    return <FeatureDisabled title={tPortal("nav.lesson_plan")} />;
  return (
    <PortalSection
      title={tPortal("nav.lesson_plan")}
      description={t("portal_description")}
      feature={null}
      module="lesson_plan"
    >
      {(studentId) => (
        <Tabs defaultValue={plans === false ? "syllabus" : "plans"}>
          <TabsList>
            {plans !== false ? <TabsTrigger value="plans">{t("lesson_plan")}</TabsTrigger> : null}
            {syllabus !== false ? (
              <TabsTrigger value="syllabus">{t("syllabus_status")}</TabsTrigger>
            ) : null}
          </TabsList>
          {plans !== false ? (
            <TabsContent value="plans" className="pt-3">
              <PlansTab studentId={studentId} />
            </TabsContent>
          ) : null}
          {syllabus !== false ? (
            <TabsContent value="syllabus" className="pt-3">
              <SyllabusTab studentId={studentId} />
            </TabsContent>
          ) : null}
        </Tabs>
      )}
    </PortalSection>
  );
}
