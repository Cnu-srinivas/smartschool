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
import { EntityFormDialog, TextField, TextareaField, applyServerErrors } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Can, usePermission } from "@/lib/permissions";

import {
  academicsApi,
  useAcademicsMutation,
  useAllClassSections,
  useAllSubjects,
  useSubjectGroups,
} from "../api";
import { subjectGroupFormSchema, type SubjectGroup, type SubjectGroupFormValues } from "../schemas";
import { CheckboxListField } from "./pickers";

const EMPTY: SubjectGroupFormValues = {
  name: "",
  description: "",
  subject_ids: [],
  class_section_ids: [],
};

export function SubjectGroupsPage() {
  const t = useTranslations("academics");
  const tc = useTranslations("common");
  const table = useDataTableState({ defaultSort: "name" });
  const query = useSubjectGroups(table.params);
  const canEdit = usePermission("subject_group", "edit");
  const canDelete = usePermission("subject_group", "delete");
  const [editing, setEditing] = useState<SubjectGroup | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<SubjectGroup | null>(null);
  const subjects = useAllSubjects(editing !== undefined);
  const classSections = useAllClassSections(editing !== undefined);
  const save = useAcademicsMutation((v: { id?: number; body: SubjectGroupFormValues }) => {
    const body = {
      ...v.body,
      description: v.body.description || null,
    } as unknown as SubjectGroupFormValues;
    return v.id ? academicsApi.updateGroup(v.id, body) : academicsApi.createGroup(body);
  });
  const remove = useAcademicsMutation(academicsApi.deleteGroup);
  const form = useForm<SubjectGroupFormValues>({
    resolver: zodResolver(subjectGroupFormSchema),
    defaultValues: EMPTY,
  });

  useEffect(() => {
    if (editing === undefined) return;
    form.reset(
      editing
        ? {
            name: editing.name,
            description: editing.description ?? "",
            subject_ids: editing.subjects.map((s) => s.id),
            class_section_ids: editing.class_sections.map((c) => c.id),
          }
        : EMPTY,
    );
  }, [editing, form]);

  const columns = useMemo<ColumnDef<SubjectGroup>[]>(
    () => [
      { accessorKey: "name", header: t("name"), enableSorting: true, enableHiding: false },
      {
        id: "class_sections",
        header: t("class_sections"),
        meta: {
          label: t("class_sections"),
          csv: (r) => r.class_sections.map((c) => c.label).join("; "),
        },
        cell: ({ row }) => (
          <div className="flex flex-wrap gap-1">
            {row.original.class_sections.map((c) => (
              <Badge key={c.id} variant="outline">
                {c.label}
              </Badge>
            ))}
          </div>
        ),
      },
      {
        id: "subjects",
        header: t("subjects"),
        meta: { label: t("subjects"), csv: (r) => r.subjects.map((s) => s.name).join("; ") },
        cell: ({ row }) => (
          <div className="flex flex-wrap gap-1">
            {row.original.subjects.map((s) => (
              <Badge key={s.id} variant="secondary">
                {s.name}
              </Badge>
            ))}
          </div>
        ),
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm="subject_group:view">
      <PageHeader
        title={t("subject_groups")}
        description={t("subject_groups_description")}
        actions={
          <Can perm="subject_group:add">
            <Button onClick={() => setEditing(null)}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("add_subject_group")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("subject_groups")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(r) => String(r.id)}
        exportFileName="subject-groups"
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: tc("edit"),
                icon: Pencil,
                onSelect: () => setEditing(row),
                hidden: !canEdit,
              },
              {
                label: tc("delete"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setDeleting(row),
                hidden: !canDelete,
              },
            ]}
          />
        )}
      />
      <EntityFormDialog
        open={editing !== undefined}
        onOpenChange={(open) => !open && setEditing(undefined)}
        title={editing ? t("edit_subject_group") : t("add_subject_group")}
        form={form}
        pending={save.isPending}
        className="sm:max-w-2xl"
        onSubmit={(body) =>
          save.mutate(
            { id: editing?.id, body },
            {
              onSuccess: () => {
                toast.success(t("saved"));
                setEditing(undefined);
              },
              onError: (e) =>
                applyServerErrors(e, form.setError, ["name", "subject_ids", "class_section_ids"]),
            },
          )
        }
      >
        <TextField control={form.control} name="name" label={t("name")} required />
        <TextareaField control={form.control} name="description" label={t("description")} />
        <CheckboxListField
          control={form.control}
          name="class_section_ids"
          label={t("class_sections")}
          description={t("one_group_per_class_hint")}
          required
          options={classSections.data?.map((c) => ({ value: c.id, label: c.label }))}
          loading={classSections.isPending}
          emptyLabel={t("no_class_sections")}
        />
        <CheckboxListField
          control={form.control}
          name="subject_ids"
          label={t("subjects")}
          required
          options={subjects.data?.map((s) => ({
            value: s.id,
            label: s.code ? `${s.name} (${s.code})` : s.name,
          }))}
          loading={subjects.isPending}
          emptyLabel={t("no_subjects")}
        />
      </EntityFormDialog>
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_title", { name: deleting.name })}
          description={t("delete_in_use_hint")}
          confirmLabel={tc("delete")}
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
