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
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Can, useCan } from "@/lib/permissions";

import { frontOfficeApi, useFrontOfficeMutation, useLookups } from "../api";
import {
  LOOKUP_KINDS,
  lookupFormSchema,
  type Lookup,
  type LookupFormValues,
  type LookupKind,
} from "../schemas";

const EMPTY: LookupFormValues = { name: "", description: "", is_active: true };

/** Setup Front Office: visitor purposes, complaint types, sources, references. */
export function FrontOfficeSetupPage() {
  const t = useTranslations("frontOffice");
  return (
    <RequirePermission perm="front_office_setup:view">
      <PageHeader title={t("setup.title")} description={t("setup.description")} />
      <Tabs defaultValue="visitor-purposes" className="space-y-4">
        <TabsList className="flex-wrap">
          {LOOKUP_KINDS.map((kind) => (
            <TabsTrigger key={kind} value={kind}>
              {t(`setup.kinds.${kind}`)}
            </TabsTrigger>
          ))}
        </TabsList>
        {LOOKUP_KINDS.map((kind) => (
          <TabsContent key={kind} value={kind}>
            <LookupTab kind={kind} />
          </TabsContent>
        ))}
      </Tabs>
    </RequirePermission>
  );
}

function LookupTab({ kind }: { kind: LookupKind }) {
  const t = useTranslations("frontOffice");
  const tCommon = useTranslations("common");
  const can = useCan();
  const table = useDataTableState({ defaultSort: "name" });
  const query = useLookups(kind, table.params);
  const [editing, setEditing] = useState<Lookup | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<Lookup | null>(null);
  const remove = useFrontOfficeMutation((id: number) => frontOfficeApi.deleteLookup(kind, id));
  const label = t(`setup.kinds.${kind}`);

  const columns = useMemo<ColumnDef<Lookup>[]>(
    () => [
      { accessorKey: "name", header: t("name"), enableSorting: true, enableHiding: false },
      { accessorKey: "description", header: t("description") },
      {
        accessorKey: "usage_count",
        header: t("setup.usage"),
        cell: ({ row }) => <span className="tabular-nums">{row.original.usage_count}</span>,
      },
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
    <div className="space-y-3">
      <div className="flex justify-end">
        <Can perm="front_office_setup:add">
          <Button onClick={() => setEditing(null)}>
            <Plus data-icon="inline-start" aria-hidden />
            {t("setup.add", { kind: label })}
          </Button>
        </Can>
      </div>
      <DataTable
        label={label}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName={`front-office-${kind}`}
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: tCommon("edit"),
                icon: Pencil,
                onSelect: () => setEditing(row),
                hidden: !can("front_office_setup:edit"),
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setDeleting(row),
                hidden: !can("front_office_setup:delete"),
              },
            ]}
          />
        )}
      />
      <LookupDialog
        kind={kind}
        entity={editing}
        onClose={() => setEditing(undefined)}
        title={editing ? t("setup.edit", { kind: label }) : t("setup.add", { kind: label })}
      />
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_title", { name: deleting.name })}
          description={
            deleting.usage_count > 0
              ? t("setup.in_use", { count: deleting.usage_count })
              : t("delete_description")
          }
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
    </div>
  );
}

function LookupDialog({
  kind,
  entity,
  onClose,
  title,
}: {
  kind: LookupKind;
  /** undefined = closed, null = create. */
  entity: Lookup | null | undefined;
  onClose: () => void;
  title: string;
}) {
  const t = useTranslations("frontOffice");
  const open = entity !== undefined;
  const form = useForm<LookupFormValues>({
    resolver: zodResolver(lookupFormSchema),
    defaultValues: EMPTY,
  });
  const save = useFrontOfficeMutation((values: LookupFormValues) => {
    const body = { ...values, description: values.description || null };
    return entity
      ? frontOfficeApi.updateLookup(kind, entity.id, body)
      : frontOfficeApi.createLookup(kind, body);
  });
  useEffect(() => {
    if (open)
      form.reset(
        entity
          ? {
              name: entity.name,
              description: entity.description ?? "",
              is_active: entity.is_active,
            }
          : EMPTY,
      );
  }, [open, entity, form]);

  return (
    <EntityFormDialog
      open={open}
      onOpenChange={(next) => !next && onClose()}
      title={title}
      form={form}
      pending={save.isPending}
      onSubmit={(values) =>
        save.mutate(values, {
          onSuccess: () => {
            toast.success(entity ? t("saved") : t("created"));
            onClose();
          },
          onError: (error) => applyServerErrors(error, form.setError, ["name", "description"]),
        })
      }
    >
      <TextField control={form.control} name="name" label={t("name")} required />
      <TextareaField control={form.control} name="description" label={t("description")} />
      <SwitchField control={form.control} name="is_active" label={t("active")} />
    </EntityFormDialog>
  );
}
