"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { EntityFormDialog, SelectField, TextareaField } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { subjectOptions, useClassSectionOptions } from "@/features/homework/components/shared";
import { isApiError } from "@/lib/api-client";
import { Can, useCan } from "@/lib/permissions";

import { lessonPlanApi, useLessonPlanMutation, useLessonPlanSubjects, useLessons } from "../api";
import { namesFormSchema, parseNames, type Lesson, type NamesFormValues } from "../schemas";
import { RenameDialog } from "./rename-dialog";
import { PercentBar, ScopeFilters } from "./shared";

function CreateLessonsDialog({
  open,
  onOpenChange,
  defaults,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  defaults: { classSectionId?: number; subjectId?: number };
}) {
  const t = useTranslations("lessonPlan");
  const form = useForm<NamesFormValues>({
    resolver: zodResolver(namesFormSchema),
    defaultValues: { scope_id: 0, subject_id: 0, names: "" },
  });
  const classSections = useClassSectionOptions();
  const csId = useWatch({ control: form.control, name: "scope_id" });
  const subjects = useLessonPlanSubjects(csId || null);
  const create = useLessonPlanMutation(lessonPlanApi.createLessons);
  useEffect(() => {
    if (open)
      form.reset({
        scope_id: defaults.classSectionId ?? 0,
        subject_id: defaults.subjectId ?? 0,
        names: "",
      });
  }, [open, defaults.classSectionId, defaults.subjectId, form]);

  return (
    <EntityFormDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("create_lessons")}
      description={t("create_lessons_hint")}
      form={form}
      pending={create.isPending}
      onSubmit={(values) => {
        if (!values.subject_id) {
          form.setError("subject_id", { message: "required" });
          return;
        }
        create.mutate(
          {
            class_section_id: values.scope_id,
            subject_id: values.subject_id,
            names: parseNames(values.names),
          },
          {
            onSuccess: (rows) => {
              toast.success(t("lessons_created", { count: rows.length }));
              onOpenChange(false);
            },
            onError: (error) => {
              if (isApiError(error) && error.code === "name_taken")
                form.setError("names", { message: error.message });
            },
          },
        );
      }}
    >
      <SelectField
        control={form.control}
        name="scope_id"
        label={t("class_section")}
        options={classSections}
        numeric
        required
      />
      <SelectField
        control={form.control}
        name="subject_id"
        label={t("subject")}
        options={subjectOptions(subjects.data)}
        disabled={!csId}
        numeric
        required
      />
      <TextareaField
        control={form.control}
        name="names"
        label={t("lesson_names")}
        description={t("one_per_line")}
        rows={6}
        required
      />
    </EntityFormDialog>
  );
}

export function LessonsPage() {
  const t = useTranslations("lessonPlan");
  const tCommon = useTranslations("common");
  const can = useCan();
  const table = useDataTableState();
  const [scope, setScope] = useState<{ classSectionId?: number; subjectId?: number }>({});
  const query = useLessons({
    ...table.params,
    class_section_id: scope.classSectionId,
    subject_id: scope.subjectId,
  });
  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState<Lesson | null>(null);
  const [deleting, setDeleting] = useState<Lesson | null>(null);
  const update = useLessonPlanMutation(
    ({ id, body }: { id: number; body: { name: string; sort_order: number | null } }) =>
      lessonPlanApi.updateLesson(id, body),
  );
  const remove = useLessonPlanMutation((id: number) => lessonPlanApi.deleteLesson(id));

  const columns = useMemo<ColumnDef<Lesson>[]>(
    () => [
      { accessorKey: "name", header: t("lesson"), enableSorting: true, enableHiding: false },
      {
        id: "class_section",
        header: t("class_section"),
        accessorFn: (row) => row.class_section.label,
      },
      { id: "subject", header: t("subject"), accessorFn: (row) => row.subject.name },
      {
        id: "topics",
        header: t("topics"),
        accessorFn: (row) => `${row.topics_completed}/${row.topics_total}`,
        cell: ({ row }) => (
          <PercentBar
            className="min-w-40"
            label={t("completion_of", { name: row.original.name })}
            value={
              row.original.topics_total
                ? ((row.original.topics_completed * 100) / row.original.topics_total).toFixed(2)
                : "0.00"
            }
          />
        ),
      },
      { accessorKey: "sort_order", header: t("sort_order"), enableSorting: true },
    ],
    [t],
  );

  return (
    <RequirePermission perm="lesson:view">
      <PageHeader
        title={t("lessons")}
        description={t("lessons_description")}
        actions={
          <Can perm="lesson:add">
            <Button onClick={() => setCreating(true)}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("add_lessons")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("lessons")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="lessons"
        toolbar={
          <ScopeFilters
            classSectionId={scope.classSectionId}
            subjectId={scope.subjectId}
            onChange={(next) => {
              setScope(next);
              table.resetPage();
            }}
          />
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: tCommon("edit"),
                icon: Pencil,
                onSelect: () => setEditing(row),
                hidden: !can("lesson:edit"),
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setDeleting(row),
                hidden: !can("lesson:delete"),
              },
            ]}
          />
        )}
      />
      <CreateLessonsDialog open={creating} onOpenChange={setCreating} defaults={scope} />
      <RenameDialog
        open={editing !== null}
        title={t("edit_lesson")}
        initial={editing}
        pending={update.isPending}
        onOpenChange={(open) => !open && setEditing(null)}
        onSubmit={(values, onError) =>
          editing &&
          update.mutate(
            { id: editing.id, body: values },
            {
              onSuccess: () => {
                toast.success(t("saved"));
                setEditing(null);
              },
              onError,
            },
          )
        }
      />
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_lesson_title", { name: deleting.name })}
          description={t("delete_lesson_description")}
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
