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
import {
  EntityFormDialog,
  NumberField,
  SwitchField,
  TextField,
  applyServerErrors,
} from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Can, usePermission } from "@/lib/permissions";

import { academicsApi, useAcademicsMutation, useAllSections, useClasses } from "../api";
import { classFormSchema, type ClassFormValues, type SchoolClass } from "../schemas";
import { CheckboxListField } from "./pickers";

const EMPTY: ClassFormValues = { name: "", sort_order: 0, is_active: true, section_ids: [] };

export function ClassesPage() {
  const t = useTranslations("academics");
  const tc = useTranslations("common");
  const table = useDataTableState({ defaultSort: "sort_order" });
  const query = useClasses(table.params);
  const canEdit = usePermission("class", "edit");
  const canDelete = usePermission("class", "delete");
  const [editing, setEditing] = useState<SchoolClass | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<SchoolClass | null>(null);
  const sections = useAllSections(editing !== undefined);
  const save = useAcademicsMutation((v: { id?: number; body: ClassFormValues }) =>
    v.id ? academicsApi.updateClass(v.id, v.body) : academicsApi.createClass(v.body),
  );
  const remove = useAcademicsMutation(academicsApi.deleteClass);
  const form = useForm<ClassFormValues>({
    resolver: zodResolver(classFormSchema),
    defaultValues: EMPTY,
  });

  useEffect(() => {
    if (editing === undefined) return;
    form.reset(
      editing
        ? {
            name: editing.name,
            sort_order: editing.sort_order,
            is_active: editing.is_active,
            section_ids: editing.sections.map((s) => s.section_id),
          }
        : EMPTY,
    );
  }, [editing, form]);

  const columns = useMemo<ColumnDef<SchoolClass>[]>(
    () => [
      { accessorKey: "name", header: t("class"), enableSorting: true, enableHiding: false },
      {
        id: "sections",
        header: t("sections"),
        meta: { label: t("sections"), csv: (r) => r.sections.map((s) => s.name).join(" ") },
        cell: ({ row }) => (
          <div className="flex flex-wrap gap-1">
            {row.original.sections.map((s) => (
              <Badge key={s.class_section_id} variant="secondary">
                {s.name}
              </Badge>
            ))}
          </div>
        ),
      },
      { accessorKey: "sort_order", header: t("sort_order"), enableSorting: true },
      {
        accessorKey: "is_active",
        header: t("status"),
        meta: { csv: (r) => (r.is_active ? t("active") : t("inactive")) },
        cell: ({ row }) => <StatusBadge status={row.original.is_active ? "active" : "inactive"} />,
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm="class:view">
      <PageHeader
        title={t("classes")}
        description={t("classes_description")}
        actions={
          <Can perm="class:add">
            <Button onClick={() => setEditing(null)}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("add_class")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("classes")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(r) => String(r.id)}
        exportFileName="classes"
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
        title={editing ? t("edit_class") : t("add_class")}
        form={form}
        pending={save.isPending}
        onSubmit={(body) =>
          save.mutate(
            { id: editing?.id, body },
            {
              onSuccess: () => {
                toast.success(t("saved"));
                setEditing(undefined);
              },
              onError: (e) => applyServerErrors(e, form.setError, ["name", "section_ids"]),
            },
          )
        }
      >
        <TextField control={form.control} name="name" label={t("name")} required />
        <NumberField control={form.control} name="sort_order" label={t("sort_order")} min={0} />
        <CheckboxListField
          control={form.control}
          name="section_ids"
          label={t("sections")}
          description={t("class_sections_hint")}
          options={sections.data?.map((s) => ({ value: s.id, label: s.name }))}
          loading={sections.isPending}
          emptyLabel={t("no_sections")}
        />
        <SwitchField control={form.control} name="is_active" label={t("active")} />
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
