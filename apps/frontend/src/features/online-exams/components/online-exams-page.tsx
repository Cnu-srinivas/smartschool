"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { ArrowRight, Pencil, Plus, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { Can, usePermission } from "@/lib/permissions";

import { OptionSelect } from "@/features/attendance/components/option-select";

import { useExamMutations, useOnlineExams } from "../api";
import { EXAM_STATUSES, type OnlineExam, type OnlineExamStatus } from "../schemas";
import { ExamFormSheet } from "./exam-form-sheet";
import { ExamStatusBadge } from "./shared";

export function OnlineExamsPage() {
  const t = useTranslations("onlineExams");
  const tCommon = useTranslations("common");
  const router = useRouter();
  const table = useDataTableState({ defaultSort: "-starts_at" });
  const [status, setStatus] = useState<OnlineExamStatus | null>(null);
  const query = useOnlineExams({ ...table.params, status: status ?? undefined });
  const { remove } = useExamMutations();
  const canEdit = usePermission("online_exam", "edit");
  const canDelete = usePermission("online_exam", "delete");
  const [editing, setEditing] = useState<OnlineExam | "new" | null>(null);
  const [deleting, setDeleting] = useState<OnlineExam | null>(null);

  const columns = useMemo<ColumnDef<OnlineExam>[]>(
    () => [
      {
        accessorKey: "title",
        header: t("exam_title"),
        enableSorting: true,
        enableHiding: false,
        cell: ({ row }) => (
          <Link
            href={`/admin/online-exams/${row.original.id}`}
            className="font-medium hover:underline"
          >
            {row.original.title}
          </Link>
        ),
      },
      {
        accessorKey: "starts_at",
        header: t("starts_at"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.starts_at} withTime />,
      },
      {
        accessorKey: "ends_at",
        header: t("ends_at"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.ends_at} withTime />,
      },
      {
        accessorKey: "duration_minutes",
        header: t("duration"),
        cell: ({ row }) => t("minutes", { count: row.original.duration_minutes }),
      },
      { accessorKey: "question_count", header: t("questions") },
      { accessorKey: "total_marks", header: t("total_marks") },
      { accessorKey: "student_count", header: t("students") },
      { accessorKey: "attempt_count", header: t("attempts") },
      {
        accessorKey: "status",
        header: t("status_label"),
        meta: { csv: (row) => t(`status.${row.status}`) },
        cell: ({ row }) => <ExamStatusBadge status={row.original.status} />,
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm="online_exam:view">
      <PageHeader
        title={t("online_exams")}
        description={t("online_exams_description")}
        actions={
          <Can perm="online_exam:add">
            <Button onClick={() => setEditing("new")}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("add_exam")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("online_exams")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="online-exams"
        toolbar={
          <OptionSelect
            label={t("status_label")}
            allowEmpty
            emptyLabel={t("all_statuses")}
            options={EXAM_STATUSES.map((s, i) => ({ id: i, label: t(`status.${s}`) }))}
            value={status === null ? null : EXAM_STATUSES.indexOf(status)}
            onChange={(v) => {
              setStatus(v === null ? null : (EXAM_STATUSES[v] ?? null));
              table.resetPage();
            }}
          />
        }
        rowActions={(exam) => (
          <RowActions
            actions={[
              {
                label: t("open"),
                icon: ArrowRight,
                onSelect: () => router.push(`/admin/online-exams/${exam.id}`),
              },
              {
                label: tCommon("edit"),
                icon: Pencil,
                hidden: !canEdit,
                disabled: exam.results_published,
                onSelect: () => setEditing(exam),
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                hidden: !canDelete,
                disabled: exam.attempt_count > 0,
                onSelect: () => setDeleting(exam),
              },
            ]}
          />
        )}
      />
      <ExamFormSheet
        exam={editing}
        onClose={() => setEditing(null)}
        onCreated={(exam) => router.push(`/admin/online-exams/${exam.id}`)}
      />
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_exam_title", { title: deleting.title })}
          description={t("delete_exam_description")}
          confirmLabel={tCommon("delete")}
          destructive
          pending={remove.isPending}
          onConfirm={() =>
            remove.mutate(deleting.id, {
              onSuccess: () => {
                toast.success(t("exam_deleted"));
                setDeleting(null);
              },
            })
          }
        />
      ) : null}
    </RequirePermission>
  );
}
