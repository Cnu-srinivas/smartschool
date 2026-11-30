"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { EntityFormDialog, SelectField, TextareaField } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import {
  FilterSelect,
  subjectOptions,
  useClassSectionOptions,
} from "@/features/homework/components/shared";
import { isApiError } from "@/lib/api-client";
import { Can, useCan } from "@/lib/permissions";

import {
  lessonPlanApi,
  useLessonPlanMutation,
  useLessonPlanSubjects,
  useLessons,
  useTopics,
} from "../api";
import { namesFormSchema, parseNames, type NamesFormValues, type Topic } from "../schemas";
import { RenameDialog } from "./rename-dialog";
import { ScopeFilters } from "./shared";

/** Lessons of a class-section + subject as select options. */
function useLessonOptions(classSectionId: number | undefined, subjectId: number | undefined) {
  const query = useLessons(
    { size: 200, class_section_id: classSectionId, subject_id: subjectId },
    Boolean(classSectionId && subjectId),
  );
  return (query.data?.items ?? []).map((l) => ({ value: String(l.id), label: l.name }));
}

function CreateTopicsDialog({
  open,
  onOpenChange,
  defaults,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  defaults: { classSectionId?: number; subjectId?: number; lessonId?: number };
}) {
  const t = useTranslations("lessonPlan");
  const classSections = useClassSectionOptions();
  const [csId, setCsId] = useState<number | undefined>(defaults.classSectionId);
  const [subjectId, setSubjectId] = useState<number | undefined>(defaults.subjectId);
  const subjects = useLessonPlanSubjects(csId ?? null);
  const lessons = useLessonOptions(csId, subjectId);
  // `scope_id` holds the lesson id here.
  const form = useForm<NamesFormValues>({
    resolver: zodResolver(namesFormSchema),
    defaultValues: { scope_id: 0, subject_id: 0, names: "" },
  });
  const create = useLessonPlanMutation(lessonPlanApi.createTopics);
  useEffect(() => {
    if (!open) return;
    setCsId(defaults.classSectionId);
    setSubjectId(defaults.subjectId);
    form.reset({ scope_id: defaults.lessonId ?? 0, subject_id: 0, names: "" });
  }, [open, defaults.classSectionId, defaults.subjectId, defaults.lessonId, form]);

  return (
    <EntityFormDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("create_topics")}
      description={t("create_topics_hint")}
      form={form}
      pending={create.isPending}
      onSubmit={(values) =>
        create.mutate(
          { lesson_id: values.scope_id, names: parseNames(values.names) },
          {
            onSuccess: (rows) => {
              toast.success(t("topics_created", { count: rows.length }));
              onOpenChange(false);
            },
            onError: (error) => {
              if (isApiError(error) && error.code === "name_taken")
                form.setError("names", { message: error.message });
            },
          },
        )
      }
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <FilterSelect
          label={t("class_section")}
          allLabel={t("choose_class")}
          value={csId ? String(csId) : undefined}
          onChange={(v) => {
            setCsId(v ? Number(v) : undefined);
            setSubjectId(undefined);
            form.setValue("scope_id", 0);
          }}
          options={classSections}
          className="sm:w-full"
        />
        <FilterSelect
          label={t("subject")}
          allLabel={t("choose_subject")}
          disabled={!csId}
          value={subjectId ? String(subjectId) : undefined}
          onChange={(v) => {
            setSubjectId(v ? Number(v) : undefined);
            form.setValue("scope_id", 0);
          }}
          options={subjectOptions(subjects.data)}
          className="sm:w-full"
        />
      </div>
      <SelectField
        control={form.control}
        name="scope_id"
        label={t("lesson")}
        options={lessons}
        disabled={!subjectId}
        placeholder={subjectId ? t("choose_lesson") : t("choose_subject_first")}
        numeric
        required
      />
      <TextareaField
        control={form.control}
        name="names"
        label={t("topic_names")}
        description={t("one_per_line")}
        rows={6}
        required
      />
    </EntityFormDialog>
  );
}

export function TopicsPage() {
  const t = useTranslations("lessonPlan");
  const tCommon = useTranslations("common");
  const can = useCan();
  const table = useDataTableState();
  const [scope, setScope] = useState<{ classSectionId?: number; subjectId?: number }>({});
  const [lessonId, setLessonId] = useState<number | undefined>();
  const [completed, setCompleted] = useState<boolean | undefined>();
  const lessons = useLessonOptions(scope.classSectionId, scope.subjectId);
  const query = useTopics({
    ...table.params,
    class_section_id: scope.classSectionId,
    subject_id: scope.subjectId,
    lesson_id: lessonId,
    completed,
  });
  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState<Topic | null>(null);
  const [deleting, setDeleting] = useState<Topic | null>(null);
  const update = useLessonPlanMutation(
    ({ id, body }: { id: number; body: { name: string; sort_order: number | null } }) =>
      lessonPlanApi.updateTopic(id, body),
  );
  const remove = useLessonPlanMutation((id: number) => lessonPlanApi.deleteTopic(id));

  const columns = useMemo<ColumnDef<Topic>[]>(
    () => [
      { accessorKey: "name", header: t("topic"), enableSorting: true, enableHiding: false },
      { accessorKey: "lesson_name", header: t("lesson") },
      {
        id: "class_section",
        header: t("class_section"),
        accessorFn: (row) => row.class_section.label,
      },
      { id: "subject", header: t("subject"), accessorFn: (row) => row.subject.name },
      {
        accessorKey: "completed_on",
        header: t("status"),
        enableSorting: true,
        meta: {
          csv: (row: Topic) => (row.completed_on ? row.completed_on : t("pending")),
        },
        cell: ({ row }) =>
          row.original.completed_on ? (
            <span className="flex items-center gap-2">
              <StatusBadge status="completed" label={t("completed")} tone="success" />
              <DateText value={row.original.completed_on} />
            </span>
          ) : (
            <StatusBadge status="pending" label={t("pending")} tone="warning" />
          ),
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm="topic:view">
      <PageHeader
        title={t("topics")}
        description={t("topics_description")}
        actions={
          <Can perm="topic:add">
            <Button onClick={() => setCreating(true)}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("add_topics")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("topics")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="topics"
        toolbar={
          <>
            <ScopeFilters
              classSectionId={scope.classSectionId}
              subjectId={scope.subjectId}
              onChange={(next) => {
                setScope(next);
                setLessonId(undefined);
                table.resetPage();
              }}
            />
            <FilterSelect
              label={t("lesson")}
              allLabel={t("all_lessons")}
              disabled={!scope.subjectId}
              value={lessonId ? String(lessonId) : undefined}
              onChange={(v) => {
                setLessonId(v ? Number(v) : undefined);
                table.resetPage();
              }}
              options={lessons}
            />
            <FilterSelect
              label={t("status")}
              allLabel={t("all_statuses")}
              value={completed === undefined ? undefined : completed ? "yes" : "no"}
              onChange={(v) => {
                setCompleted(v === undefined ? undefined : v === "yes");
                table.resetPage();
              }}
              options={[
                { value: "yes", label: t("completed") },
                { value: "no", label: t("pending") },
              ]}
            />
          </>
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: tCommon("edit"),
                icon: Pencil,
                onSelect: () => setEditing(row),
                hidden: !can("topic:edit"),
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setDeleting(row),
                hidden: !can("topic:delete"),
              },
            ]}
          />
        )}
      />
      <CreateTopicsDialog
        open={creating}
        onOpenChange={setCreating}
        defaults={{ ...scope, lessonId }}
      />
      <RenameDialog
        open={editing !== null}
        title={t("edit_topic")}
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
          title={t("delete_topic_title", { name: deleting.name })}
          description={t("delete_topic_description")}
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
