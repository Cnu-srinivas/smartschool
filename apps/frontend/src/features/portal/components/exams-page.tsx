"use client";

import { ArrowLeft, ChevronRight, ClipboardList, Download, IdCard, Loader2 } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Table,
  TableBody,
  TableCell,
  TableFooter,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

import {
  portalApi,
  usePortalAdmitCards,
  usePortalExamResult,
  usePortalExamSchedule,
  usePortalExams,
} from "../api";
import type { ExamScheduleRow, PortalExamResult, PortalExamSummary } from "../schemas";
import { shortTime } from "../utils";
import { useDownloadToast } from "./profile-page";
import { PortalErrorState, PortalSection, SectionSkeleton } from "./portal-section";

const TABS = ["results", "schedule", "admit_cards"] as const;
type Tab = (typeof TABS)[number];

/** A button that runs an async download and shows a spinner meanwhile. */
function DownloadButton({
  label,
  onDownload,
  icon: Icon = Download,
  variant = "outline",
}: {
  label: string;
  onDownload: () => Promise<void>;
  icon?: typeof Download;
  variant?: "outline" | "default";
}) {
  const [busy, setBusy] = useState(false);
  const run = useDownloadToast();
  return (
    <Button
      variant={variant}
      size="sm"
      disabled={busy}
      onClick={() => {
        setBusy(true);
        void run(onDownload()).finally(() => setBusy(false));
      }}
    >
      {busy ? <Loader2 className="animate-spin" aria-hidden /> : <Icon aria-hidden />}
      {label}
    </Button>
  );
}

function scoreLine(exam: Pick<PortalExamSummary, "exam_type" | "percentage" | "grade" | "gpa">) {
  const parts: string[] = [];
  if (exam.exam_type === "gpa" && exam.gpa !== null) parts.push(`GPA ${exam.gpa}`);
  else if (exam.exam_type !== "grade_only" && exam.percentage !== null)
    parts.push(`${exam.percentage}%`);
  if (exam.grade) parts.push(exam.grade);
  return parts.join(" · ") || "—";
}

function ResultsTab({ studentId }: { studentId: number }) {
  const t = useTranslations("portal.exams");
  const query = usePortalExams(studentId);
  if (query.isPending) return <SectionSkeleton />;
  if (query.isError)
    return <PortalErrorState error={query.error} onRetry={() => void query.refetch()} />;
  if (query.data.length === 0)
    return (
      <EmptyState icon={ClipboardList} title={t("no_results")} description={t("no_results_hint")} />
    );
  return (
    <ul className="space-y-3">
      {query.data.map((exam) => (
        <li key={exam.exam_id}>
          <Card className="gap-2 py-4">
            <CardContent className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div className="min-w-0 space-y-1">
                <Link
                  href={`/portal/exams/${exam.exam_id}`}
                  className="flex items-center gap-1 font-medium hover:underline"
                >
                  {exam.exam_name}
                  <ChevronRight className="size-4 rtl:rotate-180" aria-hidden />
                </Link>
                <p className="text-xs text-muted-foreground">
                  {exam.exam_group_name}
                  {exam.published_at ? (
                    <>
                      {" · "}
                      {t("published_on")} <DateText value={exam.published_at} />
                    </>
                  ) : null}
                </p>
                <p className="text-sm tabular-nums">
                  {scoreLine(exam)}
                  {exam.rank !== null ? ` · ${t("rank_value", { rank: exam.rank })}` : null}
                </p>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                <StatusBadge status={exam.status} />
                <DownloadButton
                  label={t("marksheet")}
                  onDownload={() => portalApi.downloadMarksheet(studentId, exam.exam_id)}
                />
              </div>
            </CardContent>
          </Card>
        </li>
      ))}
    </ul>
  );
}

function groupSchedule(rows: ExamScheduleRow[]) {
  const groups = new Map<number, { name: string; group: string; rows: ExamScheduleRow[] }>();
  for (const row of rows) {
    const entry = groups.get(row.exam_id) ?? {
      name: row.exam_name,
      group: row.exam_group_name,
      rows: [],
    };
    entry.rows.push(row);
    groups.set(row.exam_id, entry);
  }
  for (const entry of groups.values()) {
    entry.rows.sort((a, b) =>
      `${a.exam_date ?? "9999"}${a.start_time ?? ""}`.localeCompare(
        `${b.exam_date ?? "9999"}${b.start_time ?? ""}`,
      ),
    );
  }
  return [...groups.entries()];
}

function ScheduleTab({ studentId }: { studentId: number }) {
  const t = useTranslations("portal.exams");
  const query = usePortalExamSchedule(studentId);
  if (query.isPending) return <SectionSkeleton />;
  if (query.isError)
    return <PortalErrorState error={query.error} onRetry={() => void query.refetch()} />;
  if (query.data.length === 0) return <EmptyState title={t("no_schedule")} />;
  return (
    <div className="space-y-4">
      {groupSchedule(query.data).map(([examId, exam]) => (
        <Card key={examId} className="gap-2">
          <CardHeader>
            <CardTitle className="text-base">{exam.name}</CardTitle>
            <p className="text-xs text-muted-foreground">{exam.group}</p>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            <Table aria-label={exam.name}>
              <TableHeader>
                <TableRow>
                  <TableHead>{t("date")}</TableHead>
                  <TableHead>{t("time")}</TableHead>
                  <TableHead>{t("subject")}</TableHead>
                  <TableHead>{t("room")}</TableHead>
                  <TableHead className="text-end">{t("max_marks")}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {exam.rows.map((row) => (
                  <TableRow key={row.id}>
                    <TableCell>
                      {row.exam_date ? <DateText value={row.exam_date} /> : "—"}
                    </TableCell>
                    <TableCell dir="ltr" className="text-start">
                      {row.start_time ? shortTime(row.start_time) : "—"}
                      {row.duration_minutes ? (
                        <span className="text-xs text-muted-foreground">
                          {" "}
                          ({t("minutes", { count: row.duration_minutes })})
                        </span>
                      ) : null}
                    </TableCell>
                    <TableCell>{row.subject_name ?? "—"}</TableCell>
                    <TableCell>{row.room ?? "—"}</TableCell>
                    <TableCell className="text-end tabular-nums">{row.max_marks}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      ))}
    </div>
  );
}

function AdmitCardsTab({ studentId }: { studentId: number }) {
  const t = useTranslations("portal.exams");
  const query = usePortalAdmitCards(studentId);
  if (query.isPending) return <SectionSkeleton />;
  if (query.isError)
    return <PortalErrorState error={query.error} onRetry={() => void query.refetch()} />;
  if (query.data.length === 0)
    return (
      <EmptyState
        icon={IdCard}
        title={t("no_admit_cards")}
        description={t("no_admit_cards_hint")}
      />
    );
  return (
    <ul className="space-y-3">
      {query.data.map((card) => (
        <li key={card.exam_id}>
          <Card className="py-4">
            <CardContent className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div className="min-w-0 space-y-1">
                <p className="font-medium">{card.exam_name}</p>
                <p className="text-xs text-muted-foreground">
                  {card.exam_group_name} · {t("papers", { count: card.papers })}
                  {card.first_date ? (
                    <>
                      {" · "}
                      <DateText value={card.first_date} />
                      {card.last_date && card.last_date !== card.first_date ? (
                        <>
                          {" – "}
                          <DateText value={card.last_date} />
                        </>
                      ) : null}
                    </>
                  ) : null}
                </p>
              </div>
              <DownloadButton
                label={t("admit_card")}
                icon={IdCard}
                onDownload={() => portalApi.downloadAdmitCard(studentId, card.exam_id)}
              />
            </CardContent>
          </Card>
        </li>
      ))}
    </ul>
  );
}

function ExamTabs({ studentId }: { studentId: number }) {
  const t = useTranslations("portal.exams");
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const raw = params.get("tab");
  const tab: Tab = TABS.includes(raw as Tab) ? (raw as Tab) : "results";

  return (
    <Tabs
      value={tab}
      onValueChange={(value) => router.replace(`${pathname}?tab=${value}`, { scroll: false })}
    >
      <TabsList className="w-full sm:w-fit">
        <TabsTrigger value="results">{t("tab_results")}</TabsTrigger>
        <TabsTrigger value="schedule">{t("tab_schedule")}</TabsTrigger>
        <TabsTrigger value="admit_cards">{t("tab_admit_cards")}</TabsTrigger>
      </TabsList>
      <TabsContent value="results">
        <ResultsTab studentId={studentId} />
      </TabsContent>
      <TabsContent value="schedule">
        <ScheduleTab studentId={studentId} />
      </TabsContent>
      <TabsContent value="admit_cards">
        <AdmitCardsTab studentId={studentId} />
      </TabsContent>
    </Tabs>
  );
}

export function PortalExamsPage() {
  const t = useTranslations("portal");
  return (
    <PortalSection title={t("nav.exams")} feature="examinations" module="examination">
      {(studentId) => (
        <Suspense fallback={<SectionSkeleton />}>
          <ExamTabs studentId={studentId} />
        </Suspense>
      )}
    </PortalSection>
  );
}

/* ------------------------------------ Result detail ------------------------------ */

function ResultDetail({ result, studentId }: { result: PortalExamResult; studentId: number }) {
  const t = useTranslations("portal.exams");
  const { exam } = result;
  const gradeOnly = exam.exam_type === "grade_only";
  return (
    <div className="space-y-4">
      <Card>
        <CardContent className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="space-y-1">
            <p className="text-lg font-semibold">{exam.exam_name}</p>
            <p className="text-sm text-muted-foreground">{exam.exam_group_name}</p>
            <p className="text-sm tabular-nums">
              {scoreLine(exam)}
              {exam.rank !== null ? ` · ${t("rank_value", { rank: exam.rank })}` : null}
              {result.division ? ` · ${result.division}` : null}
            </p>
          </div>
          <div className="flex items-center gap-2">
            <StatusBadge status={exam.status} />
            <DownloadButton
              variant="default"
              label={t("marksheet")}
              onDownload={() => portalApi.downloadMarksheet(studentId, exam.exam_id)}
            />
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="overflow-x-auto">
          <Table aria-label={t("subjects")}>
            <TableHeader>
              <TableRow>
                <TableHead>{t("subject")}</TableHead>
                {gradeOnly ? null : <TableHead className="text-end">{t("marks")}</TableHead>}
                <TableHead className="text-end">{t("grade")}</TableHead>
                <TableHead className="text-end">{t("result")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {result.subjects.map((s) => (
                <TableRow key={s.exam_subject_id}>
                  <TableCell className="font-medium">{s.name}</TableCell>
                  {gradeOnly ? null : (
                    <TableCell className="text-end tabular-nums">
                      {s.status === "present" ? (s.marks ?? "—") : t(`mark_status.${s.status}`)}
                      <span className="text-muted-foreground"> / {s.max_marks}</span>
                    </TableCell>
                  )}
                  <TableCell className="text-end">{s.grade ?? "—"}</TableCell>
                  <TableCell className="text-end">
                    {s.passed === null ? "—" : <StatusBadge status={s.passed ? "pass" : "fail"} />}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
            {gradeOnly ? null : (
              <TableFooter>
                <TableRow>
                  <TableCell>{t("total")}</TableCell>
                  <TableCell className="text-end tabular-nums">
                    {result.total_obtained}
                    <span className="text-muted-foreground"> / {result.total_max}</span>
                  </TableCell>
                  <TableCell className="text-end">{exam.grade ?? "—"}</TableCell>
                  <TableCell />
                </TableRow>
              </TableFooter>
            )}
          </Table>
        </CardContent>
      </Card>

      {result.teacher_remark ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">{t("teacher_remark")}</CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-sm whitespace-pre-line">{result.teacher_remark}</p>
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}

function ResultContent({ studentId, examId }: { studentId: number; examId: number }) {
  const query = usePortalExamResult(studentId, examId);
  if (query.isPending) return <SectionSkeleton />;
  if (query.isError)
    return <PortalErrorState error={query.error} onRetry={() => void query.refetch()} />;
  return <ResultDetail result={query.data} studentId={studentId} />;
}

export function PortalExamResultPage({ examId }: { examId: number }) {
  const t = useTranslations("portal");
  return (
    <PortalSection
      title={t("exams.result_title")}
      feature="examinations"
      module="examination"
      actions={
        <Button asChild variant="ghost">
          <Link href="/portal/exams">
            <ArrowLeft className="rtl:rotate-180" aria-hidden />
            {t("exams.back")}
          </Link>
        </Button>
      }
    >
      {(studentId) => <ResultContent studentId={studentId} examId={examId} />}
    </PortalSection>
  );
}
