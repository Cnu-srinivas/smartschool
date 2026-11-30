"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { KeyRound, Loader2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { DataTable, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { usePermission } from "@/lib/permissions";

import { useCredentialUsers, useSendCredentials } from "../api";
import type { CredentialUser, SendChannel } from "../schemas";

type TypeFilter = "all" | "staff" | "student" | "parent";

export function LoginCredentialsPage() {
  const t = useTranslations("communications");
  const tShell = useTranslations("shell");
  const table = useDataTableState({ defaultSort: "username" });
  const [userType, setUserType] = useState<TypeFilter>("all");
  const query = useCredentialUsers({
    ...table.params,
    user_type: userType === "all" ? undefined : userType,
  });
  const send = useSendCredentials();
  const canSend = usePermission("login_credentials_send", "add");
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [channels, setChannels] = useState<SendChannel[]>(["email"]);

  const toggleUser = (id: number, on: boolean) =>
    setSelected((prev) => {
      const next = new Set(prev);
      if (on) next.add(id);
      else next.delete(id);
      return next;
    });

  const columns = useMemo<ColumnDef<CredentialUser>[]>(
    () => [
      {
        id: "select",
        header: () => <span className="sr-only">{t("select")}</span>,
        enableHiding: false,
        meta: { csv: () => "" },
        cell: ({ row }) => (
          <Checkbox
            checked={selected.has(row.original.user_id)}
            onCheckedChange={(v) => toggleUser(row.original.user_id, v === true)}
            aria-label={t("select_user", { name: row.original.full_name })}
            disabled={!canSend}
          />
        ),
      },
      { accessorKey: "full_name", header: t("name"), enableHiding: false },
      { accessorKey: "username", header: t("username"), enableSorting: true },
      {
        accessorKey: "user_type",
        header: t("user_type"),
        cell: ({ row }) => tShell(`user_type_${row.original.user_type}`),
      },
      { accessorKey: "email", header: t("channel_email") },
      { accessorKey: "phone", header: t("phone") },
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
    [t, tShell, selected, canSend],
  );

  const submit = () =>
    send.mutate(
      { user_ids: [...selected], channels },
      {
        onSuccess: (r) => {
          toast.success(
            t("credentials_sent", { users: r.users, queued: r.queued, skipped: r.skipped }),
          );
          setSelected(new Set());
        },
      },
    );

  return (
    <RequirePermission perm="login_credentials_send:view">
      <PageHeader title={t("login_credentials")} description={t("login_credentials_description")} />
      <DataTable
        label={t("login_credentials")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.user_id)}
        searchPlaceholder={t("search_users")}
        toolbar={
          <Select
            value={userType}
            onValueChange={(v) => {
              setUserType(v as TypeFilter);
              table.resetPage();
            }}
          >
            <SelectTrigger className="w-full sm:w-36" aria-label={t("user_type")}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">{t("all_types")}</SelectItem>
              {(["staff", "student", "parent"] as const).map((u) => (
                <SelectItem key={u} value={u}>
                  {tShell(`user_type_${u}`)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        }
      />
      {canSend ? (
        <div className="mt-4 flex flex-wrap items-center justify-end gap-4">
          {(["email", "sms"] as SendChannel[]).map((c) => (
            <div key={c} className="flex items-center gap-2">
              <Checkbox
                id={`cred-${c}`}
                checked={channels.includes(c)}
                onCheckedChange={(v) =>
                  setChannels((list) =>
                    v === true ? [...list.filter((x) => x !== c), c] : list.filter((x) => x !== c),
                  )
                }
              />
              <Label htmlFor={`cred-${c}`} className="font-normal">
                {t(`channel_${c}`)}
              </Label>
            </div>
          ))}
          <Button
            onClick={submit}
            disabled={selected.size === 0 || channels.length === 0 || send.isPending}
          >
            {send.isPending ? (
              <Loader2 className="animate-spin" aria-hidden />
            ) : (
              <KeyRound aria-hidden />
            )}
            {t("send_credentials", { count: selected.size })}
          </Button>
        </div>
      ) : null}
    </RequirePermission>
  );
}
