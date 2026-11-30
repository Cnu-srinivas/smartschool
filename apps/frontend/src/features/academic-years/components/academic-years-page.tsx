"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { CheckCircle2, Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { useAuth } from "@/lib/auth/auth-provider";
import { Can, usePermission } from "@/lib/permissions";

import { useAcademicYears, useDeleteAcademicYear, useSetCurrentAcademicYear } from "../api";
import type { AcademicYear } from "../schemas";
import { AcademicYearFormDialog } from "./academic-year-form-dialog";

type Dialog =
  | { kind: "form"; year: AcademicYear | null }
  | { kind: "delete" | "current"; year: AcademicYear }
  | null;

export function AcademicYearsPage() {
  const t = useTranslations("academicYears");
  const tCommon = useTranslations("common");
  const { reloadMe } = useAuth();
  const table = useDataTableState({ defaultSort: "-start_date" });
  const query = useAcademicYears(table.params);
  const remove = useDeleteAcademicYear();
  const setCurrent = useSetCurrentAcademicYear();
  const canEdit = usePermission("academic_year", "edit");
  const canDelete = usePermission("academic_year", "delete");
  const [dialog, setDialog] = useState<Dialog>(null);

  const columns = useMemo<ColumnDef<AcademicYear>[]>(
    () => [
      { accessorKey: "name", header: t("name"), enableSorting: true, enableHiding: false },
      {
        accessorKey: "start_date",
        header: t("start_date"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.start_date} />,
      },
      {
        accessorKey: "end_date",
        header: t("end_date"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.end_date} />,
      },
      {
        id: "status",
        header: t("status"),
        meta: {
          label: t("status"),
          csv: (row) =>
            [row.is_current ? t("current") : "", row.is_active ? t("active") : t("inactive")]
              .filter(Boolean)
              .join(", "),
        },
        cell: ({ row }) => (
          <div className="flex gap-1">
            {row.original.is_current ? <StatusBadge status="current" /> : null}
            <StatusBadge status={row.original.is_active ? "active" : "inactive"} />
          </div>
        ),
      },
    ],
    [t],
  );

  const confirmDelete = (year: AcademicYear) =>
    remove.mutate(year.id, {
      onSuccess: () => {
        toast.success(t("deleted"));
        setDialog(null);
      },
    });

  const confirmCurrent = (year: AcademicYear) =>
    setCurrent.mutate(year.id, {
      onSuccess: () => {
        toast.success(t("current_set", { name: year.name }));
        setDialog(null);
        void reloadMe();
      },
    });

  return (
    <RequirePermission perm="academic_year:view">
      <PageHeader
        title={t("title")}
        description={t("description")}
        actions={
          <Can perm="academic_year:add">
            <Button onClick={() => setDialog({ kind: "form", year: null })}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("create")}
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
        getRowId={(row) => String(row.id)}
        exportFileName="academic-years"
        rowActions={(year) => (
          <RowActions
            actions={[
              {
                label: tCommon("edit"),
                icon: Pencil,
                onSelect: () => setDialog({ kind: "form", year }),
                hidden: !canEdit,
              },
              {
                label: t("set_current"),
                icon: CheckCircle2,
                onSelect: () => setDialog({ kind: "current", year }),
                hidden: !canEdit || year.is_current || !year.is_active,
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setDialog({ kind: "delete", year }),
                hidden: !canDelete,
                disabled: year.is_current,
              },
            ]}
          />
        )}
      />
      <AcademicYearFormDialog
        open={dialog?.kind === "form"}
        onOpenChange={(open) => !open && setDialog(null)}
        year={dialog?.kind === "form" ? dialog.year : null}
      />
      {dialog?.kind === "delete" ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDialog(null)}
          title={t("delete_title", { name: dialog.year.name })}
          description={t("delete_description")}
          confirmLabel={tCommon("delete")}
          destructive
          pending={remove.isPending}
          onConfirm={() => confirmDelete(dialog.year)}
        />
      ) : null}
      {dialog?.kind === "current" ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDialog(null)}
          title={t("set_current_title", { name: dialog.year.name })}
          description={t("set_current_description")}
          confirmLabel={t("set_current")}
          pending={setCurrent.isPending}
          onConfirm={() => confirmCurrent(dialog.year)}
        />
      ) : null}
    </RequirePermission>
  );
}
