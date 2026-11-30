"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { KeyRound, Plus, ShieldCheck, UserCheck, UserX } from "lucide-react";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { AsyncCombobox } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Badge } from "@/components/ui/badge";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import type { UserType } from "@/features/auth/schemas";
import { useMe } from "@/lib/auth/auth-provider";
import { Button } from "@/components/ui/button";
import { Can, usePermission } from "@/lib/permissions";

import { useUpdateUser, useUsers } from "../api";
import type { RoleOptionItem, UserAccount } from "../schemas";
import { ResetPasswordDialog } from "./reset-password-dialog";
import { ChangeRoleDialog, CreateUserDialog } from "./user-dialogs";

type StatusFilter = "all" | "active" | "inactive";
type TypeFilter = UserType | "all";

export function UsersPage() {
  const t = useTranslations("users");
  const tShell = useTranslations("shell");
  const me = useMe();
  const table = useDataTableState({ defaultSort: "username" });
  const [userType, setUserType] = useState<TypeFilter>("staff");
  const [roleId, setRoleId] = useState<number | null>(null);
  const [status, setStatus] = useState<StatusFilter>("all");
  const query = useUsers({
    ...table.params,
    user_type: userType === "all" ? undefined : userType,
    role_id: roleId ?? undefined,
    is_active: status === "all" ? undefined : status === "active",
  });
  const update = useUpdateUser();
  const canEdit = usePermission("user_account", "edit");
  const [resetting, setResetting] = useState<UserAccount | null>(null);
  const [toggling, setToggling] = useState<UserAccount | null>(null);
  const [changingRole, setChangingRole] = useState<UserAccount | null>(null);
  const [creating, setCreating] = useState(false);

  const columns = useMemo<ColumnDef<UserAccount>[]>(
    () => [
      {
        accessorKey: "full_name",
        header: t("full_name"),
        enableHiding: false,
        cell: ({ row }) => (
          <div className="flex items-center gap-2">
            <span className="font-medium">{row.original.full_name}</span>
            {row.original.must_change_password ? (
              <Badge variant="outline" className="text-xs font-normal">
                {t("must_change_badge")}
              </Badge>
            ) : null}
          </div>
        ),
      },
      { accessorKey: "username", header: t("username"), enableSorting: true },
      { accessorKey: "email", header: t("email") },
      {
        accessorKey: "user_type",
        header: t("user_type"),
        meta: { csv: (u) => u.user_type },
        cell: ({ row }) => tShell(`user_type_${row.original.user_type}`),
      },
      {
        id: "role",
        header: t("role"),
        meta: { label: t("role"), csv: (u) => u.role?.name ?? "" },
        cell: ({ row }) =>
          row.original.role?.name ?? <span className="text-muted-foreground">—</span>,
      },
      {
        accessorKey: "is_active",
        header: t("status"),
        meta: { csv: (u) => (u.is_active ? t("active") : t("inactive")) },
        cell: ({ row }) => <StatusBadge status={row.original.is_active ? "active" : "inactive"} />,
      },
      {
        accessorKey: "last_login_at",
        header: t("last_login"),
        enableSorting: true,
        cell: ({ row }) =>
          row.original.last_login_at ? (
            <DateText value={row.original.last_login_at} withTime />
          ) : (
            <span className="text-muted-foreground">{t("never")}</span>
          ),
      },
    ],
    [t, tShell],
  );

  const toolbar = (
    <>
      <Select
        value={userType}
        onValueChange={(value) => {
          setUserType(value as TypeFilter);
          table.resetPage();
        }}
      >
        <SelectTrigger className="w-full sm:w-36" aria-label={t("filter_type")}>
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="all">{t("all_types")}</SelectItem>
          <SelectItem value="staff">{tShell("user_type_staff")}</SelectItem>
          <SelectItem value="student">{tShell("user_type_student")}</SelectItem>
          <SelectItem value="parent">{tShell("user_type_parent")}</SelectItem>
        </SelectContent>
      </Select>
      {/* GET /roles/options is allowed for user_account:view (the page permission). */}
      <div className="w-full sm:w-52">
        <AsyncCombobox<RoleOptionItem>
          endpoint="/roles/options"
          toOption={(role) => ({ value: role.id, label: role.name })}
          value={roleId}
          onChange={(value) => {
            setRoleId(typeof value === "number" ? value : null);
            table.resetPage();
          }}
          placeholder={t("all_roles")}
          aria-label={t("filter_role")}
        />
      </div>
      <Select
        value={status}
        onValueChange={(value) => {
          setStatus(value as StatusFilter);
          table.resetPage();
        }}
      >
        <SelectTrigger className="w-full sm:w-40" aria-label={t("filter_status")}>
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="all">{t("all_statuses")}</SelectItem>
          <SelectItem value="active">{t("active")}</SelectItem>
          <SelectItem value="inactive">{t("inactive")}</SelectItem>
        </SelectContent>
      </Select>
    </>
  );

  return (
    <RequirePermission perm="user_account:view">
      <PageHeader
        title={t("title")}
        description={t("description")}
        actions={
          <Can perm="user_account:add">
            <Button onClick={() => setCreating(true)}>
              <Plus aria-hidden />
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
        toolbar={toolbar}
        searchPlaceholder={t("search")}
        exportFileName="user-accounts"
        rowActions={(user) => (
          <RowActions
            actions={[
              {
                label: t("change_role"),
                icon: ShieldCheck,
                onSelect: () => setChangingRole(user),
                hidden: !canEdit || user.user_type !== "staff" || user.id === me.id,
              },
              {
                label: t("reset_password"),
                icon: KeyRound,
                onSelect: () => setResetting(user),
                hidden: !canEdit,
              },
              {
                label: user.is_active ? t("deactivate") : t("activate"),
                icon: user.is_active ? UserX : UserCheck,
                destructive: user.is_active,
                onSelect: () => setToggling(user),
                hidden: !canEdit || user.id === me.id,
              },
            ]}
          />
        )}
      />
      <ResetPasswordDialog user={resetting} onClose={() => setResetting(null)} />
      <ChangeRoleDialog user={changingRole} onClose={() => setChangingRole(null)} />
      <CreateUserDialog open={creating} onOpenChange={setCreating} />
      <ConfirmDialog
        open={toggling !== null}
        onOpenChange={(open) => !open && setToggling(null)}
        title={
          toggling?.is_active
            ? t("deactivate_title", { name: toggling.full_name })
            : t("activate_title", { name: toggling?.full_name ?? "" })
        }
        description={toggling?.is_active ? t("deactivate_description") : t("activate_description")}
        confirmLabel={toggling?.is_active ? t("deactivate") : t("activate")}
        destructive={toggling?.is_active}
        pending={update.isPending}
        onConfirm={() =>
          toggling &&
          update.mutate(
            { id: toggling.id, body: { is_active: !toggling.is_active } },
            {
              onSuccess: () => {
                toast.success(toggling.is_active ? t("deactivated") : t("activated"));
                setToggling(null);
              },
            },
          )
        }
      />
    </RequirePermission>
  );
}
