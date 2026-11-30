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
import { EntityFormDialog, SwitchField, TextField, applyServerErrors } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Can, usePermission } from "@/lib/permissions";

import { academicsApi, useAcademicsMutation, useSections } from "../api";
import { sectionFormSchema, type Section, type SectionFormValues } from "../schemas";

const EMPTY: SectionFormValues = { name: "", is_active: true };

export function SectionsPage() {
  const t = useTranslations("academics");
  const tc = useTranslations("common");
  const table = useDataTableState({ defaultSort: "name" });
  const query = useSections(table.params);
  const canEdit = usePermission("section", "edit");
  const canDelete = usePermission("section", "delete");
  const [editing, setEditing] = useState<Section | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<Section | null>(null);
  const save = useAcademicsMutation((v: { id?: number; body: SectionFormValues }) =>
    v.id ? academicsApi.updateSection(v.id, v.body) : academicsApi.createSection(v.body),
  );
  const remove = useAcademicsMutation(academicsApi.deleteSection);
  const form = useForm<SectionFormValues>({
    resolver: zodResolver(sectionFormSchema),
    defaultValues: EMPTY,
  });

  useEffect(() => {
    if (editing !== undefined)
      form.reset(editing ? { name: editing.name, is_active: editing.is_active } : EMPTY);
  }, [editing, form]);

  const columns = useMemo<ColumnDef<Section>[]>(
    () => [
      { accessorKey: "name", header: t("name"), enableSorting: true, enableHiding: false },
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
    <RequirePermission perm="section:view">
      <PageHeader
        title={t("sections")}
        description={t("sections_description")}
        actions={
          <Can perm="section:add">
            <Button onClick={() => setEditing(null)}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("add_section")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("sections")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(r) => String(r.id)}
        exportFileName="sections"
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
        title={editing ? t("edit_section") : t("add_section")}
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
              onError: (e) => applyServerErrors(e, form.setError, ["name"]),
            },
          )
        }
      >
        <TextField control={form.control} name="name" label={t("name")} required />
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
