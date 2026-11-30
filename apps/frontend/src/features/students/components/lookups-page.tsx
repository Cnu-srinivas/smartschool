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
  SwitchField,
  TextField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Can, usePermission } from "@/lib/permissions";

import { studentsApi, useLookups, useStudentMutation, type LookupKind } from "../api";
import { lookupFormSchema, type Lookup, type LookupFormValues } from "../schemas";

type Resource = "student_category" | "student_house" | "disable_reason";

const CONFIG: Record<
  LookupKind,
  { resource: Resource; title: string; description: string; withDescription: boolean }
> = {
  "student-categories": {
    resource: "student_category",
    title: "categories",
    description: "categories_description",
    withDescription: true,
  },
  "student-houses": {
    resource: "student_house",
    title: "houses",
    description: "houses_description",
    withDescription: true,
  },
  "disable-reasons": {
    resource: "disable_reason",
    title: "disable_reasons",
    description: "disable_reasons_description",
    withDescription: false,
  },
};

const EMPTY: LookupFormValues = { name: "", description: "", is_active: true };

/** Categories, houses and disable reasons share one CRUD screen. */
export function LookupsPage({ kind }: { kind: LookupKind }) {
  const t = useTranslations("students");
  const tc = useTranslations("common");
  const config = CONFIG[kind];
  const table = useDataTableState({ defaultSort: "name" });
  const query = useLookups(kind, table.params);
  const canEdit = usePermission(config.resource, "edit");
  const canDelete = usePermission(config.resource, "delete");
  const [editing, setEditing] = useState<Lookup | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<Lookup | null>(null);
  const save = useStudentMutation((v: { id?: number; body: LookupFormValues }) => {
    const body: Record<string, unknown> = { name: v.body.name, is_active: v.body.is_active };
    if (config.withDescription) body.description = v.body.description || null;
    return v.id ? studentsApi.updateLookup(kind, v.id, body) : studentsApi.createLookup(kind, body);
  });
  const remove = useStudentMutation((id: number) => studentsApi.deleteLookup(kind, id));
  const form = useForm<LookupFormValues>({
    resolver: zodResolver(lookupFormSchema),
    defaultValues: EMPTY,
  });

  useEffect(() => {
    if (editing === undefined) return;
    form.reset(
      editing
        ? {
            name: editing.name,
            description: editing.description ?? "",
            is_active: editing.is_active,
          }
        : EMPTY,
    );
  }, [editing, form]);

  const columns = useMemo<ColumnDef<Lookup>[]>(() => {
    const cols: ColumnDef<Lookup>[] = [
      { accessorKey: "name", header: t("name"), enableSorting: true, enableHiding: false },
    ];
    if (config.withDescription) cols.push({ accessorKey: "description", header: t("description") });
    cols.push(
      { accessorKey: "student_count", header: t("students_count") },
      {
        accessorKey: "is_active",
        header: t("status"),
        meta: { csv: (r) => (r.is_active ? t("active") : t("inactive")) },
        cell: ({ row }) => <StatusBadge status={row.original.is_active ? "active" : "inactive"} />,
      },
    );
    return cols;
  }, [t, config.withDescription]);

  return (
    <RequirePermission perm={`${config.resource}:view`}>
      <PageHeader
        title={t(config.title)}
        description={t(config.description)}
        actions={
          <Can perm={`${config.resource}:add`}>
            <Button onClick={() => setEditing(null)}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("add")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t(config.title)}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(r) => String(r.id)}
        exportFileName={kind}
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
                disabled: row.student_count > 0,
              },
            ]}
          />
        )}
      />
      <EntityFormDialog
        open={editing !== undefined}
        onOpenChange={(open) => !open && setEditing(undefined)}
        title={editing ? tc("edit") : t("add")}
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
              onError: (e) => applyServerErrors(e, form.setError, ["name", "description"]),
            },
          )
        }
      >
        <TextField control={form.control} name="name" label={t("name")} required />
        {config.withDescription ? (
          <TextareaField control={form.control} name="description" label={t("description")} />
        ) : null}
        <SwitchField control={form.control} name="is_active" label={t("active")} />
      </EntityFormDialog>
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_title", { name: deleting.name })}
          description={t("delete_lookup_hint")}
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
