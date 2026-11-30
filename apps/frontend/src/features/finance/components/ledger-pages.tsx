"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { Paperclip, Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import {
  DateField,
  DatePicker,
  EntityFormSheet,
  MoneyField,
  SelectField,
  TextField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";
import { Money } from "@/components/money";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NamedCrudPage } from "@/features/fees/components/named-crud-page";
import { FilterSelect } from "@/features/fees/components/filters";
import { Can, useCan } from "@/lib/permissions";

import {
  financeApi,
  financeKeys,
  openAttachment,
  useEntries,
  useFinanceMutation,
  useHeads,
  type EntryListParams,
} from "../api";
import { entryFormSchema, type Entry, type EntryFormValues, type LedgerKind } from "../schemas";

const PERMS = {
  income: {
    view: "income:view",
    add: "income:add",
    edit: "income:edit",
    delete: "income:delete",
    search: "search_income:view",
    headView: "income_head:view",
    headAdd: "income_head:add",
    headEdit: "income_head:edit",
    headDelete: "income_head:delete",
  },
  expense: {
    view: "expense:view",
    add: "expense:add",
    edit: "expense:edit",
    delete: "expense:delete",
    search: "search_expense:view",
    headView: "expense_head:view",
    headAdd: "expense_head:add",
    headEdit: "expense_head:edit",
    headDelete: "expense_head:delete",
  },
} as const;

export function HeadsPage({ kind }: { kind: LedgerKind }) {
  const p = PERMS[kind];
  return (
    <NamedCrudPage
      namespace="finance"
      keyPrefix={`${kind}_heads`}
      queryKey={financeKeys.heads(kind, {})}
      perms={{ view: p.headView, add: p.headAdd, edit: p.headEdit, delete: p.headDelete }}
      list={(params) => financeApi.heads(kind, params)}
      create={(b) => financeApi.createHead(kind, b)}
      update={(id, b) => financeApi.updateHead(kind, id, b)}
      remove={(id) => financeApi.deleteHead(kind, id)}
      exportFileName={`${kind}-heads`}
    />
  );
}

/** `mode="manage"`: add/edit/delete (income:view); `mode="search"`: filters only. */
export function EntriesPage({ kind, mode }: { kind: LedgerKind; mode: "manage" | "search" }) {
  const t = useTranslations("finance");
  const tCommon = useTranslations("common");
  const p = PERMS[kind];
  const table = useDataTableState({ defaultSort: "-entry_date" });
  const [filters, setFilters] = useState<
    Pick<EntryListParams, "head_id" | "date_from" | "date_to">
  >({});
  const query = useEntries(kind, { ...table.params, ...filters });
  const heads = useHeads(kind, { size: 200, sort: "name" });
  const can = useCan();
  const [editing, setEditing] = useState<Entry | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<Entry | null>(null);
  const remove = useFinanceMutation((id: number) => financeApi.deleteEntry(kind, id));
  const setFilter = (patch: Partial<EntryListParams>) => {
    setFilters((f) => ({ ...f, ...patch }));
    table.resetPage();
  };

  const columns = useMemo<ColumnDef<Entry>[]>(
    () => [
      {
        accessorKey: "entry_date",
        header: t("date"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.entry_date} />,
      },
      { accessorKey: "name", header: t("name"), enableSorting: true, enableHiding: false },
      { accessorKey: "head_name", header: t("head") },
      { accessorKey: "invoice_no", header: t("invoice_no") },
      {
        accessorKey: "amount",
        header: t("amount"),
        enableSorting: true,
        cell: ({ row }) => <Money value={row.original.amount} />,
      },
      {
        id: "attachment",
        header: t("attachment"),
        meta: { csv: (row) => row.attachment_name ?? "" },
        cell: ({ row }) =>
          row.original.attachment_file_id ? (
            <Button
              variant="link"
              size="sm"
              className="h-auto p-0"
              onClick={() => void openAttachment(kind, row.original.id)}
            >
              <Paperclip data-icon="inline-start" aria-hidden />
              {row.original.attachment_name}
            </Button>
          ) : null,
      },
    ],
    [t, kind],
  );

  const title = t(`${kind}_${mode}.title`);
  return (
    <RequirePermission perm={mode === "manage" ? p.view : [p.search, p.view]}>
      <PageHeader
        title={title}
        description={t(`${kind}_${mode}.description`)}
        actions={
          mode === "manage" ? (
            <Can perm={p.add}>
              <Button onClick={() => setEditing(null)}>
                <Plus data-icon="inline-start" aria-hidden />
                {t(`${kind}_manage.create`)}
              </Button>
            </Can>
          ) : null
        }
      />
      <p className="pb-2 text-sm text-muted-foreground" aria-live="polite">
        {t("filtered_total")}:{" "}
        <Money value={query.data?.total_amount ?? "0.00"} className="font-semibold" />
      </p>
      <DataTable
        label={title}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName={`${kind}-entries`}
        toolbar={
          <>
            <FilterSelect
              label={t("head")}
              value={filters.head_id ? String(filters.head_id) : undefined}
              onChange={(v) => setFilter({ head_id: v ? Number(v) : undefined })}
              options={(heads.data?.items ?? []).map((h) => ({
                value: String(h.id),
                label: h.name,
              }))}
            />
            <DatePicker
              value={filters.date_from ?? null}
              onChange={(v) => setFilter({ date_from: v ?? undefined })}
              placeholder={t("date_from")}
            />
            <DatePicker
              value={filters.date_to ?? null}
              onChange={(v) => setFilter({ date_to: v ?? undefined })}
              placeholder={t("date_to")}
            />
          </>
        }
        rowActions={
          mode === "manage"
            ? (row) => (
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
              )
            : undefined
        }
      />
      {mode === "manage" ? (
        <EntryForm
          kind={kind}
          open={editing !== undefined}
          entry={editing ?? null}
          onOpenChange={(open) => !open && setEditing(undefined)}
        />
      ) : null}
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_title", { name: deleting.name })}
          description={t("delete_description")}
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

const EMPTY: EntryFormValues = {
  head_id: 0,
  name: "",
  invoice_no: "",
  entry_date: "",
  amount: "",
  note: "",
  attachment_file_id: null,
};

function EntryForm({
  kind,
  open,
  entry,
  onOpenChange,
}: {
  kind: LedgerKind;
  open: boolean;
  entry: Entry | null;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("finance");
  const heads = useHeads(kind, { size: 200, sort: "name", is_active: true });
  const [fileName, setFileName] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const form = useForm<EntryFormValues>({
    resolver: zodResolver(entryFormSchema),
    defaultValues: EMPTY,
  });
  const save = useFinanceMutation((values: EntryFormValues) => {
    const body = {
      ...values,
      invoice_no: values.invoice_no || null,
      note: values.note || null,
    };
    return entry
      ? financeApi.updateEntry(kind, entry.id, body)
      : financeApi.createEntry(kind, body);
  });
  useEffect(() => {
    if (open) {
      form.reset(
        entry
          ? {
              head_id: entry.head_id,
              name: entry.name,
              invoice_no: entry.invoice_no ?? "",
              entry_date: entry.entry_date,
              amount: entry.amount,
              note: entry.note ?? "",
              attachment_file_id: entry.attachment_file_id,
            }
          : EMPTY,
      );
      setFileName(entry?.attachment_name ?? null);
    }
  }, [open, entry, form]);

  return (
    <EntityFormSheet
      open={open}
      onOpenChange={onOpenChange}
      title={entry ? t(`${kind}_manage.edit_title`) : t(`${kind}_manage.create_title`)}
      form={form}
      pending={save.isPending || uploading}
      onSubmit={(values) =>
        save.mutate(values, {
          onSuccess: () => {
            toast.success(entry ? t("saved") : t("created"));
            onOpenChange(false);
          },
          onError: (error) =>
            applyServerErrors(error, form.setError, ["head_id", "name", "amount", "entry_date"]),
        })
      }
    >
      <SelectField
        control={form.control}
        name="head_id"
        label={t("head")}
        numeric
        required
        options={(heads.data?.items ?? []).map((h) => ({ value: String(h.id), label: h.name }))}
      />
      <TextField control={form.control} name="name" label={t("name")} required />
      <div className="grid gap-4 sm:grid-cols-2">
        <DateField control={form.control} name="entry_date" label={t("date")} required />
        <MoneyField control={form.control} name="amount" label={t("amount")} required />
      </div>
      <TextField control={form.control} name="invoice_no" label={t("invoice_no")} />
      <TextareaField control={form.control} name="note" label={t("note")} />
      <Controller
        control={form.control}
        name="attachment_file_id"
        render={({ field }) => (
          <div className="space-y-2">
            <Label htmlFor={`${kind}-attachment`}>{t("attachment")}</Label>
            <Input
              id={`${kind}-attachment`}
              type="file"
              accept=".pdf,.jpg,.jpeg,.png,.webp,.doc,.docx,.xls,.xlsx,.csv"
              disabled={uploading}
              onChange={async (e) => {
                const file = e.target.files?.[0];
                if (!file) return;
                setUploading(true);
                try {
                  const uploaded = await financeApi.upload(kind, file);
                  field.onChange(uploaded.file_id);
                  setFileName(uploaded.original_name);
                  toast.success(t("uploaded"));
                } finally {
                  setUploading(false);
                }
              }}
            />
            {fileName ? (
              <div className="flex items-center gap-2 text-sm text-muted-foreground">
                <Paperclip className="size-4" aria-hidden />
                {fileName}
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    field.onChange(null);
                    setFileName(null);
                  }}
                >
                  {t("remove_attachment")}
                </Button>
              </div>
            ) : null}
          </div>
        )}
      />
    </EntityFormSheet>
  );
}
