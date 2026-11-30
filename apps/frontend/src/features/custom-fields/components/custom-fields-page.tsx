"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { Pencil, Plus, Power, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useForm, type UseFormSetError } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import {
  EntityFormDialog,
  NumberField,
  SelectField,
  SwitchField,
  TextField,
  TextareaField,
} from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { isApiError } from "@/lib/api-client";
import { Can, usePermission } from "@/lib/permissions";

import { customFieldsApi, useCustomFieldMutation, useCustomFields } from "../api";
import {
  CHOICE_TYPES,
  CUSTOM_FIELD_ENTITIES,
  CUSTOM_FIELD_TYPES,
  EMPTY_CUSTOM_FIELD,
  customFieldFormSchema,
  definitionBody,
  definitionToForm,
  type CustomFieldDefinition,
  type CustomFieldEntity,
  type CustomFieldFormValues,
} from "../schemas";

type EntityTab = "all" | CustomFieldEntity;

export function CustomFieldsPage() {
  const t = useTranslations("customFields");
  const table = useDataTableState({ defaultSort: "sort_order" });
  const [entity, setEntity] = useState<EntityTab>("all");
  const query = useCustomFields({
    ...table.params,
    entity: entity === "all" ? undefined : entity,
  });
  const canEdit = usePermission("custom_field", "edit");
  const canDelete = usePermission("custom_field", "delete");
  const [editing, setEditing] = useState<CustomFieldDefinition | null>(null);
  const [creating, setCreating] = useState(false);
  const [deleting, setDeleting] = useState<CustomFieldDefinition | null>(null);
  const toggle = useCustomFieldMutation((d: CustomFieldDefinition) =>
    customFieldsApi.update(d.id, { is_active: !d.is_active }),
  );
  const remove = useCustomFieldMutation((id: number) => customFieldsApi.remove(id));

  const columns = useMemo<ColumnDef<CustomFieldDefinition>[]>(
    () => [
      {
        id: "label",
        accessorKey: "label",
        header: t("label"),
        enableSorting: true,
        enableHiding: false,
        cell: ({ row }) => (
          <div className="min-w-0">
            <p className="font-medium">{row.original.label}</p>
            <p className="font-mono text-xs text-muted-foreground" dir="ltr">
              {row.original.key}
            </p>
          </div>
        ),
      },
      {
        id: "entity",
        accessorKey: "entity",
        header: t("entity"),
        enableSorting: true,
        meta: { csv: (r) => t(`entities.${r.entity}`) },
        cell: ({ row }) => t(`entities.${row.original.entity}`),
      },
      {
        id: "field_type",
        accessorKey: "field_type",
        header: t("field_type"),
        meta: { csv: (r) => t(`types.${r.field_type}`) },
        cell: ({ row }) => t(`types.${row.original.field_type}`),
      },
      {
        id: "flags",
        header: t("flags"),
        meta: {
          label: t("flags"),
          csv: (r) =>
            [
              r.is_required ? t("required") : null,
              r.visible_on_table ? t("on_tables") : null,
              r.visible_on_portal ? t("on_portal") : null,
            ]
              .filter(Boolean)
              .join(", "),
        },
        cell: ({ row }) => (
          <div className="flex flex-wrap gap-1">
            {row.original.is_required ? <Badge variant="secondary">{t("required")}</Badge> : null}
            {row.original.visible_on_table ? (
              <Badge variant="outline">{t("on_tables")}</Badge>
            ) : null}
            {row.original.visible_on_portal ? (
              <Badge variant="outline">{t("on_portal")}</Badge>
            ) : null}
          </div>
        ),
      },
      { id: "sort_order", accessorKey: "sort_order", header: t("order"), enableSorting: true },
      {
        id: "usage_count",
        accessorKey: "usage_count",
        header: t("usage"),
        cell: ({ row }) => t("usage_count", { count: row.original.usage_count ?? 0 }),
      },
      {
        id: "is_active",
        accessorKey: "is_active",
        header: t("status"),
        meta: { csv: (r) => (r.is_active ? t("active") : t("inactive")) },
        cell: ({ row }) => <StatusBadge status={row.original.is_active ? "active" : "inactive"} />,
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm="custom_field:view">
      <PageHeader
        title={t("title")}
        description={t("description")}
        actions={
          <Can perm="custom_field:add">
            <Button onClick={() => setCreating(true)}>
              <Plus aria-hidden />
              {t("add")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        exportFileName="custom-fields"
        toolbar={
          <Tabs
            value={entity}
            onValueChange={(v) => {
              setEntity(v as EntityTab);
              table.resetPage();
            }}
          >
            <TabsList>
              <TabsTrigger value="all">{t("all")}</TabsTrigger>
              {CUSTOM_FIELD_ENTITIES.map((e) => (
                <TabsTrigger key={e} value={e}>
                  {t(`entities.${e}`)}
                </TabsTrigger>
              ))}
            </TabsList>
          </Tabs>
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              { label: t("edit"), icon: Pencil, onSelect: () => setEditing(row), hidden: !canEdit },
              {
                label: row.is_active ? t("deactivate") : t("activate"),
                icon: Power,
                hidden: !canEdit,
                onSelect: () =>
                  toggle.mutate(row, {
                    onSuccess: () =>
                      toast.success(row.is_active ? t("deactivated") : t("activated")),
                  }),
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
      <DefinitionDialog
        open={creating || editing !== null}
        definition={editing}
        defaultEntity={entity === "all" ? "student" : entity}
        onOpenChange={(open) => {
          if (!open) {
            setCreating(false);
            setEditing(null);
          }
        }}
      />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("delete_title", { label: deleting?.label ?? "" })}
        description={t("delete_description")}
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

const SERVER_FIELDS = [
  "key",
  "label",
  "options",
  "pattern",
  "min_length",
  "max_length",
  "min_value",
  "max_value",
] as const;

type ServerField = (typeof SERVER_FIELDS)[number];

/** 422 field errors ("label", "validation.pattern", ...) onto the form fields. */
function applyDefinitionErrors(error: unknown, setError: UseFormSetError<CustomFieldFormValues>) {
  if (!isApiError(error)) return;
  for (const [field, message] of Object.entries(error.fieldErrors)) {
    const name = field.replace(/^validation\./, "");
    if ((SERVER_FIELDS as readonly string[]).includes(name)) {
      setError(name as ServerField, { type: "server", message });
    }
  }
}

export function DefinitionDialog({
  open,
  onOpenChange,
  definition,
  defaultEntity,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  definition: CustomFieldDefinition | null;
  defaultEntity: CustomFieldEntity;
}) {
  const t = useTranslations("customFields");
  const isEdit = definition !== null;
  const form = useForm<CustomFieldFormValues>({
    resolver: zodResolver(customFieldFormSchema),
    defaultValues: EMPTY_CUSTOM_FIELD,
  });
  const save = useCustomFieldMutation((body: Record<string, unknown>) =>
    definition ? customFieldsApi.update(definition.id, body) : customFieldsApi.create(body),
  );
  useEffect(() => {
    if (open) {
      form.reset(
        definition
          ? definitionToForm(definition)
          : { ...EMPTY_CUSTOM_FIELD, entity: defaultEntity },
      );
    }
  }, [open, definition, defaultEntity, form]);
  const type = form.watch("field_type");
  const c = form.control;

  return (
    <EntityFormDialog
      open={open}
      onOpenChange={onOpenChange}
      title={isEdit ? t("edit_title") : t("add_title")}
      description={isEdit ? t("immutable_hint") : undefined}
      form={form}
      pending={save.isPending}
      className="sm:max-w-2xl"
      onSubmit={(values) =>
        save.mutate(definitionBody(values, isEdit), {
          onSuccess: () => {
            toast.success(isEdit ? t("saved") : t("created"));
            onOpenChange(false);
          },
          onError: (error) => applyDefinitionErrors(error, form.setError),
        })
      }
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <SelectField
          control={c}
          name="entity"
          label={t("entity")}
          disabled={isEdit}
          options={CUSTOM_FIELD_ENTITIES.map((e) => ({ value: e, label: t(`entities.${e}`) }))}
        />
        <SelectField
          control={c}
          name="field_type"
          label={t("field_type")}
          disabled={isEdit}
          options={CUSTOM_FIELD_TYPES.map((v) => ({ value: v, label: t(`types.${v}`) }))}
        />
        <TextField control={c} name="label" label={t("label")} required />
        <TextField
          control={c}
          name="key"
          label={t("key")}
          disabled={isEdit}
          dir="ltr"
          description={isEdit ? undefined : t("key_hint")}
        />
        {CHOICE_TYPES.includes(type) ? (
          <TextareaField
            control={c}
            name="options"
            label={t("options")}
            description={t("options_hint")}
            required
            className="sm:col-span-2"
          />
        ) : null}
        {type === "text" || type === "textarea" ? (
          <>
            <TextField
              control={c}
              name="min_length"
              label={t("min_length")}
              inputMode="numeric"
              dir="ltr"
            />
            <TextField
              control={c}
              name="max_length"
              label={t("max_length")}
              inputMode="numeric"
              dir="ltr"
            />
          </>
        ) : null}
        {type === "text" ? (
          <TextField
            control={c}
            name="pattern"
            label={t("pattern")}
            description={t("pattern_hint")}
            dir="ltr"
            className="sm:col-span-2"
          />
        ) : null}
        {type === "number" ? (
          <>
            <TextField
              control={c}
              name="min_value"
              label={t("min_value")}
              inputMode="decimal"
              dir="ltr"
            />
            <TextField
              control={c}
              name="max_value"
              label={t("max_value")}
              inputMode="decimal"
              dir="ltr"
            />
          </>
        ) : null}
        <TextField control={c} name="help_text" label={t("help_text")} className="sm:col-span-2" />
        <NumberField control={c} name="sort_order" label={t("order")} min={0} max={10000} />
        <div className="hidden sm:block" />
        <SwitchField control={c} name="is_required" label={t("required")} />
        <SwitchField control={c} name="is_active" label={t("active")} />
        <SwitchField
          control={c}
          name="visible_on_table"
          label={t("on_tables")}
          description={t("on_tables_hint")}
        />
        <SwitchField
          control={c}
          name="visible_on_portal"
          label={t("on_portal")}
          description={t("on_portal_hint")}
        />
      </div>
    </EntityFormDialog>
  );
}
