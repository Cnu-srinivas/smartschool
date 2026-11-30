"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { Pencil, Plus, RefreshCw, Trash2, UserPlus } from "lucide-react";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { Money } from "@/components/money";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Can, useCan } from "@/lib/permissions";

import { feesApi, useFeeStructures, useFeesMutation } from "../api";
import type { FeeStructure } from "../schemas";
import { AssignSheet } from "./assign-sheet";
import { ClassSectionFilter } from "./filters";
import { StructureFormSheet } from "./structure-form-sheet";

type Dialog =
  | { kind: "form"; structure: FeeStructure | null }
  | { kind: "delete" | "resync" | "assign"; structure: FeeStructure }
  | null;

export function StructuresPage() {
  const t = useTranslations("fees");
  const tCommon = useTranslations("common");
  const table = useDataTableState();
  const [classSectionId, setClassSectionId] = useState<number | undefined>();
  const query = useFeeStructures({ ...table.params, class_section_id: classSectionId });
  const can = useCan();
  const [dialog, setDialog] = useState<Dialog>(null);
  const remove = useFeesMutation(feesApi.deleteStructure);
  const resync = useFeesMutation(feesApi.resyncStructure);

  const columns = useMemo<ColumnDef<FeeStructure>[]>(
    () => [
      { accessorKey: "fee_group_name", header: t("fee_group"), enableHiding: false },
      { accessorKey: "target_label", header: t("structures.applies_to") },
      {
        id: "lines",
        header: t("structures.lines"),
        meta: { csv: (row) => row.lines.map((l) => `${l.fee_type_name} ${l.amount}`).join("; ") },
        cell: ({ row }) => (
          <ul className="space-y-0.5 text-sm">
            {row.original.lines.map((l) => (
              <li key={l.id} className="flex flex-wrap gap-x-2">
                <span>{l.fee_type_name}</span>
                <Money value={l.amount} />
                <span className="text-muted-foreground">
                  <DateText value={l.due_date} />
                </span>
                {l.fine_rule.kind !== "none" ? (
                  <span className="text-muted-foreground">· {t(`fine.${l.fine_rule.kind}`)}</span>
                ) : null}
              </li>
            ))}
          </ul>
        ),
      },
      {
        accessorKey: "total_amount",
        header: t("total"),
        cell: ({ row }) => <Money value={row.original.total_amount} />,
      },
      { accessorKey: "assigned_count", header: t("structures.assigned") },
      {
        accessorKey: "is_active",
        header: t("status"),
        cell: ({ row }) => <StatusBadge status={row.original.is_active ? "active" : "inactive"} />,
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm={["fees_master:view", "fees_group_assign:view"]}>
      <PageHeader
        title={t("structures.title")}
        description={t("structures.description")}
        actions={
          <Can perm="fees_master:add">
            <Button onClick={() => setDialog({ kind: "form", structure: null })}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("structures.create")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("structures.title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="fee-structures"
        toolbar={
          <ClassSectionFilter
            value={classSectionId}
            onChange={(v) => {
              setClassSectionId(v);
              table.resetPage();
            }}
          />
        }
        rowActions={(structure) => (
          <RowActions
            actions={[
              {
                label: t("structures.assign"),
                icon: UserPlus,
                onSelect: () => setDialog({ kind: "assign", structure }),
                hidden: !can("fees_group_assign:view"),
                disabled: !structure.is_active,
              },
              {
                label: tCommon("edit"),
                icon: Pencil,
                onSelect: () => setDialog({ kind: "form", structure }),
                hidden: !can("fees_master:edit"),
              },
              {
                label: t("structures.resync"),
                icon: RefreshCw,
                onSelect: () => setDialog({ kind: "resync", structure }),
                hidden: !can("fees_group_assign:edit") || structure.assigned_count === 0,
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setDialog({ kind: "delete", structure }),
                hidden: !can("fees_master:delete"),
                disabled: structure.assigned_count > 0,
              },
            ]}
          />
        )}
      />
      <StructureFormSheet
        open={dialog?.kind === "form"}
        onOpenChange={(open) => !open && setDialog(null)}
        structure={dialog?.kind === "form" ? dialog.structure : null}
      />
      <AssignSheet
        structure={dialog?.kind === "assign" ? dialog.structure : null}
        onOpenChange={(open) => !open && setDialog(null)}
      />
      {dialog?.kind === "delete" ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDialog(null)}
          title={t("delete_title", { name: dialog.structure.fee_group_name })}
          description={t("delete_description")}
          confirmLabel={tCommon("delete")}
          destructive
          pending={remove.isPending}
          onConfirm={() =>
            remove.mutate(dialog.structure.id, {
              onSuccess: () => {
                toast.success(t("deleted"));
                setDialog(null);
              },
            })
          }
        />
      ) : null}
      {dialog?.kind === "resync" ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDialog(null)}
          title={t("structures.resync_title")}
          description={t("structures.resync_description")}
          confirmLabel={t("structures.resync")}
          pending={resync.isPending}
          onConfirm={() =>
            resync.mutate(dialog.structure.id, {
              onSuccess: (r) => {
                toast.success(t("structures.resync_done", { ...r }));
                setDialog(null);
              },
            })
          }
        />
      ) : null}
    </RequirePermission>
  );
}
