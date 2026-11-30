"use client";

import { ArrowLeft, ChevronRight, Clock, Loader2, MonitorCheck, Play, Trophy } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { toast } from "sonner";

import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { isApiError } from "@/lib/api-client";
import { useMe } from "@/lib/auth/auth-provider";

import {
  PortalErrorState,
  PortalSection,
  SectionSkeleton,
} from "@/features/portal/components/portal-section";
import { SimplePager } from "@/features/portal/components/shared";

import {
  useAttemptMutations,
  usePortalOnlineExam,
  usePortalOnlineExams,
  usePortalOnlineResult,
} from "../api";
import type { PortalExam } from "../schemas";
import { ReviewCard } from "./exam-attempts-panel";
import { PortalStateBadge, ResultStatusBadge, SanitizedHtml } from "./shared";

export const PORTAL_FEATURE = "online_examination" as const;
export const PORTAL_MODULE = "online_examination" as const;
const PAGE_SIZE = 10;

/* --------------------------------------- List -------------------------------------- */

export function PortalOnlineExamsPage() {
  const t = useTranslations("onlineExams.portal");
  return (
    <PortalSection
      title={t("title")}
      description={t("description")}
      feature={PORTAL_FEATURE}
      module={PORTAL_MODULE}
    >
      {(studentId) => <ExamList studentId={studentId} />}
    </PortalSection>
  );
}

function ExamList({ studentId }: { studentId: number }) {
  const t = useTranslations("onlineExams.portal");
  const [page, setPage] = useState(1);
  const query = usePortalOnlineExams(studentId, { page, size: PAGE_SIZE });
  if (query.isPending) return <SectionSkeleton />;
  if (query.isError)
    return <PortalErrorState error={query.error} onRetry={() => void query.refetch()} />;
  if (query.data.items.length === 0)
    return <EmptyState icon={MonitorCheck} title={t("empty")} description={t("empty_hint")} />;
  return (
    <div className="space-y-3">
      <ul className="space-y-3">
        {query.data.items.map((exam) => (
          <li key={exam.id}>
            <ExamCard exam={exam} />
          </li>
        ))}
      </ul>
      <SimplePager page={page} size={PAGE_SIZE} total={query.data.total} onPageChange={setPage} />
    </div>
  );
}

function ExamCard({ exam }: { exam: PortalExam }) {
  const t = useTranslations("onlineExams.portal");
  return (
    <Card className="gap-2 py-4">
      <CardContent className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="min-w-0 space-y-1">
          <Link
            href={`/portal/online-exams/${exam.id}`}
            className="flex items-center gap-1 font-medium hover:underline"
          >
            {exam.title}
            <ChevronRight className="size-4 rtl:rotate-180" aria-hidden />
          </Link>
          <p className="text-xs text-muted-foreground">
            <DateText value={exam.starts_at} withTime /> –{" "}
            <DateText value={exam.ends_at} withTime />
          </p>
          <p className="text-sm text-muted-foreground">
            {t("summary_line", {
              minutes: exam.duration_minutes,
              questions: exam.question_count,
              marks: exam.total_marks,
            })}
            {" · "}
            {t("attempts_line", { used: exam.attempts_used, allowed: exam.attempts_allowed })}
          </p>
          {exam.result ? (
            <p className="text-sm tabular-nums">
              {exam.result.percentage === null
                ? t("result_pending")
                : t("result_line", {
                    score: exam.result.score ?? "—",
                    max: exam.result.max_score,
                    percentage: exam.result.percentage,
                  })}
              {exam.result.rank !== null
                ? ` · ${t("rank_value", { rank: exam.result.rank })}`
                : null}
            </p>
          ) : null}
        </div>
        <div className="flex shrink-0 items-center gap-2">
          {exam.result ? (
            <ResultStatusBadge status={exam.result.status} />
          ) : (
            <PortalStateBadge state={exam.state} />
          )}
          <Button
            asChild
            size="sm"
            variant={exam.can_start || exam.active_attempt_id ? "default" : "outline"}
          >
            <Link href={`/portal/online-exams/${exam.id}`}>
              {exam.active_attempt_id ? t("resume") : exam.can_start ? t("open") : t("details")}
            </Link>
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}

/* -------------------------------------- Detail ------------------------------------- */

export function PortalOnlineExamPage({ examId }: { examId: number }) {
  const t = useTranslations("onlineExams.portal");
  return (
    <PortalSection
      title={t("title")}
      feature={PORTAL_FEATURE}
      module={PORTAL_MODULE}
      actions={
        <Button asChild variant="outline" size="sm">
          <Link href="/portal/online-exams">
            <ArrowLeft className="rtl:rotate-180" aria-hidden />
            {t("back")}
          </Link>
        </Button>
      }
    >
      {(studentId) => <ExamDetail studentId={studentId} examId={examId} />}
    </PortalSection>
  );
}

function ExamDetail({ studentId, examId }: { studentId: number; examId: number }) {
  const t = useTranslations("onlineExams.portal");
  const tErrors = useTranslations("errors");
  const me = useMe();
  const router = useRouter();
  const query = usePortalOnlineExam(studentId, examId);
  const { start } = useAttemptMutations(studentId, examId);
  const isStudent = me.user_type === "student";

  if (query.isPending) return <SectionSkeleton />;
  if (query.isError)
    return <PortalErrorState error={query.error} onRetry={() => void query.refetch()} />;
  const exam = query.data;

  const begin = () =>
    start.mutate(undefined, {
      onSuccess: (paper) =>
        router.push(`/portal/online-exams/${exam.id}/attempts/${paper.attempt_id}`),
      onError: (error) => toast.error(isApiError(error) ? error.message : tErrors("generic")),
    });

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-2">
          <CardTitle className="text-xl">{exam.title}</CardTitle>
          <PortalStateBadge state={exam.state} />
        </CardHeader>
        <CardContent className="space-y-4">
          <dl className="grid gap-3 text-sm sm:grid-cols-2">
            <div>
              <dt className="text-muted-foreground">{t("window")}</dt>
              <dd>
                <DateText value={exam.starts_at} withTime /> –{" "}
                <DateText value={exam.ends_at} withTime />
              </dd>
            </div>
            <div>
              <dt className="text-muted-foreground">{t("duration")}</dt>
              <dd className="flex items-center gap-1">
                <Clock className="size-4" aria-hidden />
                {t("minutes", { count: exam.duration_minutes })}
              </dd>
            </div>
            <div>
              <dt className="text-muted-foreground">{t("questions_marks")}</dt>
              <dd>
                {t("questions_marks_value", {
                  questions: exam.question_count,
                  marks: exam.total_marks,
                  pass: exam.passing_percent,
                })}
              </dd>
            </div>
            <div>
              <dt className="text-muted-foreground">{t("attempts")}</dt>
              <dd>
                {t("attempts_line", { used: exam.attempts_used, allowed: exam.attempts_allowed })}
              </dd>
            </div>
          </dl>
          {exam.negative_marking ? (
            <p className="rounded-md bg-amber-500/10 p-2 text-sm">{t("negative_marking_notice")}</p>
          ) : null}
          {exam.instructions_html ? <SanitizedHtml html={exam.instructions_html} /> : null}
          <div className="flex flex-wrap gap-2">
            {isStudent && exam.active_attempt_id ? (
              <Button asChild>
                <Link href={`/portal/online-exams/${exam.id}/attempts/${exam.active_attempt_id}`}>
                  <Play aria-hidden />
                  {t("resume")}
                </Link>
              </Button>
            ) : null}
            {isStudent && exam.can_start ? (
              <Button onClick={begin} disabled={start.isPending}>
                {start.isPending ? (
                  <Loader2 className="animate-spin" aria-hidden />
                ) : (
                  <Play aria-hidden />
                )}
                {exam.attempts_used > 0 ? t("start_again") : t("start")}
              </Button>
            ) : null}
            {exam.results_published ? (
              <Button asChild variant="outline">
                <Link href={`/portal/online-exams/${exam.id}/result`}>
                  <Trophy aria-hidden />
                  {t("view_result")}
                </Link>
              </Button>
            ) : null}
          </div>
          {!isStudent && (exam.can_start || exam.active_attempt_id) ? (
            <p className="text-sm text-muted-foreground">{t("parent_cannot_take")}</p>
          ) : null}
          {isStudent && exam.can_start ? (
            <p className="text-xs text-muted-foreground">{t("start_hint")}</p>
          ) : null}
        </CardContent>
      </Card>
      {exam.attempts.length > 0 ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">{t("my_attempts")}</CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="divide-y text-sm">
              {exam.attempts.map((a) => (
                <li key={a.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                  <span>{t("attempt_n", { n: a.attempt_no })}</span>
                  <span className="text-muted-foreground">
                    <DateText value={a.started_at} withTime />
                  </span>
                  <span>
                    {a.status === "in_progress"
                      ? t("in_progress")
                      : a.auto_submitted
                        ? t("auto_submitted")
                        : t("submitted")}
                  </span>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}

/* -------------------------------------- Result ------------------------------------- */

export function PortalOnlineResultPage({ examId }: { examId: number }) {
  const t = useTranslations("onlineExams.portal");
  return (
    <PortalSection
      title={t("result_title")}
      feature={PORTAL_FEATURE}
      module={PORTAL_MODULE}
      actions={
        <Button asChild variant="outline" size="sm">
          <Link href={`/portal/online-exams/${examId}`}>
            <ArrowLeft className="rtl:rotate-180" aria-hidden />
            {t("back")}
          </Link>
        </Button>
      }
    >
      {(studentId) => <ResultView studentId={studentId} examId={examId} />}
    </PortalSection>
  );
}

function ResultView({ studentId, examId }: { studentId: number; examId: number }) {
  const t = useTranslations("onlineExams.portal");
  const query = usePortalOnlineResult(studentId, examId);
  if (query.isPending) return <SectionSkeleton />;
  if (query.isError) {
    if (isApiError(query.error) && query.error.code === "results_not_published")
      return <EmptyState icon={Trophy} title={t("result_not_published")} />;
    return <PortalErrorState error={query.error} onRetry={() => void query.refetch()} />;
  }
  const { result } = query.data;
  return (
    <div className="space-y-4">
      <Card>
        <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-2">
          <CardTitle className="text-xl">{query.data.title}</CardTitle>
          <ResultStatusBadge status={result.status} />
        </CardHeader>
        <CardContent>
          <dl className="grid gap-3 text-sm sm:grid-cols-4">
            <div>
              <dt className="text-muted-foreground">{t("score")}</dt>
              <dd className="text-lg font-semibold tabular-nums">
                {result.score ?? "—"} / {result.max_score}
              </dd>
            </div>
            <div>
              <dt className="text-muted-foreground">{t("percentage")}</dt>
              <dd className="text-lg font-semibold tabular-nums">
                {result.percentage === null ? "—" : `${result.percentage}%`}
              </dd>
            </div>
            <div>
              <dt className="text-muted-foreground">{t("passing")}</dt>
              <dd className="text-lg font-semibold tabular-nums">{query.data.passing_percent}%</dd>
            </div>
            <div>
              <dt className="text-muted-foreground">{t("rank")}</dt>
              <dd className="text-lg font-semibold tabular-nums">{result.rank ?? "—"}</dd>
            </div>
          </dl>
        </CardContent>
      </Card>
      {query.data.items.length === 0 ? (
        <EmptyState title={t("no_review")} />
      ) : (
        <section className="space-y-3" aria-label={t("review")}>
          <h2 className="text-lg font-semibold">{t("review")}</h2>
          {query.data.items.map((item) => (
            <ReviewCard key={item.item_id} item={item} />
          ))}
        </section>
      )}
    </div>
  );
}
