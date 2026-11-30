"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { Ban, CornerDownLeft, PackageMinus } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import {
  DateField,
  EntityFormDialog,
  NumberField,
  SelectField,
  TextField,
  applyServerErrors,
} from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { toIsoDate } from "@/lib/format";
import { Can, useCan } from "@/lib/permissions";

import { FilterSelect } from "@/features/library/components/common";

import { inventoryApi, useInventoryMutation, useIssues, useLookups } from "../api";
import {
  emptyToNull,
  issueFormSchema,
  returnFormSchema,
  type Issue,
  type IssueFormValues,
  type IssueStatus,
  type RecipientType,
  type ReturnFormValues,
} from "../schemas";
import { ItemPickerField, LookupSelectField, RecipientPickerField } from "./pickers";

type StatusFilter = IssueStatus | "overdue";

export function IssueStatusBadge({
  issue,
}: {
  issue: Pick<Issue, "status" | "overdue" | "returned_quantity">;
}) {
  const t = useTranslations("inventory.issue_status");
  if (issue.status === "issued" && issue.overdue)
    return <StatusBadge status="overdue" label={t("overdue")} tone="danger" />;
  if (issue.status === "issued" && issue.returned_quantity > 0)
    return <StatusBadge status="partial" label={t("partial")} tone="warning" />;
  const tone =
    issue.status === "issued" ? "info" : issue.status === "returned" ? "success" : "neutral";
  return <StatusBadge status={issue.status} label={t(issue.status)} tone={tone} />;
}

export function IssuesPage() {
  const t = useTranslations("inventory");
  const can = useCan();
  const table = useDataTableState({ defaultSort: "-issued_on" });
  const [status, setStatus] = useState<StatusFilter | undefined>("issued");
  const [recipientType, setRecipientType] = useState<RecipientType | undefined>();
  const query = useIssues({
    ...table.params,
    status: status === "overdue" ? "issued" : status,
    overdue: status === "overdue" ? true : undefined,
    recipient_type: recipientType,
  });
  const [issuing, setIssuing] = useState(false);
  const [returning, setReturning] = useState<Issue | null>(null);
  const [cancelling, setCancelling] = useState<Issue | null>(null);
  const cancel = useInventoryMutation((id: number) => inventoryApi.cancelIssue(id));

  const columns = useMemo<ColumnDef<Issue>[]>(
    () => [
      {
        accessorKey: "issued_on",
        header: t("fields.issued_on"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.issued_on} />,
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
            <p className="text-xs text-muted-foreground">
              {row.original.category_name} · {row.original.store_name}
            </p>
          </div>
        ),
      },
      {
        id: "recipient",
        header: t("issues.issued_to"),
        meta: { csv: (row: Issue) => `${row.recipient_name} (${row.recipient_type})` },
        cell: ({ row }) => (
          <div className="min-w-0">
            <p>{row.original.recipient_name}</p>
            <p className="text-xs text-muted-foreground">
              {t(`recipient_types.${row.original.recipient_type}`)}
            </p>
          </div>
        ),
      },
      {
        accessorKey: "quantity",
        header: t("fields.quantity"),
        enableSorting: true,
        meta: { cellClassName: "tabular-nums" },
        cell: ({ row }) => (
          <span>
            {row.original.quantity} {row.original.unit}
            {row.original.returned_quantity > 0 ? (
              <span className="block text-xs text-muted-foreground">
                {t("issues.returned_count", { count: row.original.returned_quantity })}
              </span>
            ) : null}
          </span>
        ),
      },
      {
        accessorKey: "expected_return_on",
        header: t("fields.expected_return_on"),
        enableSorting: true,
        cell: ({ row }) =>
          row.original.expected_return_on ? (
            <DateText value={row.original.expected_return_on} />
          ) : (
            "—"
          ),
      },
      {
        accessorKey: "returned_on",
        header: t("fields.returned_on"),
        cell: ({ row }) =>
          row.original.returned_on ? <DateText value={row.original.returned_on} /> : "—",
      },
      {
        accessorKey: "status",
        header: t("status"),
        enableSorting: true,
        meta: { csv: (row: Issue) => row.status },
        cell: ({ row }) => <IssueStatusBadge issue={row.original} />,
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm="issue_item:view">
      <PageHeader
        title={t("issues.title")}
        description={t("issues.description")}
        actions={
          <Can perm="issue_item:add">
            <Button onClick={() => setIssuing(true)}>
              <PackageMinus data-icon="inline-start" aria-hidden />
              {t("issues.create")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("issues.title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        searchPlaceholder={t("issues.search")}
        exportFileName="inventory-issues"
        toolbar={
          <>
            <FilterSelect
              label={t("status")}
              allLabel={t("issues.all")}
              value={status}
              onChange={(v) => {
                setStatus(v as StatusFilter | undefined);
                table.resetPage();
              }}
              options={[
                { value: "issued", label: t("issue_status.issued") },
                { value: "overdue", label: t("issue_status.overdue") },
                { value: "returned", label: t("issue_status.returned") },
                { value: "cancelled", label: t("issue_status.cancelled") },
              ]}
            />
            <FilterSelect
              label={t("issues.recipient_type")}
              value={recipientType}
              onChange={(v) => {
                setRecipientType(v as RecipientType | undefined);
                table.resetPage();
              }}
              options={(["staff", "student", "department"] as const).map((r) => ({
                value: r,
                label: t(`recipient_types.${r}`),
              }))}
            />
          </>
        }
        rowActions={(row) =>
          row.status === "issued" ? (
            <RowActions
              actions={[
                {
                  label: t("issues.return"),
                  icon: CornerDownLeft,
                  onSelect: () => setReturning(row),
                  hidden: !can("issue_item:edit"),
                },
                {
                  label: t("issues.cancel"),
                  icon: Ban,
                  destructive: true,
                  onSelect: () => setCancelling(row),
                  hidden: !can("issue_item:delete") || row.returned_quantity > 0,
                },
              ]}
            />
          ) : null
        }
      />
      <IssueItemDialog open={issuing} onOpenChange={setIssuing} />
      <ReturnItemDialog issue={returning} onClose={() => setReturning(null)} />
      {cancelling ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setCancelling(null)}
          title={t("issues.cancel_title", { item: cancelling.item_name })}
          description={t("issues.cancel_description")}
          confirmLabel={t("issues.cancel")}
          destructive
          pending={cancel.isPending}
          onConfirm={() =>
            cancel.mutate(cancelling.id, {
              onSuccess: () => {
                toast.success(t("issues.cancelled"));
                setCancelling(null);
              },
            })
          }
        />
      ) : null}
    </RequirePermission>
  );
}

function emptyIssue(): IssueFormValues {
  return {
    quantity: 1,
    recipient_type: "staff",
    issued_on: toIsoDate(new Date()),
    expected_return_on: null,
    note: "",
  } as unknown as IssueFormValues;
}

export function IssueItemDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("inventory");
  const lookups = useLookups(open);
  const form = useForm<IssueFormValues>({
    resolver: zodResolver(issueFormSchema),
    defaultValues: emptyIssue(),
  });
  const storeId = useWatch({ control: form.control, name: "store_id" });
  const kind = useWatch({ control: form.control, name: "recipient_type" });
  const issue = useInventoryMutation((body: Record<string, unknown>) =>
    inventoryApi.createIssue(body),
  );
  useEffect(() => {
    if (open) form.reset(emptyIssue());
  }, [open, form]);
  useEffect(() => {
    // A different recipient kind means a different id space.
    form.resetField("recipient_id");
  }, [kind, form]);
  return (
    <EntityFormDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("issues.create_title")}
      description={t("issues.create_hint")}
      form={form}
      pending={issue.isPending}
      submitLabel={t("issues.create")}
      onSubmit={(values) =>
        issue.mutate(
          { ...values, note: emptyToNull(values.note) },
          {
            onSuccess: (saved) => {
              toast.success(
                t("issues.done", {
                  quantity: saved.quantity,
                  unit: saved.unit,
                  item: saved.item_name,
                  name: saved.recipient_name,
                }),
              );
              onOpenChange(false);
            },
            onError: (error) =>
              applyServerErrors(error, form.setError, [
                "item_id",
                "store_id",
                "quantity",
                "recipient_id",
                "issued_on",
                "expected_return_on",
              ]),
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
      <ItemPickerField
        control={form.control}
        name="item_id"
        storeId={storeId ?? null}
        inStockOnly
        disabled={!storeId}
      />
      <NumberField
        control={form.control}
        name="quantity"
        label={t("fields.quantity")}
        min={1}
        required
      />
      <SelectField
        control={form.control}
        name="recipient_type"
        label={t("issues.recipient_type")}
        options={(["staff", "student", "department"] as const).map((r) => ({
          value: r,
          label: t(`recipient_types.${r}`),
        }))}
      />
      <RecipientPickerField control={form.control} name="recipient_id" kind={kind ?? "staff"} />
      <div className="grid gap-4 sm:grid-cols-2">
        <DateField control={form.control} name="issued_on" label={t("fields.issued_on")} required />
        <DateField
          control={form.control}
          name="expected_return_on"
          label={t("fields.expected_return_on")}
        />
      </div>
      <TextField control={form.control} name="note" label={t("fields.note")} />
    </EntityFormDialog>
  );
}

function ReturnItemDialog({ issue, onClose }: { issue: Issue | null; onClose: () => void }) {
  const t = useTranslations("inventory");
  const form = useForm<ReturnFormValues>({ resolver: zodResolver(returnFormSchema) });
  const save = useInventoryMutation(({ id, body }: { id: number; body: Record<string, unknown> }) =>
    inventoryApi.returnIssue(id, body),
  );
  useEffect(() => {
    if (issue) form.reset({ quantity: issue.outstanding, returned_on: null, note: "" });
  }, [issue, form]);
  return (
    <EntityFormDialog
      open={issue !== null}
      onOpenChange={(open) => !open && onClose()}
      title={t("issues.return_title")}
      description={
        issue
          ? t("issues.return_hint", {
              item: issue.item_name,
              outstanding: issue.outstanding,
              unit: issue.unit,
            })
          : undefined
      }
      form={form}
      pending={save.isPending}
      submitLabel={t("issues.return")}
      onSubmit={(values) =>
        issue &&
        save.mutate(
          {
            id: issue.id,
            body: {
              quantity: values.quantity,
              returned_on: values.returned_on,
              note: emptyToNull(values.note),
            },
          },
          {
            onSuccess: (saved) => {
              toast.success(
                saved.status === "returned" ? t("issues.returned_all") : t("issues.returned_part"),
              );
              onClose();
            },
            onError: (error) =>
              applyServerErrors(error, form.setError, ["quantity", "returned_on"]),
          },
        )
      }
    >
      <NumberField
        control={form.control}
        name="quantity"
        label={t("fields.quantity")}
        min={1}
        max={issue?.outstanding}
        required
      />
      <DateField control={form.control} name="returned_on" label={t("fields.returned_on")} />
      <TextField control={form.control} name="note" label={t("fields.note")} />
    </EntityFormDialog>
  );
}
