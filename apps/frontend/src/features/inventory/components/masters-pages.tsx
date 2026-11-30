"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useForm, type FieldValues, type Path, type UseFormReturn } from "react-hook-form";
import { toast } from "sonner";
import type { z } from "zod";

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
import type { Page } from "@/lib/api-types";
import { Can, useCan } from "@/lib/permissions";

import { FilterSelect } from "@/features/library/components/common";

import { inventoryApi, useInventoryMutation, useMasters, type MasterKind } from "../api";
import {
  categoryFormSchema,
  emptyToNull,
  storeFormSchema,
  supplierFormSchema,
  type Category,
  type CategoryFormValues,
  type MasterListParams,
  type Store,
  type StoreFormValues,
  type Supplier,
  type SupplierFormValues,
} from "../schemas";

interface MasterRow {
  id: number;
  name: string;
  is_active: boolean;
}

interface MasterConfig<T extends MasterRow, F extends FieldValues> {
  kind: MasterKind;
  resource: "item_category" | "item_store" | "item_supplier";
  fetcher: (params: MasterListParams) => Promise<Page<T>>;
  schema: z.ZodType<F, F>;
  empty: F;
  toForm: (row: T) => F;
  toBody: (values: F) => Record<string, unknown>;
  fields: (form: UseFormReturn<F>) => ReactNode;
  columns: ColumnDef<T>[];
  serverFields: Path<F>[];
}

function perms(resource: MasterConfig<MasterRow, FieldValues>["resource"]) {
  return {
    view: `${resource}:view` as PermissionKey,
    add: `${resource}:add` as PermissionKey,
    edit: `${resource}:edit` as PermissionKey,
    delete: `${resource}:delete` as PermissionKey,
  };
}

/** List + create/edit dialog + delete for one inventory master. */
function MasterPage<T extends MasterRow, F extends FieldValues>({
  config,
}: {
  config: MasterConfig<T, F>;
}) {
  const t = useTranslations("inventory");
  const tCommon = useTranslations("common");
  const can = useCan();
  const p = perms(config.resource);
  const table = useDataTableState({ defaultSort: "name" });
  const [active, setActive] = useState<string | undefined>();
  const params = {
    ...table.params,
    is_active: active === undefined ? undefined : active === "active",
  };
  const query = useMasters(config.kind, params, config.fetcher);
  const [editing, setEditing] = useState<T | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<T | null>(null);
  const save = useInventoryMutation(
    ({ id, body }: { id: number | null; body: Record<string, unknown> }) =>
      id
        ? inventoryApi.updateMaster(config.kind, id, body)
        : inventoryApi.createMaster(config.kind, body),
  );
  const remove = useInventoryMutation((id: number) => inventoryApi.deleteMaster(config.kind, id));
  const form = useForm<F>({
    resolver: zodResolver(config.schema as never),
    defaultValues: config.empty as never,
  });
  useEffect(() => {
    if (editing !== undefined)
      form.reset((editing ? config.toForm(editing) : config.empty) as never);
  }, [editing, form, config]);

  const columns = useMemo<ColumnDef<T>[]>(
    () => [
      ...config.columns,
      {
        accessorKey: "is_active",
        header: t("status"),
        meta: { csv: (row: T) => (row.is_active ? t("active") : t("inactive")) },
        cell: ({ row }) => <StatusBadge status={row.original.is_active ? "active" : "inactive"} />,
      },
    ],
    [config.columns, t],
  );
  const k = (key: string) => t(`${config.kind}.${key}` as never);

  return (
    <RequirePermission perm={p.view}>
      <PageHeader
        title={k("title")}
        description={k("description")}
        actions={
          <Can perm={p.add}>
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
        exportFileName={`inventory-${config.kind}`}
        toolbar={
          <FilterSelect
            label={t("status")}
            value={active}
            onChange={(v) => {
              setActive(v);
              table.resetPage();
            }}
            options={[
              { value: "active", label: t("active") },
              { value: "inactive", label: t("inactive") },
            ]}
          />
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: tCommon("edit"),
                icon: Pencil,
                onSelect: () => setEditing(row),
                hidden: !can(p.edit),
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setDeleting(row),
                hidden: !can(p.delete),
              },
            ]}
          />
        )}
      />
      <EntityFormDialog
        open={editing !== undefined}
        onOpenChange={(open) => !open && setEditing(undefined)}
        title={editing ? k("edit_title") : k("create_title")}
        form={form}
        pending={save.isPending}
        onSubmit={(values) =>
          save.mutate(
            { id: editing?.id ?? null, body: config.toBody(values) },
            {
              onSuccess: () => {
                toast.success(editing ? t("saved") : t("created"));
                setEditing(undefined);
              },
              onError: (error) => applyServerErrors(error, form.setError, config.serverFields),
            },
          )
        }
      >
        {config.fields(form)}
      </EntityFormDialog>
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_title", { name: deleting.name })}
          description={k("delete_description")}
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

const dash = (value: string | null) => value ?? "—";

/* -------------------------------- Categories -------------------------------- */

export function CategoriesPage() {
  const t = useTranslations("inventory");
  const config = useMemo<MasterConfig<Category, CategoryFormValues>>(
    () => ({
      kind: "categories",
      resource: "item_category",
      fetcher: inventoryApi.categories,
      schema: categoryFormSchema,
      empty: { name: "", description: "", is_active: true },
      toForm: (row) => ({
        name: row.name,
        description: row.description ?? "",
        is_active: row.is_active,
      }),
      toBody: (v) => ({
        name: v.name,
        description: emptyToNull(v.description),
        is_active: v.is_active,
      }),
      serverFields: ["name", "description"],
      fields: (form) => (
        <>
          <TextField control={form.control} name="name" label={t("fields.name")} required />
          <TextareaField
            control={form.control}
            name="description"
            label={t("fields.description")}
          />
          <SwitchField control={form.control} name="is_active" label={t("active")} />
        </>
      ),
      columns: [
        { accessorKey: "name", header: t("fields.name"), enableSorting: true, enableHiding: false },
        {
          accessorKey: "description",
          header: t("fields.description"),
          cell: ({ row }) => dash(row.original.description),
        },
        {
          accessorKey: "item_count",
          header: t("categories.item_count"),
          meta: { cellClassName: "tabular-nums" },
        },
      ],
    }),
    [t],
  );
  return <MasterPage config={config} />;
}

/* ---------------------------------- Stores ---------------------------------- */

export function StoresPage() {
  const t = useTranslations("inventory");
  const config = useMemo<MasterConfig<Store, StoreFormValues>>(
    () => ({
      kind: "stores",
      resource: "item_store",
      fetcher: inventoryApi.stores,
      schema: storeFormSchema,
      empty: { name: "", code: "", description: "", is_active: true },
      toForm: (row) => ({
        name: row.name,
        code: row.code,
        description: row.description ?? "",
        is_active: row.is_active,
      }),
      toBody: (v) => ({
        name: v.name,
        code: v.code,
        description: emptyToNull(v.description),
        is_active: v.is_active,
      }),
      serverFields: ["name", "code", "description"],
      fields: (form) => (
        <>
          <TextField control={form.control} name="name" label={t("fields.name")} required />
          <TextField
            control={form.control}
            name="code"
            label={t("fields.code")}
            required
            dir="ltr"
          />
          <TextareaField
            control={form.control}
            name="description"
            label={t("fields.description")}
          />
          <SwitchField control={form.control} name="is_active" label={t("active")} />
        </>
      ),
      columns: [
        { accessorKey: "name", header: t("fields.name"), enableSorting: true, enableHiding: false },
        { accessorKey: "code", header: t("fields.code"), enableSorting: true },
        {
          accessorKey: "description",
          header: t("fields.description"),
          cell: ({ row }) => dash(row.original.description),
        },
      ],
    }),
    [t],
  );
  return <MasterPage config={config} />;
}

/* --------------------------------- Suppliers --------------------------------- */

export function SuppliersPage() {
  const t = useTranslations("inventory");
  const config = useMemo<MasterConfig<Supplier, SupplierFormValues>>(
    () => ({
      kind: "suppliers",
      resource: "item_supplier",
      fetcher: inventoryApi.suppliers,
      schema: supplierFormSchema,
      empty: {
        name: "",
        phone: "",
        email: "",
        address: "",
        contact_person_name: "",
        contact_person_phone: "",
        contact_person_email: "",
        description: "",
        is_active: true,
      },
      toForm: (row) => ({
        name: row.name,
        phone: row.phone ?? "",
        email: row.email ?? "",
        address: row.address ?? "",
        contact_person_name: row.contact_person_name ?? "",
        contact_person_phone: row.contact_person_phone ?? "",
        contact_person_email: row.contact_person_email ?? "",
        description: row.description ?? "",
        is_active: row.is_active,
      }),
      toBody: (v) => ({
        name: v.name,
        phone: emptyToNull(v.phone),
        email: emptyToNull(v.email),
        address: emptyToNull(v.address),
        contact_person_name: emptyToNull(v.contact_person_name),
        contact_person_phone: emptyToNull(v.contact_person_phone),
        contact_person_email: emptyToNull(v.contact_person_email),
        description: emptyToNull(v.description),
        is_active: v.is_active,
      }),
      serverFields: ["name", "phone", "email", "contact_person_email"],
      fields: (form) => (
        <>
          <TextField control={form.control} name="name" label={t("fields.name")} required />
          <div className="grid gap-4 sm:grid-cols-2">
            <TextField control={form.control} name="phone" label={t("fields.phone")} dir="ltr" />
            <TextField
              control={form.control}
              name="email"
              label={t("fields.email")}
              type="email"
              dir="ltr"
            />
            <TextField
              control={form.control}
              name="contact_person_name"
              label={t("suppliers.contact_name")}
            />
            <TextField
              control={form.control}
              name="contact_person_phone"
              label={t("suppliers.contact_phone")}
              dir="ltr"
            />
          </div>
          <TextField
            control={form.control}
            name="contact_person_email"
            label={t("suppliers.contact_email")}
            type="email"
            dir="ltr"
          />
          <TextareaField control={form.control} name="address" label={t("fields.address")} />
          <TextareaField
            control={form.control}
            name="description"
            label={t("fields.description")}
          />
          <SwitchField control={form.control} name="is_active" label={t("active")} />
        </>
      ),
      columns: [
        { accessorKey: "name", header: t("fields.name"), enableSorting: true, enableHiding: false },
        {
          accessorKey: "phone",
          header: t("fields.phone"),
          cell: ({ row }) => dash(row.original.phone),
        },
        {
          accessorKey: "email",
          header: t("fields.email"),
          cell: ({ row }) => dash(row.original.email),
        },
        {
          accessorKey: "contact_person_name",
          header: t("suppliers.contact_name"),
          cell: ({ row }) => dash(row.original.contact_person_name),
        },
      ],
    }),
    [t],
  );
  return <MasterPage config={config} />;
}
