"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { ClipboardCheck, Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Can, useCan } from "@/lib/permissions";

import { homeworkApi, useHomeworkList, useHomeworkMutation, useHomeworkSubjects } from "../api";
import type { Homework, HomeworkState } from "../schemas";
import { HomeworkDetailSheet } from "./homework-detail-sheet";
import { HomeworkFormSheet } from "./homework-form-sheet";
import { ClassSectionFilter, FilterSelect, subjectOptions } from "./shared";

export function HomeworkPage() {
  const t = useTranslations("homework");
  const tCommon = useTranslations("common");
  const can = useCan();
  const table = useDataTableState({ defaultSort: "-assign_date" });
  const [classSectionId, setClassSectionId] = useState<number | undefined>();
  const [subjectId, setSubjectId] = useState<number | undefined>();
  const [state, setState] = useState<HomeworkState | undefined>();
  const query = useHomeworkList({
    ...table.params,
    class_section_id: classSectionId,
    subject_id: subjectId,
    state,
  });
  const subjects = useHomeworkSubjects(classSectionId ?? null);
  const [editing, setEditing] = useState<Homework | null | undefined>(undefined);
  const [viewing, setViewing] = useState<number | null>(null);
  const [deleting, setDeleting] = useState<Homework | null>(null);
  const remove = useHomeworkMutation((id: number) => homeworkApi.remove(id));

  const columns = useMemo<ColumnDef<Homework>[]>(
    () => [
      {
        accessorKey: "title",
        header: t("title"),
        enableSorting: true,
        enableHiding: false,
        cell: ({ row }) => (
          <button
            type="button"
            className="text-start font-medium hover:underline"
            onClick={() => setViewing(row.original.id)}
          >
            {row.original.title}
          </button>
        ),
      },
      {
        id: "class_section",
        header: t("class_section"),
        accessorFn: (row) => row.class_section.label,
      },
      { id: "subject", header: t("subject"), accessorFn: (row) => row.subject.name },
      {
        accessorKey: "assign_date",
        header: t("assign_date"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.assign_date} />,
      },
      {
        accessorKey: "due_date",
        header: t("due_date"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.due_date} />,
      },
      {
        id: "submitted",
        header: t("submitted"),
        accessorFn: (row) => `${row.stats.submitted}/${row.stats.students}`,
        cell: ({ row }) => (
          <span className="tabular-nums">
            {row.original.stats.submitted}/{row.original.stats.students}
            {row.original.stats.late > 0 ? (
              <span className="ms-1 text-xs text-destructive">
                ({t("late_n", { count: row.original.stats.late })})
              </span>
            ) : null}
          </span>
        ),
      },
      {
        id: "evaluated",
        header: t("evaluated"),
        accessorFn: (row) => row.stats.evaluated,
        cell: ({ row }) => <span className="tabular-nums">{row.original.stats.evaluated}</span>,
      },
      {
        id: "state",
        header: t("status"),
        meta: { csv: (row: Homework) => (row.is_closed ? t("closed") : t("open")) },
        cell: ({ row }) => (
          <StatusBadge
            status={row.original.is_closed ? "closed" : "open"}
            label={row.original.is_closed ? t("closed") : t("open")}
            tone={row.original.is_closed ? "neutral" : "success"}
          />
        ),
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm="homework:view">
      <PageHeader
        title={t("homework")}
        description={t("homework_description")}
        actions={
          <Can perm="homework:add">
            <Button onClick={() => setEditing(null)}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("create")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("homework")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="homework"
        searchPlaceholder={t("search_title")}
        toolbar={
          <>
            <ClassSectionFilter
              label={t("class_section")}
              allLabel={t("all_classes")}
              value={classSectionId}
              onChange={(v) => {
                setClassSectionId(v);
                setSubjectId(undefined);
                table.resetPage();
              }}
            />
            <FilterSelect
              label={t("subject")}
              allLabel={t("all_subjects")}
              disabled={!classSectionId}
              value={subjectId ? String(subjectId) : undefined}
              onChange={(v) => {
                setSubjectId(v ? Number(v) : undefined);
                table.resetPage();
              }}
              options={subjectOptions(subjects.data)}
            />
            <FilterSelect
              label={t("status")}
              allLabel={t("all_statuses")}
              value={state}
              onChange={(v) => {
                setState(v as HomeworkState | undefined);
                table.resetPage();
              }}
              options={[
                { value: "open", label: t("open") },
                { value: "closed", label: t("closed") },
              ]}
            />
          </>
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: t("view_evaluate"),
                icon: ClipboardCheck,
                onSelect: () => setViewing(row.id),
              },
              {
                label: tCommon("edit"),
                icon: Pencil,
                onSelect: () => setEditing(row),
                hidden: !can("homework:edit"),
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setDeleting(row),
                hidden: !can("homework:delete"),
              },
            ]}
          />
        )}
      />
      <HomeworkFormSheet
        open={editing !== undefined}
        homework={editing ?? null}
        onOpenChange={(open) => !open && setEditing(undefined)}
      />
      <HomeworkDetailSheet
        homeworkId={viewing}
        onOpenChange={(open) => !open && setViewing(null)}
      />
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_title", { title: deleting.title })}
          description={t("delete_description")}
          confirmLabel={tCommon("delete")}
          destructive
          pending={remove.isPending}
          onConfirm={() =>
            remove.mutate(deleting.id, {
              onSuccess: () => {
                toast.success(t("deleted"));
                setDeleting(null);
              },
            })
          }
        />
      ) : null}
    </RequirePermission>
  );
}
