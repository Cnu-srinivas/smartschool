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
import { isApiError } from "@/lib/api-client";
import { Can, useCan } from "@/lib/permissions";

import { downloadsApi, useContentTypes, useDownloadsMutation, type ContentTypeBody } from "../api";
import { contentTypeFormSchema, type ContentType, type ContentTypeFormValues } from "../schemas";

const EMPTY: ContentTypeFormValues = { name: "", description: "", is_active: true };

export function ContentTypesPage() {
  const t = useTranslations("downloads");
  const tCommon = useTranslations("common");
  const can = useCan();
  const table = useDataTableState({ defaultSort: "name" });
  const query = useContentTypes(table.params);
  const [editing, setEditing] = useState<ContentType | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<ContentType | null>(null);
  const form = useForm<ContentTypeFormValues>({
    resolver: zodResolver(contentTypeFormSchema),
    defaultValues: EMPTY,
  });
  const save = useDownloadsMutation(({ id, body }: { id: number | null; body: ContentTypeBody }) =>
    id ? downloadsApi.updateType(id, body) : downloadsApi.createType(body),
  );
  const remove = useDownloadsMutation((id: number) => downloadsApi.deleteType(id));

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

  const columns = useMemo<ColumnDef<ContentType>[]>(
    () => [
      { accessorKey: "name", header: t("name"), enableSorting: true, enableHiding: false },
      { accessorKey: "description", header: t("description") },
      { accessorKey: "contents_count", header: t("contents_count") },
      {
        accessorKey: "is_active",
        header: t("status"),
        meta: {
          csv: (row: ContentType) => (row.is_active ? t("active") : t("inactive")),
        },
        cell: ({ row }) => <StatusBadge status={row.original.is_active ? "active" : "inactive"} />,
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm="content_type:view">
      <PageHeader
        title={t("content_types")}
        description={t("content_types_description")}
        actions={
          <Can perm="content_type:add">
            <Button onClick={() => setEditing(null)}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("add_content_type")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("content_types")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="content-types"
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: tCommon("edit"),
                icon: Pencil,
                onSelect: () => setEditing(row),
                hidden: !can("content_type:edit"),
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setDeleting(row),
                hidden: !can("content_type:delete"),
              },
            ]}
          />
        )}
      />
      <EntityFormDialog
        open={editing !== undefined}
        onOpenChange={(open) => !open && setEditing(undefined)}
        title={editing ? t("edit_content_type") : t("add_content_type")}
        form={form}
        pending={save.isPending}
        onSubmit={(values) =>
          save.mutate(
            {
              id: editing?.id ?? null,
              body: { ...values, description: values.description || null },
            },
            {
              onSuccess: () => {
                toast.success(editing ? t("saved") : t("created"));
                setEditing(undefined);
              },
              onError: (error) => {
                if (isApiError(error) && error.code === "name_taken")
                  form.setError("name", { message: error.message });
                else applyServerErrors(error, form.setError, ["name", "description"]);
              },
            },
          )
        }
      >
        <TextField control={form.control} name="name" label={t("name")} required />
        <TextareaField control={form.control} name="description" label={t("description")} />
        <SwitchField control={form.control} name="is_active" label={t("active")} />
      </EntityFormDialog>
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_type_title", { name: deleting.name })}
          description={t("delete_type_description")}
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
