"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { Eye, UserCheck } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { usePermission } from "@/lib/permissions";

import { hrApi, useDisabledStaff, useStaffMutation } from "../api";
import type { DisabledStaffItem } from "../schemas";

export function DisabledStaffPage() {
  const t = useTranslations("hr");
  const router = useRouter();
  const table = useDataTableState({ defaultSort: "first_name" });
  const query = useDisabledStaff(table.params);
  const canEnable = usePermission("disable_staff", "edit");
  const canViewProfile = usePermission("staff", "view");
  const enable = useStaffMutation((id: number) => hrApi.enableStaff(id, {}));
  const [enabling, setEnabling] = useState<DisabledStaffItem | null>(null);

  const columns = useMemo<ColumnDef<DisabledStaffItem>[]>(
    () => [
      { accessorKey: "employee_id", header: t("employee_id"), enableSorting: true },
      {
        accessorKey: "first_name",
        header: t("name"),
        enableSorting: true,
        enableHiding: false,
        meta: { csv: (row) => row.full_name },
        cell: ({ row }) =>
          canViewProfile ? (
            <Link
              href={`/admin/hr/staff/${row.original.id}`}
              className="font-medium hover:underline"
            >
              {row.original.full_name}
            </Link>
          ) : (
            row.original.full_name
          ),
      },
      {
        id: "department",
        header: t("department"),
        meta: { label: t("department"), csv: (row) => row.department?.name ?? "" },
        cell: ({ row }) => row.original.department?.name ?? "—",
      },
      {
        accessorKey: "disabled_on",
        header: t("disabled_on"),
        cell: ({ row }) =>
          row.original.disabled_on ? <DateText value={row.original.disabled_on} /> : "—",
      },
      { accessorKey: "disable_reason", header: t("reason") },
    ],
    [t, canViewProfile],
  );

  return (
    <RequirePermission perm="disable_staff:view">
      <PageHeader title={t("disabled_staff")} description={t("disabled_staff_description")} />
      <DataTable
        label={t("disabled_staff")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        searchPlaceholder={t("search_staff")}
        exportFileName="disabled-staff"
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: t("view_profile"),
                icon: Eye,
                hidden: !canViewProfile,
                onSelect: () => router.push(`/admin/hr/staff/${row.id}`),
              },
              {
                label: t("enable"),
                icon: UserCheck,
                hidden: !canEnable,
                onSelect: () => setEnabling(row),
              },
            ]}
          />
        )}
      />
      <ConfirmDialog
        open={enabling !== null}
        onOpenChange={(open) => !open && setEnabling(null)}
        title={t("enable_title", { name: enabling?.full_name ?? "" })}
        description={t("enable_description")}
        confirmLabel={t("enable")}
        pending={enable.isPending}
        onConfirm={() =>
          enabling &&
          enable.mutate(enabling.id, {
            onSuccess: () => {
              toast.success(t("enabled"));
              setEnabling(null);
            },
          })
        }
      />
    </RequirePermission>
  );
}
