"use client";

import { Trash2, UserPlus } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { toast } from "sonner";

import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { usePermission } from "@/lib/permissions";

import { useExamStudents, useStudentMutations } from "../api";
import type { Exam, ExamStudent } from "../schemas";

export function ExamStudentsPanel({
  exam,
  classSectionId,
}: {
  exam: Exam;
  classSectionId: number | null;
}) {
  const t = useTranslations("exams");
  const tCommon = useTranslations("common");
  const students = useExamStudents(exam.id, classSectionId);
  const { assign, update, remove } = useStudentMutations(exam.id);
  const canEdit = usePermission("exam_student", "edit") && !exam.is_published;
  const [edits, setEdits] = useState<
    Record<number, { exam_roll_no: string; teacher_remark: string }>
  >({});

  if (classSectionId === null) return <EmptyState title={t("pick_class_section")} />;
  if (students.isPending) return <Skeleton className="h-32 w-full" />;
  if (students.error)
    return <ErrorState error={students.error} onRetry={() => void students.refetch()} />;

  const value = (s: ExamStudent) =>
    edits[s.id] ?? { exam_roll_no: s.exam_roll_no ?? "", teacher_remark: s.teacher_remark ?? "" };
  const setValue = (
    s: ExamStudent,
    patch: Partial<{ exam_roll_no: string; teacher_remark: string }>,
  ) => setEdits((e) => ({ ...e, [s.id]: { ...value(s), ...patch } }));
  const saveRow = (s: ExamStudent) => {
    const v = value(s);
    update.mutate(
      {
        id: s.id,
        body: {
          exam_roll_no: v.exam_roll_no.trim() || null,
          teacher_remark: v.teacher_remark.trim() || null,
        },
      },
      {
        onSuccess: () => {
          toast.success(t("student_saved"));
          setEdits(({ [s.id]: _, ...rest }) => rest);
        },
      },
    );
  };

  return (
    <div className="flex flex-col gap-3 pt-2">
      {canEdit ? (
        <div className="flex items-center gap-3">
          <Button
            size="sm"
            disabled={assign.isPending}
            onClick={() =>
              assign.mutate(classSectionId, {
                onSuccess: (r) => toast.success(t("assigned", { added: r.added, total: r.total })),
              })
            }
          >
            <UserPlus data-icon="inline-start" aria-hidden />
            {t("assign_all")}
          </Button>
          <span className="text-xs text-muted-foreground">{t("assign_hint")}</span>
        </div>
      ) : null}
      {students.data.length === 0 ? (
        <EmptyState title={t("no_exam_students")} />
      ) : (
        <div className="overflow-x-auto rounded-lg border">
          <Table aria-label={t("tab_students")}>
            <TableHeader>
              <TableRow>
                <TableHead>{t("roll_no")}</TableHead>
                <TableHead>{t("student")}</TableHead>
                <TableHead>{t("exam_roll_no")}</TableHead>
                <TableHead>{t("teacher_remark")}</TableHead>
                <TableHead className="w-32" />
              </TableRow>
            </TableHeader>
            <TableBody>
              {students.data.map((s) => (
                <TableRow key={s.id}>
                  <TableCell>{s.roll_no ?? "-"}</TableCell>
                  <TableCell>
                    <div className="font-medium">{s.full_name}</div>
                    <div className="text-xs text-muted-foreground">{s.admission_no}</div>
                  </TableCell>
                  <TableCell>
                    <Input
                      className="w-24"
                      maxLength={20}
                      disabled={!canEdit}
                      aria-label={t("exam_roll_no")}
                      value={value(s).exam_roll_no}
                      onChange={(e) => setValue(s, { exam_roll_no: e.target.value })}
                    />
                  </TableCell>
                  <TableCell>
                    <Input
                      maxLength={2000}
                      disabled={!canEdit}
                      aria-label={t("teacher_remark")}
                      value={value(s).teacher_remark}
                      onChange={(e) => setValue(s, { teacher_remark: e.target.value })}
                    />
                  </TableCell>
                  <TableCell>
                    {canEdit ? (
                      <div className="flex justify-end gap-1">
                        {edits[s.id] ? (
                          <Button size="sm" disabled={update.isPending} onClick={() => saveRow(s)}>
                            {tCommon("save")}
                          </Button>
                        ) : null}
                        <Button
                          size="icon-sm"
                          variant="ghost"
                          aria-label={t("remove_student")}
                          onClick={() =>
                            remove.mutate(s.id, {
                              onSuccess: () => toast.success(t("student_removed")),
                            })
                          }
                        >
                          <Trash2 aria-hidden />
                        </Button>
                      </div>
                    ) : null}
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
