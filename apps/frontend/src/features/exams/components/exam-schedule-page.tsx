"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";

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

import { OptionSelect } from "@/features/attendance/components/option-select";

import { useExamClassSections, useExamSchedule } from "../api";

export function ExamSchedulePage() {
  const t = useTranslations("exams");
  const sections = useExamClassSections();
  const [cs, setCs] = useState<number | null>(null);
  const schedule = useExamSchedule({ class_section_id: cs ?? undefined }, cs !== null);

  return (
    <RequirePermission perm="exam_schedule:view">
      <PageHeader title={t("schedule_title")} description={t("schedule_description")} />
      <div className="mb-4">
        <OptionSelect
          label={t("class_section")}
          options={sections.data}
          value={cs}
          onChange={setCs}
        />
      </div>
      {cs === null ? (
        <EmptyState title={t("pick_class_section")} />
      ) : schedule.isPending ? (
        <Skeleton className="h-40 w-full" />
      ) : schedule.error ? (
        <ErrorState error={schedule.error} onRetry={() => void schedule.refetch()} />
      ) : schedule.data.length === 0 ? (
        <EmptyState title={t("no_papers")} />
      ) : (
        <div className="overflow-x-auto rounded-lg border">
          <Table aria-label={t("schedule_title")}>
            <TableHeader>
              <TableRow>
                <TableHead>{t("date")}</TableHead>
                <TableHead>{t("start_time")}</TableHead>
                <TableHead>{t("duration")}</TableHead>
                <TableHead>{t("exam")}</TableHead>
                <TableHead>{t("subject")}</TableHead>
                <TableHead>{t("room")}</TableHead>
                <TableHead className="text-end">{t("max_marks")}</TableHead>
                <TableHead className="text-end">{t("pass_marks")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {schedule.data.map((row) => (
                <TableRow key={row.id}>
                  <TableCell>{row.exam_date ?? "-"}</TableCell>
                  <TableCell>{row.start_time?.slice(0, 5) ?? "-"}</TableCell>
                  <TableCell>
                    {row.duration_minutes ? t("minutes", { count: row.duration_minutes }) : "-"}
                  </TableCell>
                  <TableCell>
                    {row.exam_group_name} · {row.exam_name}
                  </TableCell>
                  <TableCell>{row.subject_name}</TableCell>
                  <TableCell>{row.room ?? "-"}</TableCell>
                  <TableCell className="text-end">{row.max_marks}</TableCell>
                  <TableCell className="text-end">{row.pass_marks}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </RequirePermission>
  );
}
