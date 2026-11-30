"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import {
  Download,
  Paperclip,
  PackagePlus,
  Pencil,
  SlidersHorizontal,
  Undo2,
  X,
} from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import {
  DateField,
  DatePicker,
  EntityFormDialog,
  EntityFormSheet,
  MoneyField,
  NumberField,
  SelectField,
  TextField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";
import { Money } from "@/components/money";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { toIsoDate } from "@/lib/format";
import { Can, useCan } from "@/lib/permissions";

import { FilterSelect } from "@/features/library/components/common";

import {
  inventoryApi,
  useInventoryMutation,
  useLookups,
  useLowStock,
  useMovements,
  useStockEntries,
} from "../api";
import {
  adjustmentFormSchema,
  emptyToNull,
  signedQuantity,
  stockEntryFormSchema,
  type AdjustmentFormValues,
  type Item,
  type Movement,
  type MovementType,
  type StockEntry,
  type StockEntryFormValues,
} from "../schemas";
import { StockQuantity } from "./items-page";
import { ItemPickerField, LookupSelectField } from "./pickers";

const ATTACHMENT_ACCEPT = ".pdf,.jpg,.jpeg,.png,.webp,.doc,.docx,.xls,.xlsx";

export function StockPage() {
  const t = useTranslations("inventory");
  const [entryOpen, setEntryOpen] = useState(false);
  const [adjustOpen, setAdjustOpen] = useState(false);
  return (
    <RequirePermission perm="item_stock:view">
      <PageHeader
        title={t("stock.title")}
        description={t("stock.description")}
        actions={
          <>
            <Can perm="item_stock:edit">
              <Button variant="outline" onClick={() => setAdjustOpen(true)}>
                <SlidersHorizontal data-icon="inline-start" aria-hidden />
                {t("adjust.open")}
              </Button>
            </Can>
            <Can perm="item_stock:add">
              <Button onClick={() => setEntryOpen(true)}>
                <PackagePlus data-icon="inline-start" aria-hidden />
                {t("stock.create")}
              </Button>
            </Can>
          </>
        }
      />
      <Tabs defaultValue="entries" className="space-y-4">
        <TabsList>
          <TabsTrigger value="entries">{t("stock.entries")}</TabsTrigger>
          <TabsTrigger value="low">{t("stock.low_stock")}</TabsTrigger>
          <TabsTrigger value="ledger">{t("stock.ledger")}</TabsTrigger>
        </TabsList>
        <TabsContent value="entries">
          <EntriesTable />
        </TabsContent>
        <TabsContent value="low">
          <LowStockTable />
        </TabsContent>
        <TabsContent value="ledger">
          <LedgerTable />
        </TabsContent>
      </Tabs>
      <StockEntrySheet entry={entryOpen ? null : undefined} onClose={() => setEntryOpen(false)} />
      <AdjustDialog open={adjustOpen} onOpenChange={setAdjustOpen} />
    </RequirePermission>
  );
}

/* --------------------------------- Entries --------------------------------- */

function EntriesTable() {
  const t = useTranslations("inventory");
  const can = useCan();
  const table = useDataTableState({ defaultSort: "-entry_date" });
  const lookups = useLookups();
  const [storeId, setStoreId] = useState<number | undefined>();
  const [supplierId, setSupplierId] = useState<number | undefined>();
  const query = useStockEntries({ ...table.params, store_id: storeId, supplier_id: supplierId });
  const [editing, setEditing] = useState<StockEntry | undefined>();
  const [reversing, setReversing] = useState<StockEntry | null>(null);
  const [attachingTo, setAttachingTo] = useState<StockEntry | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const reverse = useInventoryMutation((id: number) => inventoryApi.reverseEntry(id));
  const attach = useInventoryMutation(({ id, file }: { id: number; file: File }) =>
    inventoryApi.uploadAttachment(id, file),
  );
  const detach = useInventoryMutation((id: number) => inventoryApi.removeAttachment(id));

  const columns = useMemo<ColumnDef<StockEntry>[]>(
    () => [
      {
        accessorKey: "entry_date",
        header: t("fields.date"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.entry_date} />,
      },
      {
        id: "item_name",
        accessorKey: "item_name",
        header: t("fields.item"),
        enableSorting: true,
        enableHiding: false,
        cell: ({ row }) => (
          <div className="min-w-0">
            <p className="font-medium">{row.original.item_name}</p>
            <p className="text-xs text-muted-foreground">{row.original.category_name}</p>
          </div>
        ),
      },
      { accessorKey: "store_name", header: t("fields.store") },
      {
        accessorKey: "supplier_name",
        header: t("fields.supplier"),
        cell: ({ row }) => row.original.supplier_name ?? "—",
      },
      {
        accessorKey: "quantity",
        header: t("fields.quantity"),
        enableSorting: true,
        meta: { cellClassName: "tabular-nums" },
        cell: ({ row }) => `${row.original.quantity} ${row.original.unit}`,
      },
      {
        accessorKey: "unit_price",
        header: t("fields.unit_price"),
        meta: { cellClassName: "text-end", headerClassName: "text-end" },
        cell: ({ row }) => <Money value={row.original.unit_price} />,
      },
      {
        accessorKey: "total_amount",
        header: t("fields.total"),
        enableSorting: true,
        meta: { cellClassName: "text-end", headerClassName: "text-end" },
        cell: ({ row }) => <Money value={row.original.total_amount} className="font-medium" />,
      },
      {
        accessorKey: "reference",
        header: t("fields.reference"),
        cell: ({ row }) => (
          <span className="flex items-center gap-1">
            {row.original.reference ?? "—"}
            {row.original.attachment_file_id ? (
              <Paperclip
                className="size-3 text-muted-foreground"
                aria-label={t("stock.has_attachment")}
              />
            ) : null}
          </span>
        ),
      },
    ],
    [t],
  );

  return (
    <>
      <DataTable
        label={t("stock.entries")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        searchPlaceholder={t("stock.search")}
        exportFileName="inventory-stock-entries"
        toolbar={
          <>
            <FilterSelect
              label={t("fields.store")}
              allLabel={t("all_stores")}
              value={storeId ? String(storeId) : undefined}
              onChange={(v) => {
                setStoreId(v ? Number(v) : undefined);
                table.resetPage();
              }}
              options={(lookups.data?.stores ?? []).map((s) => ({
                value: String(s.id),
                label: s.name,
              }))}
            />
            <FilterSelect
              label={t("fields.supplier")}
              allLabel={t("all_suppliers")}
              value={supplierId ? String(supplierId) : undefined}
              onChange={(v) => {
                setSupplierId(v ? Number(v) : undefined);
                table.resetPage();
              }}
              options={(lookups.data?.suppliers ?? []).map((s) => ({
                value: String(s.id),
                label: s.name,
              }))}
            />
          </>
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: t("stock.edit"),
                icon: Pencil,
                onSelect: () => setEditing(row),
                hidden: !can("item_stock:edit"),
              },
              {
                label: t("stock.download_attachment"),
                icon: Download,
                onSelect: () => void inventoryApi.downloadAttachment(row),
                hidden: !row.attachment_file_id,
              },
              {
                label: row.attachment_file_id ? t("stock.replace_attachment") : t("stock.attach"),
                icon: Paperclip,
                onSelect: () => {
                  setAttachingTo(row);
                  fileInput.current?.click();
                },
                hidden: row.attachment_file_id
                  ? !can("item_stock:edit")
                  : !can("item_stock:add") && !can("item_stock:edit"),
              },
              {
                label: t("stock.remove_attachment"),
                icon: X,
                onSelect: () =>
                  detach.mutate(row.id, {
                    onSuccess: () => toast.success(t("stock.attachment_removed")),
                  }),
                hidden: !row.attachment_file_id || !can("item_stock:edit"),
              },
              {
                label: t("stock.reverse"),
                icon: Undo2,
                destructive: true,
                onSelect: () => setReversing(row),
                hidden: !can("item_stock:delete"),
              },
            ]}
          />
        )}
      />
      <input
        ref={fileInput}
        type="file"
        accept={ATTACHMENT_ACCEPT}
        className="sr-only"
        tabIndex={-1}
        aria-hidden
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = "";
          if (!file || !attachingTo) return;
          attach.mutate(
            { id: attachingTo.id, file },
            { onSuccess: () => toast.success(t("stock.attachment_saved")) },
          );
          setAttachingTo(null);
        }}
      />
      <StockEntrySheet entry={editing} onClose={() => setEditing(undefined)} />
      {reversing ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setReversing(null)}
          title={t("stock.reverse_title", { item: reversing.item_name })}
          description={t("stock.reverse_description", {
            quantity: reversing.quantity,
            unit: reversing.unit,
          })}
          confirmLabel={t("stock.reverse")}
          destructive
          pending={reverse.isPending}
          onConfirm={() =>
            reverse.mutate(reversing.id, {
              onSuccess: () => {
                toast.success(t("stock.reversed"));
                setReversing(null);
              },
            })
          }
        />
      ) : null}
    </>
  );
}

function emptyEntry(): StockEntryFormValues {
  return {
    supplier_id: null,
    quantity: 1,
    unit_price: "",
    entry_date: toIsoDate(new Date()),
    reference: "",
    description: "",
  } as unknown as StockEntryFormValues;
}

/** Create (entry === null) or edit (entry) a stock-in entry; undefined = closed. */
export function StockEntrySheet({
  entry,
  onClose,
}: {
  entry: StockEntry | null | undefined;
  onClose: () => void;
}) {
  const t = useTranslations("inventory");
  const inputId = useId();
  const lookups = useLookups(entry !== undefined);
  const form = useForm<StockEntryFormValues>({
    resolver: zodResolver(stockEntryFormSchema),
    defaultValues: emptyEntry(),
  });
  const [file, setFile] = useState<File | null>(null);
  const storeId = useWatch({ control: form.control, name: "store_id" });
  const quantity = useWatch({ control: form.control, name: "quantity" });
  const unitPrice = useWatch({ control: form.control, name: "unit_price" });
  const save = useInventoryMutation(
    async ({ values, attachment }: { values: StockEntryFormValues; attachment: File | null }) => {
      const body = {
        supplier_id: values.supplier_id,
        unit_price: values.unit_price,
        entry_date: values.entry_date,
        reference: emptyToNull(values.reference),
        description: emptyToNull(values.description),
      };
      const saved = entry
        ? await inventoryApi.updateEntry(entry.id, body)
        : await inventoryApi.createEntry({
            ...body,
            item_id: values.item_id,
            store_id: values.store_id,
            quantity: values.quantity,
          });
      return attachment ? inventoryApi.uploadAttachment(saved.id, attachment) : saved;
    },
  );
  useEffect(() => {
    if (entry === undefined) return;
    setFile(null);
    form.reset(
      entry
        ? {
            item_id: entry.item_id,
            store_id: entry.store_id,
            supplier_id: entry.supplier_id,
            quantity: entry.quantity,
            unit_price: entry.unit_price,
            entry_date: entry.entry_date,
            reference: entry.reference ?? "",
            description: entry.description ?? "",
          }
        : emptyEntry(),
    );
  }, [entry, form]);
  const total =
    typeof quantity === "number" && unitPrice && !Number.isNaN(Number(unitPrice))
      ? (quantity * Number(unitPrice)).toFixed(2)
      : null;
  const editing = Boolean(entry);

  return (
    <EntityFormSheet
      open={entry !== undefined}
      onOpenChange={(open) => !open && onClose()}
      title={editing ? t("stock.edit_title") : t("stock.create_title")}
      description={editing ? t("stock.edit_hint") : t("stock.create_hint")}
      form={form}
      pending={save.isPending}
      onSubmit={(values) =>
        save.mutate(
          { values, attachment: file },
          {
            onSuccess: () => {
              toast.success(editing ? t("saved") : t("stock.created"));
              onClose();
            },
            onError: (error) =>
              applyServerErrors(error, form.setError, [
                "item_id",
                "store_id",
                "supplier_id",
                "quantity",
                "unit_price",
                "entry_date",
              ]),
          },
        )
      }
    >
      {editing ? (
        <p className="rounded-md border bg-muted/40 px-3 py-2 text-sm">
          {t("stock.fixed_fields", {
            item: entry?.item_name ?? "",
            store: entry?.store_name ?? "",
            quantity: entry?.quantity ?? 0,
            unit: entry?.unit ?? "",
          })}
        </p>
      ) : (
        <>
          <LookupSelectField
            control={form.control}
            name="store_id"
            label={t("fields.store")}
            options={lookups.data?.stores ?? []}
            required
          />
          <ItemPickerField control={form.control} name="item_id" storeId={storeId ?? null} />
          <NumberField
            control={form.control}
            name="quantity"
            label={t("fields.quantity")}
            min={1}
            required
          />
        </>
      )}
      <SelectField
        control={form.control}
        name="supplier_id"
        label={t("fields.supplier")}
        numeric
        options={(lookups.data?.suppliers ?? []).map((s) => ({
          value: String(s.id),
          label: s.name,
        }))}
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <MoneyField
          control={form.control}
          name="unit_price"
          label={t("fields.unit_price")}
          required
        />
        <DateField control={form.control} name="entry_date" label={t("fields.date")} required />
      </div>
      {total !== null && !editing ? (
        <p className="text-sm text-muted-foreground">
          {t("stock.total_preview")} <Money value={total} className="font-medium text-foreground" />
        </p>
      ) : null}
      <TextField
        control={form.control}
        name="reference"
        label={t("fields.reference")}
        description={t("stock.reference_hint")}
      />
      <TextareaField control={form.control} name="description" label={t("fields.description")} />
      <div className="space-y-1">
        <Label htmlFor={inputId}>{t("stock.attachment")}</Label>
        <input
          id={inputId}
          type="file"
          accept={ATTACHMENT_ACCEPT}
          className="block w-full text-sm file:me-3 file:rounded-md file:border file:bg-background file:px-3 file:py-1.5"
          onChange={(event) => setFile(event.target.files?.[0] ?? null)}
        />
        <p className="text-xs text-muted-foreground">
          {entry?.attachment_name
            ? t("stock.current_attachment", { name: entry.attachment_name })
            : t("stock.attachment_hint")}
        </p>
      </div>
    </EntityFormSheet>
  );
}

/* --------------------------------- Low stock --------------------------------- */

function LowStockTable() {
  const t = useTranslations("inventory");
  const table = useDataTableState({ defaultSort: "quantity" });
  const query = useLowStock(table.params);
  const columns = useMemo<ColumnDef<Item>[]>(
    () => [
      { accessorKey: "name", header: t("fields.name"), enableSorting: true, enableHiding: false },
      { accessorKey: "category_name", header: t("fields.category"), enableSorting: true },
      {
        accessorKey: "quantity",
        header: t("items.in_stock"),
        enableSorting: true,
        cell: ({ row }) => <StockQuantity item={row.original} />,
      },
      {
        accessorKey: "reorder_level",
        header: t("fields.reorder_level"),
        enableSorting: true,
        meta: { cellClassName: "tabular-nums" },
      },
    ],
    [t],
  );
  return (
    <DataTable
      label={t("stock.low_stock")}
      columns={columns}
      data={query.data}
      state={table}
      isLoading={query.isPending}
      isFetching={query.isFetching}
      error={query.error}
      onRetry={() => void query.refetch()}
      getRowId={(row) => String(row.id)}
      exportFileName="inventory-low-stock"
      emptyState={
        <p className="py-8 text-center text-sm text-muted-foreground">{t("stock.no_low_stock")}</p>
      }
    />
  );
}

/* ---------------------------------- Ledger ---------------------------------- */

const MOVEMENT_TONE: Record<MovementType, string> = {
  in: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-400",
  issue: "bg-sky-500/15 text-sky-700 dark:text-sky-400",
  return: "bg-violet-500/15 text-violet-700 dark:text-violet-400",
  adjustment: "bg-amber-500/15 text-amber-700 dark:text-amber-400",
};

function LedgerTable() {
  const t = useTranslations("inventory");
  const table = useDataTableState({ defaultSort: "-movement_date" });
  const [type, setType] = useState<MovementType | undefined>();
  const [from, setFrom] = useState<string | undefined>();
  const [to, setTo] = useState<string | undefined>();
  const query = useMovements({
    ...table.params,
    movement_type: type,
    date_from: from,
    date_to: to,
  });
  const columns = useMemo<ColumnDef<Movement>[]>(
    () => [
      {
        accessorKey: "movement_date",
        header: t("fields.date"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.movement_date} />,
      },
      { accessorKey: "item_name", header: t("fields.item"), enableHiding: false },
      { accessorKey: "store_name", header: t("fields.store") },
      {
        accessorKey: "movement_type",
        header: t("ledger.type"),
        meta: { csv: (row: Movement) => row.movement_type },
        cell: ({ row }) => (
          <Badge variant="secondary" className={MOVEMENT_TONE[row.original.movement_type]}>
            {t(`movement_types.${row.original.movement_type}`)}
          </Badge>
        ),
      },
      {
        accessorKey: "quantity",
        header: t("fields.quantity"),
        enableSorting: true,
        meta: { cellClassName: "tabular-nums text-end", headerClassName: "text-end" },
        cell: ({ row }) => (
          <span dir="ltr">
            {row.original.quantity > 0 ? `+${row.original.quantity}` : row.original.quantity}
          </span>
        ),
      },
      {
        accessorKey: "note",
        header: t("fields.note"),
        cell: ({ row }) => row.original.note ?? "—",
      },
      {
        accessorKey: "created_by",
        header: t("ledger.by"),
        cell: ({ row }) => row.original.created_by ?? "—",
      },
    ],
    [t],
  );
  return (
    <DataTable
      label={t("stock.ledger")}
      columns={columns}
      data={query.data}
      state={table}
      isLoading={query.isPending}
      isFetching={query.isFetching}
      error={query.error}
      onRetry={() => void query.refetch()}
      getRowId={(row) => String(row.id)}
      searchPlaceholder={t("ledger.search")}
      exportFileName="inventory-ledger"
      toolbar={
        <>
          <FilterSelect
            label={t("ledger.type")}
            value={type}
            onChange={(v) => {
              setType(v as MovementType | undefined);
              table.resetPage();
            }}
            options={(["in", "issue", "return", "adjustment"] as const).map((m) => ({
              value: m,
              label: t(`movement_types.${m}`),
            }))}
          />
          <DatePicker
            className="w-full sm:w-44"
            value={from ?? null}
            onChange={(v) => {
              setFrom(v ?? undefined);
              table.resetPage();
            }}
            placeholder={t("date_from")}
            aria-label={t("date_from")}
          />
          <DatePicker
            className="w-full sm:w-44"
            value={to ?? null}
            onChange={(v) => {
              setTo(v ?? undefined);
              table.resetPage();
            }}
            placeholder={t("date_to")}
            aria-label={t("date_to")}
          />
        </>
      }
    />
  );
}

/* -------------------------------- Adjustments -------------------------------- */

function emptyAdjustment(): AdjustmentFormValues {
  return {
    direction: "remove",
    quantity: 1,
    adjustment_date: toIsoDate(new Date()),
    reason: "",
  } as unknown as AdjustmentFormValues;
}

export function AdjustDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("inventory");
  const lookups = useLookups(open);
  const form = useForm<AdjustmentFormValues>({
    resolver: zodResolver(adjustmentFormSchema),
    defaultValues: emptyAdjustment(),
  });
  const storeId = useWatch({ control: form.control, name: "store_id" });
  const adjust = useInventoryMutation((body: Record<string, unknown>) => inventoryApi.adjust(body));
  useEffect(() => {
    if (open) form.reset(emptyAdjustment());
  }, [open, form]);
  return (
    <EntityFormDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("adjust.title")}
      description={t("adjust.description")}
      form={form}
      pending={adjust.isPending}
      submitLabel={t("adjust.submit")}
      onSubmit={(values) =>
        adjust.mutate(
          {
            item_id: values.item_id,
            store_id: values.store_id,
            quantity: signedQuantity(values),
            adjustment_date: values.adjustment_date,
            reason: values.reason.trim(),
          },
          {
            onSuccess: () => {
              toast.success(t("adjust.done"));
              onOpenChange(false);
            },
            onError: (error) =>
              applyServerErrors(error, form.setError, ["item_id", "store_id", "adjustment_date"]),
          },
        )
      }
    >
      <LookupSelectField
        control={form.control}
        name="store_id"
        label={t("fields.store")}
        options={lookups.data?.stores ?? []}
        required
      />
      <ItemPickerField control={form.control} name="item_id" storeId={storeId ?? null} />
      <div className="grid gap-4 sm:grid-cols-2">
        <SelectField
          control={form.control}
          name="direction"
          label={t("adjust.direction")}
          options={[
            { value: "remove", label: t("adjust.remove") },
            { value: "add", label: t("adjust.add") },
          ]}
        />
        <NumberField
          control={form.control}
          name="quantity"
          label={t("fields.quantity")}
          min={1}
          required
        />
      </div>
      <DateField control={form.control} name="adjustment_date" label={t("fields.date")} required />
      <TextareaField control={form.control} name="reason" label={t("adjust.reason")} required />
    </EntityFormDialog>
  );
}
