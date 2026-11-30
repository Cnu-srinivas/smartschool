"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { Trash2, UserPlus } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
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

import { useAllClassSections } from "@/features/academics/api";
import { OptionSelect } from "@/features/attendance/components/option-select";

import { useExamMutations, useExamStudents } from "../api";
import type { ExamStudent, OnlineExam } from "../schemas";
import { ResultStatusBadge } from "./shared";

export function ExamStudentsPanel({ exam }: { exam: OnlineExam }) {
  const t = useTranslations("onlineExams");
  const tCommon = useTranslations("common");
  const table = useDataTableState();
  const [classSectionId, setClassSectionId] = useState<number | null>(null);
  const sections = useAllClassSections();
  const query = useExamStudents(exam.id, {
    ...table.params,
    class_section_id: classSectionId ?? undefined,
  });
  const { removeStudent } = useExamMutations(exam.id);
  const canEdit = usePermission("online_exam_student", "edit");
  const [assigning, setAssigning] = useState(false);
  const [removing, setRemoving] = useState<ExamStudent | null>(null);

  const columns = useMemo<ColumnDef<ExamStudent>[]>(
    () => [
      { accessorKey: "admission_no", header: t("admission_no"), enableSorting: true },
      {
        accessorKey: "student_name",
        header: t("student"),
        enableSorting: true,
        enableHiding: false,
      },
      { accessorKey: "class_section_label", header: t("class_section") },
      { accessorKey: "roll_no", header: t("roll_no"), enableSorting: true },
      { accessorKey: "attempts_used", header: t("attempts") },
      {
        accessorKey: "best_percentage",
        header: t("best_percentage"),
        cell: ({ row }) =>
          row.original.best_percentage === null ? "—" : `${row.original.best_percentage}%`,
      },
      {
        accessorKey: "status",
        header: t("status_label"),
        meta: { csv: (row) => t(`result_status.${row.status}`) },
        cell: ({ row }) => <ResultStatusBadge status={row.original.status} />,
      },
    ],
    [t],
  );

  return (
    <div className="space-y-3">
      {canEdit ? (
        <div className="flex justify-end">
          <Button disabled={exam.results_published} onClick={() => setAssigning(true)}>
            <UserPlus data-icon="inline-start" aria-hidden />
            {t("assign_students")}
          </Button>
        </div>
      ) : null}
      <DataTable
        label={t("tab_students")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName={`online-exam-${exam.id}-students`}
        toolbar={
          <OptionSelect
            label={t("class_section")}
            allowEmpty
            emptyLabel={t("all_class_sections")}
            options={sections.data?.map((s) => ({ id: s.id, label: s.label }))}
            value={classSectionId}
            onChange={(v) => {
              setClassSectionId(v);
              table.resetPage();
            }}
          />
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: t("unassign"),
                icon: Trash2,
                destructive: true,
                hidden: !canEdit,
                disabled: row.attempts_used > 0 || exam.results_published,
                onSelect: () => setRemoving(row),
              },
            ]}
          />
        )}
      />
      <AssignDialog exam={exam} open={assigning} onClose={() => setAssigning(false)} />
      {removing ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setRemoving(null)}
          title={t("unassign_title", { name: removing.student_name })}
          confirmLabel={tCommon("delete")}
          destructive
          pending={removeStudent.isPending}
          onConfirm={() =>
            removeStudent.mutate(
              { id: exam.id, examStudentId: removing.id },
              {
                onSuccess: () => {
                  toast.success(t("student_unassigned"));
                  setRemoving(null);
                },
              },
            )
          }
        />
      ) : null}
    </div>
  );
}

function AssignDialog({
  exam,
  open,
  onClose,
}: {
  exam: OnlineExam;
  open: boolean;
  onClose: () => void;
}) {
  const t = useTranslations("onlineExams");
  const tCommon = useTranslations("common");
  const sections = useAllClassSections(open);
  const { assign } = useExamMutations(exam.id);
  const [selected, setSelected] = useState<number[]>([]);

  useEffect(() => {
    if (open) setSelected([]);
  }, [open]);

  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{t("assign_students")}</DialogTitle>
          <DialogDescription>{t("assign_hint")}</DialogDescription>
        </DialogHeader>
        {sections.isPending ? (
          <Skeleton className="h-40 w-full" />
        ) : (
          <ul className="grid max-h-80 gap-2 overflow-y-auto sm:grid-cols-2">
            {(sections.data ?? [])
              .filter((s) => s.is_active)
              .map((s) => (
                <li key={s.id}>
                  <label className="flex items-center gap-2 rounded-md border p-2 text-sm">
                    <Checkbox
                      checked={selected.includes(s.id)}
                      onCheckedChange={(checked) =>
                        setSelected((prev) =>
                          checked === true ? [...prev, s.id] : prev.filter((id) => id !== s.id),
                        )
                      }
                    />
                    {s.label}
                  </label>
                </li>
              ))}
          </ul>
        )}
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            {tCommon("cancel")}
          </Button>
          <Button
            disabled={selected.length === 0 || assign.isPending}
            onClick={() =>
              assign.mutate(
                { id: exam.id, classSectionIds: selected },
                {
                  onSuccess: (result) => {
                    toast.success(
                      t("assigned_result", {
                        added: result.added,
                        existing: result.already_assigned,
                      }),
                    );
                    onClose();
                  },
                },
              )
            }
          >
            {t("assign")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
