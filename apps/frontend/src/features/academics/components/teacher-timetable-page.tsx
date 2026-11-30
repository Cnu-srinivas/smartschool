"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";

import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useMe } from "@/lib/auth/auth-provider";

import { useTeacherTimetable } from "../api";
import { StaffPicker } from "./pickers";
import { WeekGrid } from "./week-grid";

export function TeacherTimetablePage() {
  const t = useTranslations("academics");
  // My own timetable comes from /auth/me's staff_id (no extra /staff/me round trip).
  const myStaffId = useMe().staff_id;
  const [picked, setPicked] = useState<number | null>(null);
  const staffId = picked ?? myStaffId;
  const query = useTeacherTimetable(staffId);
  const notLinked = staffId === null;

  let body;
  if (notLinked)
    body = <EmptyState title={t("not_linked_to_staff")} description={t("pick_teacher_hint")} />;
  else if (query.isPending) body = <Skeleton className="h-64 w-full" />;
  else if (query.isError)
    body = <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  else
    body = (
      <>
        {query.data.staff ? (
          <p className="mb-3 text-sm text-muted-foreground">
            {query.data.staff.full_name} ({query.data.staff.employee_id})
          </p>
        ) : null}
        <WeekGrid entries={query.data.entries} mode="teacher" />
      </>
    );

  return (
    <RequirePermission perm="teacher_timetable:view">
      <PageHeader title={t("teacher_timetable")} description={t("teacher_timetable_description")} />
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <div className="w-full sm:w-72">
          <StaffPicker value={picked} onChange={(v) => setPicked(v ?? null)} />
        </div>
        <Button
          variant="outline"
          onClick={() => setPicked(null)}
          disabled={picked === null || myStaffId === null}
        >
          {t("my_timetable")}
        </Button>
      </div>
      {body}
    </RequirePermission>
  );
}
