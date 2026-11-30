"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { KeyRound, Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Can, usePermission } from "@/lib/permissions";

import { useDeleteRole, useRoles } from "../api";
import type { Role } from "../schemas";
import { RoleFormDialog } from "./role-form-dialog";

export function RoleTypeBadge({
  role,
}: {
  role: Pick<Role, "is_superadmin" | "is_system" | "is_active">;
}) {
  const t = useTranslations("roles");
  if (!role.is_active) return <Badge variant="outline">{t("inactive")}</Badge>;
  if (role.is_superadmin) return <Badge>{t("superadmin")}</Badge>;
  if (role.is_system) return <Badge variant="secondary">{t("system")}</Badge>;
  return <Badge variant="outline">{t("custom")}</Badge>;
}

export function RolesPage() {
  const t = useTranslations("roles");
  const tCommon = useTranslations("common");
  const router = useRouter();
  const table = useDataTableState({ defaultSort: "name" });
  const query = useRoles(table.params);
  const remove = useDeleteRole();
  const canEdit = usePermission("role", "edit");
  const canDelete = usePermission("role", "delete");
  const [formRole, setFormRole] = useState<Role | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<Role | null>(null);

  const columns = useMemo<ColumnDef<Role>[]>(
    () => [
      {
        accessorKey: "name",
        header: t("name"),
        enableSorting: true,
        enableHiding: false,
        cell: ({ row }) => (
          <Link
            href={`/admin/settings/roles/${row.original.id}`}
            className="font-medium hover:underline"
          >
            {row.original.name}
          </Link>
        ),
      },
      {
        accessorKey: "description",
        header: t("role_description"),
        cell: ({ row }) => (
          <span className="text-muted-foreground">{row.original.description}</span>
        ),
        meta: { cellClassName: "max-w-80 truncate" },
      },
      {
        id: "type",
        header: t("type"),
        meta: {
          label: t("type"),
          csv: (r) => (r.is_superadmin ? t("superadmin") : r.is_system ? t("system") : t("custom")),
        },
        cell: ({ row }) => <RoleTypeBadge role={row.original} />,
      },
      {
        accessorKey: "user_count",
        header: t("users_count"),
        meta: { cellClassName: "tabular-nums" },
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm="role:view">
      <PageHeader
        title={t("title")}
        description={t("description")}
        actions={
          <Can perm="role:add">
            <Button onClick={() => setFormRole(null)}>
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
        exportFileName="roles"
        rowActions={(role) => (
          <RowActions
            actions={[
              {
                label: t("manage_permissions"),
                icon: KeyRound,
                onSelect: () => router.push(`/admin/settings/roles/${role.id}`),
              },
              {
                label: tCommon("edit"),
                icon: Pencil,
                onSelect: () => setFormRole(role),
                hidden: !canEdit || role.is_superadmin,
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setDeleting(role),
                hidden: !canDelete || role.is_system || role.is_superadmin,
              },
            ]}
          />
        )}
      />
      <RoleFormDialog
        open={formRole !== undefined}
        onOpenChange={(open) => !open && setFormRole(undefined)}
        role={formRole ?? null}
        onCreated={(role) => router.push(`/admin/settings/roles/${role.id}`)}
      />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("delete_title", { name: deleting?.name ?? "" })}
        description={
          deleting && deleting.user_count > 0
            ? t("delete_in_use", { count: deleting.user_count })
            : t("delete_description")
        }
        confirmLabel={tCommon("delete")}
        destructive
        pending={remove.isPending}
        onConfirm={() =>
          deleting &&
          remove.mutate(deleting.id, {
            onSuccess: () => {
              toast.success(t("deleted"));
              setDeleting(null);
            },
          })
        }
      />
    </RequirePermission>
  );
}
