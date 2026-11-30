"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { Boxes, Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import {
  EntityFormDialog,
  NumberField,
  SelectField,
  SwitchField,
  TextField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Can, useCan } from "@/lib/permissions";

import { FilterSelect } from "@/features/library/components/common";

import { inventoryApi, useInventoryMutation, useItemStock, useItems, useLookups } from "../api";
import { emptyToNull, itemFormSchema, type Item, type ItemFormValues } from "../schemas";

export function StockQuantity({ item }: { item: Pick<Item, "quantity" | "unit" | "low_stock"> }) {
  const t = useTranslations("inventory");
  return (
    <span className="flex items-center gap-2 tabular-nums">
      {item.quantity} {item.unit}
      {item.low_stock ? <Badge variant="destructive">{t("items.low")}</Badge> : null}
    </span>
  );
}

export function ItemsPage() {
  const t = useTranslations("inventory");
  const tCommon = useTranslations("common");
  const can = useCan();
  const table = useDataTableState({ defaultSort: "name" });
  const [categoryId, setCategoryId] = useState<number | undefined>();
  const [lowOnly, setLowOnly] = useState(false);
  const query = useItems({
    ...table.params,
    category_id: categoryId,
    low_stock: lowOnly || undefined,
  });
  const lookups = useLookups();
  const [editing, setEditing] = useState<Item | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<Item | null>(null);
  const [stockOf, setStockOf] = useState<Item | null>(null);
  const remove = useInventoryMutation((id: number) => inventoryApi.deleteItem(id));

  const columns = useMemo<ColumnDef<Item>[]>(
    () => [
      { accessorKey: "name", header: t("fields.name"), enableSorting: true, enableHiding: false },
      { accessorKey: "category_name", header: t("fields.category"), enableSorting: true },
      {
        accessorKey: "quantity",
        header: t("items.in_stock"),
        enableSorting: true,
        meta: { csv: (row: Item) => row.quantity },
        cell: ({ row }) => <StockQuantity item={row.original} />,
      },
      {
        accessorKey: "reorder_level",
        header: t("fields.reorder_level"),
        enableSorting: true,
        meta: { cellClassName: "tabular-nums" },
        cell: ({ row }) => row.original.reorder_level || "—",
      },
      {
        accessorKey: "is_active",
        header: t("status"),
        meta: { csv: (row: Item) => (row.is_active ? t("active") : t("inactive")) },
        cell: ({ row }) => <StatusBadge status={row.original.is_active ? "active" : "inactive"} />,
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm="item:view">
      <PageHeader
        title={t("items.title")}
        description={t("items.description")}
        actions={
          <Can perm="item:add">
            <Button onClick={() => setEditing(null)}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("items.create")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("items.title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="inventory-items"
        toolbar={
          <>
            <FilterSelect
              label={t("fields.category")}
              allLabel={t("all_categories")}
              value={categoryId ? String(categoryId) : undefined}
              onChange={(v) => {
                setCategoryId(v ? Number(v) : undefined);
                table.resetPage();
              }}
              options={(lookups.data?.categories ?? []).map((c) => ({
                value: String(c.id),
                label: c.name,
              }))}
            />
            <div className="flex items-center gap-2">
              <Checkbox
                id="items-low-only"
                checked={lowOnly}
                onCheckedChange={(checked) => {
                  setLowOnly(checked === true);
                  table.resetPage();
                }}
              />
              <Label htmlFor="items-low-only">{t("items.low_only")}</Label>
            </div>
          </>
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              { label: t("items.stock_by_store"), icon: Boxes, onSelect: () => setStockOf(row) },
              {
                label: tCommon("edit"),
                icon: Pencil,
                onSelect: () => setEditing(row),
                hidden: !can("item:edit"),
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setDeleting(row),
                hidden: !can("item:delete"),
              },
            ]}
          />
        )}
      />
      <ItemFormDialog
        item={editing}
        categories={lookups.data?.categories ?? []}
        onClose={() => setEditing(undefined)}
      />
      <StoreStockSheet item={stockOf} onClose={() => setStockOf(null)} />
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_title", { name: deleting.name })}
          description={t("items.delete_description")}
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

const EMPTY_ITEM = {
  name: "",
  unit: "pcs",
  reorder_level: 0,
  description: "",
  is_active: true,
} as ItemFormValues;

function ItemFormDialog({
  item,
  categories,
  onClose,
}: {
  item: Item | null | undefined;
  categories: { id: number; name: string }[];
  onClose: () => void;
}) {
  const t = useTranslations("inventory");
  const form = useForm<ItemFormValues>({
    resolver: zodResolver(itemFormSchema),
    defaultValues: EMPTY_ITEM,
  });
  const save = useInventoryMutation(
    ({ id, body }: { id: number | null; body: Record<string, unknown> }) =>
      id ? inventoryApi.updateItem(id, body) : inventoryApi.createItem(body),
  );
  useEffect(() => {
    if (item !== undefined)
      form.reset(
        item
          ? {
              category_id: item.category_id,
              name: item.name,
              unit: item.unit,
              reorder_level: item.reorder_level,
              description: item.description ?? "",
              is_active: item.is_active,
            }
          : EMPTY_ITEM,
      );
  }, [item, form]);
  const options = categories.map((c) => ({ value: String(c.id), label: c.name }));
  if (item && !categories.some((c) => c.id === item.category_id))
    options.push({ value: String(item.category_id), label: item.category_name });
  return (
    <EntityFormDialog
      open={item !== undefined}
      onOpenChange={(open) => !open && onClose()}
      title={item ? t("items.edit_title") : t("items.create_title")}
      form={form}
      pending={save.isPending}
      onSubmit={(values) =>
        save.mutate(
          {
            id: item?.id ?? null,
            body: { ...values, description: emptyToNull(values.description) },
          },
          {
            onSuccess: () => {
              toast.success(item ? t("saved") : t("created"));
              onClose();
            },
            onError: (error) =>
              applyServerErrors(error, form.setError, ["category_id", "name", "unit"]),
          },
        )
      }
    >
      <SelectField
        control={form.control}
        name="category_id"
        label={t("fields.category")}
        options={options}
        numeric
        required
      />
      <TextField control={form.control} name="name" label={t("fields.name")} required />
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField
          control={form.control}
          name="unit"
          label={t("fields.unit")}
          description={t("items.unit_hint")}
          required
        />
        <NumberField
          control={form.control}
          name="reorder_level"
          label={t("fields.reorder_level")}
          description={t("items.reorder_hint")}
          min={0}
          required
        />
      </div>
      <TextareaField control={form.control} name="description" label={t("fields.description")} />
      <SwitchField control={form.control} name="is_active" label={t("active")} />
    </EntityFormDialog>
  );
}

function StoreStockSheet({ item, onClose }: { item: Item | null; onClose: () => void }) {
  const t = useTranslations("inventory");
  const query = useItemStock(item?.id ?? null);
  return (
    <Sheet open={item !== null} onOpenChange={(open) => !open && onClose()}>
      <SheetContent className="w-full sm:max-w-md">
        <SheetHeader>
          <SheetTitle>{item?.name}</SheetTitle>
          <SheetDescription>{t("items.stock_by_store")}</SheetDescription>
        </SheetHeader>
        <div className="px-4">
          {query.isPending ? (
            <Skeleton className="h-32 w-full" />
          ) : query.isError ? (
            <ErrorState error={query.error} onRetry={() => void query.refetch()} />
          ) : query.data.stores.length === 0 ? (
            <EmptyState title={t("items.no_stock")} />
          ) : (
            <Table aria-label={t("items.stock_by_store")}>
              <TableHeader>
                <TableRow>
                  <TableHead>{t("fields.store")}</TableHead>
                  <TableHead className="text-end">{t("fields.quantity")}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {query.data.stores.map((s) => (
                  <TableRow key={s.store_id}>
                    <TableCell>
                      {s.store_name}
                      <span className="ms-2 text-xs text-muted-foreground">{s.store_code}</span>
                    </TableCell>
                    <TableCell className="text-end tabular-nums">
                      {s.quantity} {query.data.unit}
                    </TableCell>
                  </TableRow>
                ))}
                <TableRow>
                  <TableCell className="font-medium">{t("items.total")}</TableCell>
                  <TableCell className="text-end font-medium tabular-nums">
                    {query.data.quantity} {query.data.unit}
                  </TableCell>
                </TableRow>
              </TableBody>
            </Table>
          )}
        </div>
      </SheetContent>
    </Sheet>
  );
}
