"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { Eye, Pencil, Plus, Upload } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";

import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { AsyncCombobox } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import type { Role } from "@/features/roles/schemas";
import { Can, usePermission } from "@/lib/permissions";

import { useMasterOptions, useStaffList } from "../api";
import { CONTRACT_TYPES, type ContractType, type StaffListItem } from "../schemas";

const ALL = "all";

export function StaffListPage() {
  const t = useTranslations("hr");
  const router = useRouter();
  const table = useDataTableState({ defaultSort: "first_name" });
  const [departmentId, setDepartmentId] = useState<string>(ALL);
  const [designationId, setDesignationId] = useState<string>(ALL);
  const [roleId, setRoleId] = useState<number | null>(null);
  const [contract, setContract] = useState<string>(ALL);
  const departments = useMasterOptions("departments");
  const designations = useMasterOptions("designations");
  const canEdit = usePermission("staff", "edit");
  const canListRoles = usePermission("role", "view");

  const query = useStaffList({
    ...table.params,
    department_id: departmentId === ALL ? undefined : Number(departmentId),
    designation_id: designationId === ALL ? undefined : Number(designationId),
    role_id: roleId ?? undefined,
    contract_type: contract === ALL ? undefined : (contract as ContractType),
  });

  const columns = useMemo<ColumnDef<StaffListItem>[]>(
    () => [
      { accessorKey: "employee_id", header: t("employee_id"), enableSorting: true },
      {
        accessorKey: "first_name",
        header: t("name"),
        enableSorting: true,
        enableHiding: false,
        meta: { csv: (row) => row.full_name },
        cell: ({ row }) => (
          <Link href={`/admin/hr/staff/${row.original.id}`} className="font-medium hover:underline">
            {row.original.full_name}
          </Link>
        ),
      },
      {
        id: "role",
        header: t("role"),
        meta: { label: t("role"), csv: (row) => row.role?.name ?? "" },
        cell: ({ row }) =>
          row.original.role?.name ?? <span className="text-muted-foreground">—</span>,
      },
      {
        id: "department",
        header: t("department"),
        meta: { label: t("department"), csv: (row) => row.department?.name ?? "" },
        cell: ({ row }) => row.original.department?.name ?? "—",
      },
      {
        id: "designation",
        header: t("designation"),
        meta: { label: t("designation"), csv: (row) => row.designation?.name ?? "" },
        cell: ({ row }) => row.original.designation?.name ?? "—",
      },
      { accessorKey: "phone", header: t("phone") },
      { accessorKey: "email", header: t("email") },
      {
        accessorKey: "date_of_joining",
        header: t("date_of_joining"),
        enableSorting: true,
        cell: ({ row }) =>
          row.original.date_of_joining ? <DateText value={row.original.date_of_joining} /> : "—",
      },
    ],
    [t],
  );

  const toolbar = (
    <>
      <Select
        value={departmentId}
        onValueChange={(value) => {
          setDepartmentId(value);
          table.resetPage();
        }}
      >
        <SelectTrigger className="w-full sm:w-44" aria-label={t("department")}>
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value={ALL}>{t("all_departments")}</SelectItem>
          {(departments.data ?? []).map((d) => (
            <SelectItem key={d.id} value={String(d.id)}>
              {d.name}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <Select
        value={designationId}
        onValueChange={(value) => {
          setDesignationId(value);
          table.resetPage();
        }}
      >
        <SelectTrigger className="w-full sm:w-44" aria-label={t("designation")}>
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value={ALL}>{t("all_designations")}</SelectItem>
          {(designations.data ?? []).map((d) => (
            <SelectItem key={d.id} value={String(d.id)}>
              {d.name}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      {canListRoles ? (
        <div className="w-full sm:w-44">
          <AsyncCombobox<Role>
            endpoint="/roles"
            toOption={(role) => ({ value: role.id, label: role.name })}
            value={roleId}
            onChange={(value) => {
              setRoleId(typeof value === "number" ? value : null);
              table.resetPage();
            }}
            placeholder={t("all_roles")}
            aria-label={t("role")}
          />
        </div>
      ) : null}
      <Select
        value={contract}
        onValueChange={(value) => {
          setContract(value);
          table.resetPage();
        }}
      >
        <SelectTrigger className="w-full sm:w-40" aria-label={t("contract_type")}>
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value={ALL}>{t("all_contracts")}</SelectItem>
          {CONTRACT_TYPES.map((c) => (
            <SelectItem key={c} value={c}>
              {t(`contract_${c}`)}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </>
  );

  return (
    <RequirePermission perm="staff:view">
      <PageHeader
        title={t("staff_directory")}
        description={t("staff_directory_description")}
        actions={
          <Can perm="staff:add">
            <Button variant="outline" asChild>
              <Link href="/admin/hr/staff/import">
                <Upload className="size-4" aria-hidden />
                {t("import_staff")}
              </Link>
            </Button>
            <Button asChild>
              <Link href="/admin/hr/staff/new">
                <Plus className="size-4" aria-hidden />
                {t("add_staff")}
              </Link>
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("staff_directory")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        toolbar={toolbar}
        searchPlaceholder={t("search_staff")}
        exportFileName="staff"
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: t("view_profile"),
                icon: Eye,
                onSelect: () => router.push(`/admin/hr/staff/${row.id}`),
              },
              {
                label: t("edit"),
                icon: Pencil,
                hidden: !canEdit,
                onSelect: () => router.push(`/admin/hr/staff/${row.id}/edit`),
              },
            ]}
          />
        )}
      />
    </RequirePermission>
  );
}
