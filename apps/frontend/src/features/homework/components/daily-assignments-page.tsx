"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { Download, MessageSquareText } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { DatePicker, EntityFormDialog, TextareaField, applyServerErrors } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { isApiError } from "@/lib/api-client";
import { useCan } from "@/lib/permissions";

import { homeworkApi, useDailyAssignments, useHomeworkMutation, useHomeworkSubjects } from "../api";
import {
  dailyRemarkSchema,
  type DailyAssignment,
  type DailyAssignmentStatus,
  type DailyRemarkValues,
} from "../schemas";
import { ClassSectionFilter, FileList, FilterSelect, subjectOptions } from "./shared";

export function DailyStatusBadge({ status }: { status: DailyAssignmentStatus }) {
  const t = useTranslations("homework.daily_states");
  return (
    <StatusBadge
      status={status}
      label={t(status)}
      tone={status === "evaluated" ? "success" : "warning"}
    />
  );
}

function EvaluateDialog({
  row,
  onOpenChange,
}: {
  row: DailyAssignment | null;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("homework");
  const form = useForm<DailyRemarkValues>({
    resolver: zodResolver(dailyRemarkSchema),
    defaultValues: { remark: "" },
  });
  const save = useHomeworkMutation(({ id, remark }: { id: number; remark: string }) =>
    homeworkApi.evaluateDaily(id, remark),
  );
  useEffect(() => {
    if (row) form.reset({ remark: row.remark ?? "" });
  }, [row, form]);

  return (
    <EntityFormDialog
      open={row !== null}
      onOpenChange={onOpenChange}
      title={t("evaluate_daily")}
      description={row ? `${row.student.full_name} · ${row.subject.name}` : undefined}
      form={form}
      pending={save.isPending}
      submitLabel={t("save_remark")}
      onSubmit={(values) =>
        row &&
        save.mutate(
          { id: row.id, remark: values.remark },
          {
            onSuccess: () => {
              toast.success(t("remark_saved"));
              onOpenChange(false);
            },
            onError: (error) => applyServerErrors(error, form.setError, ["remark"]),
          },
        )
      }
    >
      {row ? (
        <div className="space-y-2 rounded-md border p-3 text-sm">
          <p className="font-medium">{row.title}</p>
          {row.description ? (
            <p className="whitespace-pre-line text-muted-foreground">{row.description}</p>
          ) : null}
          {row.attachment ? (
            <FileList
              files={[row.attachment]}
              onDownload={() => homeworkApi.downloadDailyAttachment(row)}
            />
          ) : null}
        </div>
      ) : null}
      <TextareaField control={form.control} name="remark" label={t("remark")} rows={4} required />
    </EntityFormDialog>
  );
}

export function DailyAssignmentsPage() {
  const t = useTranslations("homework");
  const tErrors = useTranslations("errors");
  const can = useCan();
  const table = useDataTableState({ defaultSort: "-assignment_date" });
  const [classSectionId, setClassSectionId] = useState<number | undefined>();
  const [subjectId, setSubjectId] = useState<number | undefined>();
  const [status, setStatus] = useState<DailyAssignmentStatus | undefined>();
  const [dateFrom, setDateFrom] = useState<string | null>(null);
  const [dateTo, setDateTo] = useState<string | null>(null);
  const [evaluating, setEvaluating] = useState<DailyAssignment | null>(null);
  const subjects = useHomeworkSubjects(classSectionId ?? null);
  const query = useDailyAssignments({
    ...table.params,
    class_section_id: classSectionId,
    subject_id: subjectId,
    status,
    date_from: dateFrom ?? undefined,
    date_to: dateTo ?? undefined,
  });

  const columns = useMemo<ColumnDef<DailyAssignment>[]>(
    () => [
      {
        id: "student",
        header: t("student"),
        enableHiding: false,
        accessorFn: (row) => `${row.student.full_name} (${row.student.admission_no})`,
        cell: ({ row }) => (
          <div>
            <div className="font-medium">{row.original.student.full_name}</div>
            <div className="text-xs text-muted-foreground">{row.original.student.admission_no}</div>
          </div>
        ),
      },
      {
        id: "class_section",
        header: t("class_section"),
        accessorFn: (row) => row.class_section.label,
      },
      { id: "subject", header: t("subject"), accessorFn: (row) => row.subject.name },
      { accessorKey: "title", header: t("title"), enableSorting: true },
      {
        accessorKey: "assignment_date",
        header: t("date"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.assignment_date} />,
      },
      {
        accessorKey: "status",
        header: t("status"),
        enableSorting: true,
        meta: { csv: (row: DailyAssignment) => t(`daily_states.${row.status}`) },
        cell: ({ row }) => <DailyStatusBadge status={row.original.status} />,
      },
      {
        accessorKey: "remark",
        header: t("remark"),
        cell: ({ row }) => (
          <span className="line-clamp-2 text-sm">{row.original.remark ?? "—"}</span>
        ),
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm="daily_assignment:view">
      <PageHeader title={t("daily_assignments")} description={t("daily_description")} />
      <DataTable
        label={t("daily_assignments")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="daily-assignments"
        searchPlaceholder={t("search_daily")}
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
              value={status}
              onChange={(v) => {
                setStatus(v as DailyAssignmentStatus | undefined);
                table.resetPage();
              }}
              options={[
                { value: "submitted", label: t("daily_states.submitted") },
                { value: "evaluated", label: t("daily_states.evaluated") },
              ]}
            />
            <DatePicker
              className="w-full sm:w-44"
              value={dateFrom}
              placeholder={t("date_from")}
              onChange={(v) => {
                setDateFrom(v);
                table.resetPage();
              }}
            />
            <DatePicker
              className="w-full sm:w-44"
              value={dateTo}
              placeholder={t("date_to")}
              onChange={(v) => {
                setDateTo(v);
                table.resetPage();
              }}
            />
          </>
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: row.status === "evaluated" ? t("edit_remark") : t("evaluate"),
                icon: MessageSquareText,
                onSelect: () => setEvaluating(row),
                hidden: !can("daily_assignment:edit"),
              },
              {
                label: t("download_attachment"),
                icon: Download,
                hidden: row.attachment === null,
                onSelect: () =>
                  void homeworkApi
                    .downloadDailyAttachment(row)
                    .catch((error: unknown) =>
                      toast.error(isApiError(error) ? error.message : tErrors("generic")),
                    ),
              },
            ]}
          />
        )}
      />
      <EvaluateDialog row={evaluating} onOpenChange={(open) => !open && setEvaluating(null)} />
    </RequirePermission>
  );
}
