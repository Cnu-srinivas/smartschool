"use client";

import { Download } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { toast } from "sonner";

import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { AsyncCombobox, DatePicker } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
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
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import type { StaffOption } from "@/features/academics/schemas";
import { ClassSectionFilter } from "@/features/homework/components/shared";
import { isApiError } from "@/lib/api-client";
import { usePermission } from "@/lib/permissions";

import { lessonPlanApi, useSyllabusReport, useTeacherReport } from "../api";
import { PercentBar, ScopeFilters } from "./shared";

function useCsv() {
  const tErrors = useTranslations("errors");
  return (promise: Promise<void>) =>
    void promise.catch((error: unknown) =>
      toast.error(isApiError(error) ? error.message : tErrors("generic")),
    );
}

function SyllabusTab() {
  const t = useTranslations("lessonPlan");
  const csv = useCsv();
  const [classSectionId, setClassSectionId] = useState<number | undefined>();
  const query = useSyllabusReport(classSectionId ?? null);
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <ClassSectionFilter
          label={t("class_section")}
          allLabel={t("choose_class")}
          value={classSectionId}
          onChange={setClassSectionId}
        />
        {classSectionId ? (
          <div className="ms-auto flex gap-2">
            <Button
              variant="outline"
              onClick={() => csv(lessonPlanApi.syllabusReportCsv(classSectionId, "subjects"))}
            >
              <Download aria-hidden />
              {t("export_csv")}
            </Button>
            <Button
              variant="outline"
              onClick={() => csv(lessonPlanApi.syllabusReportCsv(classSectionId, "topics"))}
            >
              <Download aria-hidden />
              {t("export_topics_csv")}
            </Button>
          </div>
        ) : null}
      </div>
      {!classSectionId ? (
        <EmptyState title={t("choose_class")} description={t("choose_class_hint")} />
      ) : query.isPending ? (
        <Skeleton className="h-48 w-full" />
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : query.data.rows.length === 0 ? (
        <EmptyState title={t("no_lessons")} description={t("no_lessons_hint")} />
      ) : (
        <div className="overflow-x-auto rounded-md border">
          <Table aria-label={t("syllabus_report")}>
            <TableHeader>
              <TableRow>
                <TableHead>{t("subject")}</TableHead>
                <TableHead className="text-end">{t("lessons")}</TableHead>
                <TableHead className="text-end">{t("topics")}</TableHead>
                <TableHead className="text-end">{t("completed")}</TableHead>
                <TableHead className="min-w-48">{t("completion")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {query.data.rows.map((row) => (
                <TableRow key={row.subject_id}>
                  <TableCell className="font-medium">{row.subject_name}</TableCell>
                  <TableCell className="text-end tabular-nums">{row.lessons}</TableCell>
                  <TableCell className="text-end tabular-nums">{row.topics}</TableCell>
                  <TableCell className="text-end tabular-nums">{row.completed}</TableCell>
                  <TableCell>
                    <PercentBar
                      value={row.percentage}
                      label={t("completion_of", { name: row.subject_name })}
                    />
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </div>
  );
}

function TeacherTab() {
  const t = useTranslations("lessonPlan");
  const csv = useCsv();
  const [scope, setScope] = useState<{ classSectionId?: number; subjectId?: number }>({});
  const [staffId, setStaffId] = useState<number | null>(null);
  const [dateFrom, setDateFrom] = useState<string | null>(null);
  const [dateTo, setDateTo] = useState<string | null>(null);
  const params = {
    class_section_id: scope.classSectionId,
    subject_id: scope.subjectId,
    staff_id: staffId ?? undefined,
    date_from: dateFrom ?? undefined,
    date_to: dateTo ?? undefined,
  };
  const query = useTeacherReport(params);
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <ScopeFilters
          classSectionId={scope.classSectionId}
          subjectId={scope.subjectId}
          onChange={setScope}
        />
        <div className="w-full sm:w-56">
          <AsyncCombobox<StaffOption>
            endpoint="/lesson-plan/staff-options"
            toOption={(s) => ({ value: s.id, label: s.full_name, description: s.employee_id })}
            value={staffId}
            onChange={(v) => setStaffId(typeof v === "number" ? v : null)}
            placeholder={t("all_teachers")}
            aria-label={t("teacher")}
          />
        </div>
        <DatePicker
          className="w-full sm:w-44"
          value={dateFrom}
          onChange={setDateFrom}
          placeholder={t("date_from")}
        />
        <DatePicker
          className="w-full sm:w-44"
          value={dateTo}
          onChange={setDateTo}
          placeholder={t("date_to")}
        />
        <Button
          variant="outline"
          className="ms-auto"
          onClick={() => csv(lessonPlanApi.teacherReportCsv(params))}
        >
          <Download aria-hidden />
          {t("export_csv")}
        </Button>
      </div>
      {query.isPending ? (
        <Skeleton className="h-48 w-full" />
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : query.data.rows.length === 0 ? (
        <EmptyState title={t("no_plans")} description={t("teacher_report_empty")} />
      ) : (
        <div className="overflow-x-auto rounded-md border">
          <Table aria-label={t("teacher_report")}>
            <TableHeader>
              <TableRow>
                <TableHead>{t("teacher")}</TableHead>
                <TableHead>{t("class_section")}</TableHead>
                <TableHead>{t("subject")}</TableHead>
                <TableHead className="text-end">{t("plans")}</TableHead>
                <TableHead className="text-end">{t("topics_planned")}</TableHead>
                <TableHead className="text-end">{t("topics")}</TableHead>
                <TableHead className="text-end">{t("completed")}</TableHead>
                <TableHead className="min-w-40">{t("completion")}</TableHead>
                <TableHead>{t("last_plan")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {query.data.rows.map((row) => (
                <TableRow key={`${row.staff_id ?? 0}-${row.class_section_id}-${row.subject_id}`}>
                  <TableCell className="font-medium">{row.staff_name ?? t("unassigned")}</TableCell>
                  <TableCell>{row.class_section}</TableCell>
                  <TableCell>{row.subject_name}</TableCell>
                  <TableCell className="text-end tabular-nums">{row.plans}</TableCell>
                  <TableCell className="text-end tabular-nums">{row.topics_planned}</TableCell>
                  <TableCell className="text-end tabular-nums">{row.topics_total}</TableCell>
                  <TableCell className="text-end tabular-nums">{row.topics_completed}</TableCell>
                  <TableCell>
                    <PercentBar
                      value={row.percentage}
                      label={t("completion_of", { name: row.subject_name })}
                    />
                  </TableCell>
                  <TableCell>
                    {row.last_plan_date ? <DateText value={row.last_plan_date} /> : "—"}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </div>
  );
}

export function LessonPlanReportPage() {
  const t = useTranslations("lessonPlan");
  const canSyllabus = usePermission("syllabus_status_report", "view");
  const canTeacher = usePermission("teacher_syllabus_status_report", "view");
  return (
    <RequirePermission
      perm={["syllabus_status_report:view", "teacher_syllabus_status_report:view"]}
    >
      <PageHeader title={t("reports_title")} description={t("reports_description")} />
      <Tabs defaultValue={canSyllabus ? "syllabus" : "teacher"} className="space-y-4">
        <TabsList>
          {canSyllabus ? <TabsTrigger value="syllabus">{t("syllabus_report")}</TabsTrigger> : null}
          {canTeacher ? <TabsTrigger value="teacher">{t("teacher_report")}</TabsTrigger> : null}
        </TabsList>
        {canSyllabus ? (
          <TabsContent value="syllabus">
            <SyllabusTab />
          </TabsContent>
        ) : null}
        {canTeacher ? (
          <TabsContent value="teacher">
            <TeacherTab />
          </TabsContent>
        ) : null}
      </Tabs>
    </RequirePermission>
  );
}
