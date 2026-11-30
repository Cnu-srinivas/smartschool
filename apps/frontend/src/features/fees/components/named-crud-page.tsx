"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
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
import type { PermissionKey } from "@/config/resources";
import type { ListParams, Page } from "@/lib/api-types";
import { Can, useCan } from "@/lib/permissions";

import { useFeesMutation } from "../api";
import { feeTypeFormSchema, type FeeTypeFormValues } from "../schemas";

export interface NamedEntity {
  id: number;
  name: string;
  code?: string;
  description: string | null;
  is_active: boolean;
}

export interface NamedCrudConfig<T extends NamedEntity> {
  /** i18n namespace holding title/description/created/updated/deleted/... keys. */
  namespace: "fees" | "finance";
  keyPrefix: string;
  queryKey: readonly unknown[];
  withCode?: boolean;
  perms: { view: PermissionKey; add: PermissionKey; edit: PermissionKey; delete: PermissionKey };
  list: (p: ListParams) => Promise<Page<T>>;
  create: (b: Record<string, unknown>) => Promise<T>;
  update: (id: number, b: Record<string, unknown>) => Promise<T>;
  remove: (id: number) => Promise<unknown>;
  exportFileName: string;
}

/** List + create/edit dialog + delete for simple "name/description/active" records. */
export function NamedCrudPage<T extends NamedEntity>(config: NamedCrudConfig<T>) {
  const t = useTranslations(config.namespace);
  const tf = useTranslations("fees");
  const tCommon = useTranslations("common");
  const k = (key: string) => t(`${config.keyPrefix}.${key}` as never);
  const table = useDataTableState({ defaultSort: "name" });
  const query = useQuery({
    queryKey: [...config.queryKey, table.params],
    queryFn: () => config.list(table.params),
    placeholderData: keepPreviousData,
  });
  const can = useCan();
  const [editing, setEditing] = useState<T | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<T | null>(null);
  const save = useFeesMutation(
    ({ id, body }: { id: number | null; body: Record<string, unknown> }) =>
      id ? config.update(id, body) : config.create(body),
  );
  const remove = useFeesMutation((id: number) => config.remove(id));

  const columns = useMemo<ColumnDef<T>[]>(
    () => [
      { accessorKey: "name", header: tf("name"), enableSorting: true, enableHiding: false },
      ...(config.withCode
        ? [{ accessorKey: "code", header: tf("code"), enableSorting: true } as ColumnDef<T>]
        : []),
      { accessorKey: "description", header: tf("description") },
      {
        accessorKey: "is_active",
        header: tf("status"),
        meta: { csv: (row: T) => (row.is_active ? tf("active") : tf("inactive")) },
        cell: ({ row }) => <StatusBadge status={row.original.is_active ? "active" : "inactive"} />,
      },
    ],
    [tf, config.withCode],
  );

  return (
    <RequirePermission perm={config.perms.view}>
      <PageHeader
        title={k("title")}
        description={k("description")}
        actions={
          <Can perm={config.perms.add}>
            <Button onClick={() => setEditing(null)}>
              <Plus data-icon="inline-start" aria-hidden />
              {k("create")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={k("title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName={config.exportFileName}
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: tCommon("edit"),
                icon: Pencil,
                onSelect: () => setEditing(row),
                hidden: !can(config.perms.edit),
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setDeleting(row),
                hidden: !can(config.perms.delete),
              },
            ]}
          />
        )}
      />
      <NamedFormDialog
        open={editing !== undefined}
        entity={editing ?? null}
        withCode={Boolean(config.withCode)}
        title={editing ? k("edit_title") : k("create_title")}
        pending={save.isPending}
        onOpenChange={(open) => !open && setEditing(undefined)}
        onSubmit={(values, setError) =>
          save.mutate(
            {
              id: editing?.id ?? null,
              body: {
                ...values,
                description: values.description || null,
                ...(config.withCode ? {} : { code: undefined }),
              },
            },
            {
              onSuccess: () => {
                toast.success(editing ? tf("saved") : tf("created"));
                setEditing(undefined);
              },
              onError: (error) =>
                applyServerErrors(error, setError, ["name", "code", "description"]),
            },
          )
        }
      />
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={tf("delete_title", { name: deleting.name })}
          description={tf("delete_description")}
          confirmLabel={tCommon("delete")}
          destructive
          pending={remove.isPending}
          onConfirm={() =>
            remove.mutate(deleting.id, {
              onSuccess: () => {
                toast.success(tf("deleted"));
                setDeleting(null);
              },
            })
          }
        />
      ) : null}
    </RequirePermission>
  );
}

const EMPTY: FeeTypeFormValues = { name: "", code: "", description: "", is_active: true };
const namedOnly = feeTypeFormSchema.extend({ code: z.string() });

function NamedFormDialog({
  open,
  entity,
  withCode,
  title,
  pending,
  onOpenChange,
  onSubmit,
}: {
  open: boolean;
  entity: NamedEntity | null;
  withCode: boolean;
  title: string;
  pending: boolean;
  onOpenChange: (open: boolean) => void;
  onSubmit: (
    values: FeeTypeFormValues,
    setError: ReturnType<typeof useForm<FeeTypeFormValues>>["setError"],
  ) => void;
}) {
  const t = useTranslations("fees");
  const form = useForm<FeeTypeFormValues>({
    resolver: zodResolver(withCode ? feeTypeFormSchema : namedOnly),
    defaultValues: EMPTY,
  });
  useEffect(() => {
    if (open)
      form.reset(
        entity
          ? {
              name: entity.name,
              code: entity.code ?? "",
              description: entity.description ?? "",
              is_active: entity.is_active,
            }
          : EMPTY,
      );
  }, [open, entity, form]);
  return (
    <EntityFormDialog
      open={open}
      onOpenChange={onOpenChange}
      title={title}
      form={form}
      pending={pending}
      onSubmit={(values) => onSubmit(values, form.setError)}
    >
      <TextField control={form.control} name="name" label={t("name")} required />
      {withCode ? (
        <TextField
          control={form.control}
          name="code"
          label={t("code")}
          description={t("code_hint")}
          required
        />
      ) : null}
      <TextareaField control={form.control} name="description" label={t("description")} />
      <SwitchField control={form.control} name="is_active" label={t("active")} />
    </EntityFormDialog>
  );
}
