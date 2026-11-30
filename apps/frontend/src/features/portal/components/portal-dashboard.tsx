"use client";

import {
  Bell,
  CalendarCheck,
  CalendarClock,
  ChevronRight,
  ClipboardList,
  FileText,
  Trophy,
  Wallet,
} from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import type { ReactNode } from "react";

import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { Money } from "@/components/money";
import { PageHeader } from "@/components/page-header";
import { StatCard } from "@/components/stat-card";
import { StatusBadge } from "@/components/status-badge";
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { initials } from "@/components/layout/user-menu";
import { isPositive } from "@/features/fees/money";
import { useMe } from "@/lib/auth/auth-provider";
import { usePortalChild } from "@/lib/portal-child";

import { usePortalSummary } from "../api";
import type { PortalSummary } from "../schemas";
import { shortTime } from "../utils";
import { NoChildren, PortalErrorState } from "./portal-section";

function SectionCard({
  title,
  icon: Icon,
  href,
  linkLabel,
  children,
}: {
  title: string;
  icon: typeof Bell;
  href: string;
  linkLabel: string;
  children: ReactNode;
}) {
  return (
    <Card className="gap-3">
      <CardHeader className="flex flex-row items-center justify-between gap-2">
        <CardTitle className="flex items-center gap-2 text-base">
          <Icon className="size-4 text-muted-foreground" aria-hidden />
          {title}
        </CardTitle>
        <Button asChild variant="ghost" size="sm">
          <Link href={href}>
            {linkLabel}
            <ChevronRight className="rtl:rotate-180" aria-hidden />
          </Link>
        </Button>
      </CardHeader>
      <CardContent>{children}</CardContent>
    </Card>
  );
}

function StudentCard({ summary }: { summary: PortalSummary }) {
  const t = useTranslations("portal");
  const s = summary.student;
  return (
    <Card>
      <CardContent className="flex items-center gap-4">
        <Avatar className="size-14">
          {s.photo_url ? <AvatarImage src={s.photo_url} alt="" /> : null}
          <AvatarFallback>{initials(s.full_name)}</AvatarFallback>
        </Avatar>
        <div className="min-w-0 space-y-1">
          <p className="truncate text-lg font-semibold">{s.full_name}</p>
          <p className="text-sm text-muted-foreground">
            {s.class_section_label ?? t("no_class")}
            {s.roll_no ? ` · ${t("roll_no_value", { roll: s.roll_no })}` : null}
          </p>
          <p className="text-xs text-muted-foreground">
            {t("admission_no_value", { no: s.admission_no })}
            {summary.academic_year ? ` · ${summary.academic_year.name}` : null}
          </p>
        </div>
      </CardContent>
    </Card>
  );
}

function DashboardSkeleton() {
  const t = useTranslations("common");
  return (
    <div className="space-y-4" role="status" aria-label={t("loading")}>
      <Skeleton className="h-24 w-full" />
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {Array.from({ length: 4 }, (_, i) => (
          <Skeleton key={i} className="h-28" />
        ))}
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Skeleton className="h-48" />
        <Skeleton className="h-48" />
      </div>
    </div>
  );
}

function SummaryView({ summary }: { summary: PortalSummary }) {
  const t = useTranslations("portal");
  const { attendance, fees, upcoming_exams, latest_notices, latest_result } = summary;

  return (
    <div className="space-y-4">
      <StudentCard summary={summary} />

      <section aria-label={t("overview")} className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {attendance ? (
          <Link href="/portal/attendance" className="rounded-xl focus-visible:ring-2">
            <StatCard
              label={t("attendance_rate")}
              icon={CalendarCheck}
              value={attendance.percentage !== null ? `${attendance.percentage}%` : "—"}
              hint={t("attendance_hint", {
                present: attendance.present_days,
                working: attendance.working_days,
              })}
            />
          </Link>
        ) : null}
        {fees ? (
          <Link href="/portal/fees" className="rounded-xl focus-visible:ring-2">
            <StatCard
              label={t("fee_balance")}
              icon={Wallet}
              value={<Money value={fees.total_balance} />}
              hint={
                isPositive(fees.overdue_amount) ? (
                  <span className="text-destructive">
                    {t("overdue_amount")}: <Money value={fees.overdue_amount} />
                  </span>
                ) : fees.next_due_date ? (
                  <>
                    {t("next_due")}: <DateText value={fees.next_due_date} />
                  </>
                ) : (
                  t("nothing_due")
                )
              }
            />
          </Link>
        ) : null}
        <Link href="/portal/notifications" className="rounded-xl focus-visible:ring-2">
          <StatCard
            label={t("nav.notifications")}
            icon={Bell}
            value={summary.unread_notifications}
            hint={t("unread_hint")}
          />
        </Link>
        {summary.pending_leave_requests !== null ? (
          <Link href="/portal/leave" className="rounded-xl focus-visible:ring-2">
            <StatCard
              label={t("pending_leaves")}
              icon={FileText}
              value={summary.pending_leave_requests}
              hint={t("pending_leaves_hint")}
            />
          </Link>
        ) : null}
      </section>

      <div className="grid gap-4 lg:grid-cols-2">
        {upcoming_exams ? (
          <SectionCard
            title={t("upcoming_exams")}
            icon={CalendarClock}
            href="/portal/exams?tab=schedule"
            linkLabel={t("view_all")}
          >
            {upcoming_exams.length === 0 ? (
              <p className="text-sm text-muted-foreground">{t("no_upcoming_exams")}</p>
            ) : (
              <ul className="divide-y">
                {upcoming_exams.map((exam) => (
                  <li
                    key={`${exam.exam_id}-${exam.exam_date}-${exam.subject_name}`}
                    className="flex items-center justify-between gap-3 py-2 text-sm"
                  >
                    <div className="min-w-0">
                      <p className="truncate font-medium">{exam.subject_name ?? exam.exam_name}</p>
                      <p className="truncate text-xs text-muted-foreground">{exam.exam_name}</p>
                    </div>
                    <div className="shrink-0 text-end text-xs text-muted-foreground">
                      <DateText value={exam.exam_date} />
                      {exam.start_time ? <div dir="ltr">{shortTime(exam.start_time)}</div> : null}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </SectionCard>
        ) : null}

        {latest_notices ? (
          <SectionCard
            title={t("latest_notices")}
            icon={ClipboardList}
            href="/portal/notices"
            linkLabel={t("view_all")}
          >
            {latest_notices.length === 0 ? (
              <p className="text-sm text-muted-foreground">{t("no_notices")}</p>
            ) : (
              <ul className="divide-y">
                {latest_notices.map((notice) => (
                  <li key={notice.id}>
                    <Link
                      href={`/portal/notices/${notice.id}`}
                      className="flex items-center justify-between gap-3 py-2 text-sm hover:underline"
                    >
                      <span className="min-w-0 truncate font-medium">{notice.title}</span>
                      <span className="flex shrink-0 items-center gap-2 text-xs text-muted-foreground">
                        {notice.is_read === false ? (
                          <Badge variant="secondary">{t("new")}</Badge>
                        ) : null}
                        <DateText value={notice.publish_date} />
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </SectionCard>
        ) : null}

        {upcoming_exams ? (
          <SectionCard
            title={t("latest_result")}
            icon={Trophy}
            href="/portal/exams"
            linkLabel={t("view_all")}
          >
            {latest_result ? (
              <Link
                href={`/portal/exams/${latest_result.exam_id}`}
                className="flex items-center justify-between gap-3 text-sm hover:underline"
              >
                <span className="min-w-0">
                  <span className="block truncate font-medium">{latest_result.exam_name}</span>
                  <span className="text-xs text-muted-foreground">
                    {latest_result.percentage !== null ? `${latest_result.percentage}%` : "—"}
                    {latest_result.grade ? ` · ${latest_result.grade}` : null}
                  </span>
                </span>
                <StatusBadge status={latest_result.status} />
              </Link>
            ) : (
              <p className="text-sm text-muted-foreground">{t("no_results")}</p>
            )}
          </SectionCard>
        ) : null}
      </div>
    </div>
  );
}

/** Portal home: summary of the student (or the parent's selected child). */
export function PortalDashboard() {
  const t = useTranslations("portal");
  const me = useMe();
  const { studentId } = usePortalChild();
  const query = usePortalSummary(studentId);

  return (
    <div className="space-y-4">
      <PageHeader
        title={t("welcome", { name: me.full_name })}
        description={t("dashboard_description")}
      />
      {studentId === null ? (
        me.user_type === "parent" ? (
          <NoChildren />
        ) : (
          <EmptyState title={t("no_student_record")} />
        )
      ) : query.isPending ? (
        <DashboardSkeleton />
      ) : query.isError ? (
        <PortalErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : (
        <SummaryView summary={query.data} />
      )}
    </div>
  );
}
