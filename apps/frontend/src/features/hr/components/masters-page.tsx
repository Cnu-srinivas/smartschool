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

import { type MasterKind, useDeleteMaster, useMasters, useSaveMaster } from "../api";
import { masterFormSchema, type Master, type MasterFormValues } from "../schemas";

const CONFIG = {
  departments: { resource: "department", title: "departments", singular: "department" },
  designations: { resource: "designation", title: "designations", singular: "designation" },
} as const;

export function MastersPage({ kind }: { kind: MasterKind }) {
  const t = useTranslations("hr");
  const cfg = CONFIG[kind];
  const table = useDataTableState({ defaultSort: "name" });
  const query = useMasters(kind, table.params);
  const save = useSaveMaster(kind);
  const remove = useDeleteMaster(kind);
  const canEdit = usePermission(cfg.resource, "edit");
  const canDelete = usePermission(cfg.resource, "delete");
  const [editing, setEditing] = useState<Master | null>(null);
  const [open, setOpen] = useState(false);
  const [deleting, setDeleting] = useState<Master | null>(null);

  const form = useForm<MasterFormValues>({
    resolver: zodResolver(masterFormSchema),
    defaultValues: { name: "", is_active: true },
  });
  useEffect(() => {
    if (open)
      form.reset(
        editing
          ? { name: editing.name, is_active: editing.is_active }
          : { name: "", is_active: true },
      );
  }, [open, editing, form]);

  const columns = useMemo<ColumnDef<Master>[]>(
    () => [
      { accessorKey: "name", header: t("name"), enableSorting: true, enableHiding: false },
      { accessorKey: "staff_count", header: t("staff_count") },
      {
        accessorKey: "is_active",
        header: t("status"),
        meta: { csv: (row) => (row.is_active ? t("active") : t("inactive")) },
        cell: ({ row }) => <StatusBadge status={row.original.is_active ? "active" : "inactive"} />,
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm={`${cfg.resource}:view`}>
      <PageHeader
        title={t(cfg.title)}
        description={t(`${cfg.title}_description`)}
        actions={
          <Can perm={`${cfg.resource}:add`}>
            <Button
              onClick={() => {
                setEditing(null);
                setOpen(true);
              }}
            >
              <Plus className="size-4" aria-hidden />
              {t(`add_${cfg.singular}`)}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t(cfg.title)}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName={kind}
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: t("edit"),
                icon: Pencil,
                hidden: !canEdit,
                onSelect: () => {
                  setEditing(row);
                  setOpen(true);
                },
              },
              {
                label: t("delete"),
                icon: Trash2,
                destructive: true,
                hidden: !canDelete,
                onSelect: () => setDeleting(row),
              },
            ]}
          />
        )}
      />
      <EntityFormDialog
        open={open}
        onOpenChange={setOpen}
        title={editing ? t(`edit_${cfg.singular}`) : t(`add_${cfg.singular}`)}
        form={form}
        pending={save.isPending}
        onSubmit={(values) =>
          save.mutate(
            { id: editing?.id ?? null, body: values },
            {
              onSuccess: () => {
                toast.success(t("saved"));
                setOpen(false);
              },
              onError: (error) => applyServerErrors(error, form.setError, ["name", "is_active"]),
            },
          )
        }
      >
        <TextField control={form.control} name="name" label={t("name")} required />
        <SwitchField control={form.control} name="is_active" label={t("active")} />
      </EntityFormDialog>
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(value) => !value && setDeleting(null)}
        title={t("delete_title", { name: deleting?.name ?? "" })}
        description={t("delete_master_description")}
        confirmLabel={t("delete")}
        destructive
        pending={remove.isPending}
        onConfirm={() =>
          deleting &&
          remove.mutate(deleting.id, {
            onSuccess: () => {
              toast.success(t("deleted"));
              setDeleting(null);
            },
            onError: () => setDeleting(null),
          })
        }
      />
    </RequirePermission>
  );
}
