"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { Download, Eraser, Loader2, Save } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, useDataTableState } from "@/components/data-table";
import { DatePicker } from "@/components/form";
import { DateText } from "@/components/date-text";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useIsSuperadmin } from "@/lib/permissions";

import { systemConfigApi, useUserLogMutation, useUserLogSettings, useUserLogs } from "../api";
import {
  LOGIN_RESULTS,
  type LoginResult,
  type UserLogEntry,
  type UserLogFilters,
} from "../schemas";

const RESULT_TONE: Record<LoginResult, "success" | "danger" | "warning" | "neutral"> = {
  success: "success",
  invalid_credentials: "danger",
  locked: "warning",
  disabled: "neutral",
};
const ALL = "all";

function RetentionCard() {
  const t = useTranslations("systemConfig");
  const settings = useUserLogSettings();
  const save = useUserLogMutation(systemConfigApi.updateUserLogSettings);
  const purge = useUserLogMutation(systemConfigApi.purgeUserLogs);
  const [days, setDays] = useState("");
  const [purgeDays, setPurgeDays] = useState("90");
  const [confirm, setConfirm] = useState(false);
  useEffect(() => {
    if (settings.data) setDays(String(settings.data.retention_days));
  }, [settings.data]);
  const daysValue = Number(days);
  const daysInvalid = !/^\d{1,4}$/.test(days) || daysValue < 30 || daysValue > 3650;
  const purgeValue = Number(purgeDays);
  const purgeInvalid = !/^\d{1,4}$/.test(purgeDays) || purgeValue < 1 || purgeValue > 3650;

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t("user_log_retention")}</CardTitle>
        <CardDescription>{t("user_log_retention_description")}</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-6 sm:flex-row sm:items-end">
        <form
          className="flex items-end gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            save.mutate(daysValue, { onSuccess: () => toast.success(t("saved")) });
          }}
        >
          <div className="space-y-1">
            <Label htmlFor="log-retention">{t("retention_days")}</Label>
            <Input
              id="log-retention"
              className="w-32"
              inputMode="numeric"
              dir="ltr"
              value={days}
              aria-invalid={daysInvalid}
              onChange={(event) => setDays(event.target.value)}
            />
          </div>
          <Button type="submit" variant="outline" disabled={daysInvalid || save.isPending}>
            {save.isPending ? (
              <Loader2 className="animate-spin" aria-hidden />
            ) : (
              <Save aria-hidden />
            )}
            {t("save")}
          </Button>
        </form>
        <div className="flex items-end gap-2">
          <div className="space-y-1">
            <Label htmlFor="log-purge">{t("purge_older_than")}</Label>
            <Input
              id="log-purge"
              className="w-32"
              inputMode="numeric"
              dir="ltr"
              value={purgeDays}
              aria-invalid={purgeInvalid}
              onChange={(event) => setPurgeDays(event.target.value)}
            />
          </div>
          <Button
            type="button"
            variant="destructive"
            disabled={purgeInvalid}
            onClick={() => setConfirm(true)}
          >
            <Eraser aria-hidden />
            {t("purge")}
          </Button>
        </div>
      </CardContent>
      <ConfirmDialog
        open={confirm}
        onOpenChange={setConfirm}
        title={t("purge_title")}
        description={t("purge_description", { days: purgeValue })}
        confirmLabel={t("purge")}
        destructive
        pending={purge.isPending}
        onConfirm={() =>
          purge.mutate(purgeValue, {
            onSuccess: (result) => {
              toast.success(t("purged", { count: result.deleted }));
              setConfirm(false);
            },
            onError: () => setConfirm(false),
          })
        }
      />
    </Card>
  );
}

export function UserLogPage() {
  const t = useTranslations("systemConfig");
  const table = useDataTableState({ defaultSort: "-created_at" });
  const isSuperadmin = useIsSuperadmin();
  const [filters, setFilters] = useState<UserLogFilters>({});
  const [exporting, setExporting] = useState(false);
  const query = useUserLogs({ ...table.params, ...filters });

  const update = (patch: Partial<UserLogFilters>) => {
    setFilters((current) => ({ ...current, ...patch }));
    table.resetPage();
  };

  const columns = useMemo<ColumnDef<UserLogEntry>[]>(
    () => [
      {
        accessorKey: "created_at",
        header: t("time"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.created_at} withTime />,
      },
      { accessorKey: "username", header: t("username"), enableSorting: true, enableHiding: false },
      {
        accessorKey: "user_type",
        header: t("user_type"),
        cell: ({ row }) => (row.original.user_type ? t(`user_type_${row.original.user_type}`) : ""),
      },
      { accessorKey: "role_name", header: t("role") },
      {
        accessorKey: "result",
        header: t("result"),
        enableSorting: true,
        meta: { csv: (row: UserLogEntry) => t(`result_${row.result}`) },
        cell: ({ row }) => (
          <StatusBadge
            status={row.original.result}
            tone={RESULT_TONE[row.original.result]}
            label={t(`result_${row.original.result}`)}
          />
        ),
      },
      {
        accessorKey: "ip_address",
        header: t("ip_address"),
        enableSorting: true,
        cell: ({ row }) => <span dir="ltr">{row.original.ip_address}</span>,
      },
      {
        accessorKey: "user_agent",
        header: t("user_agent"),
        cell: ({ row }) => (
          <span className="block max-w-xs truncate text-xs" title={row.original.user_agent ?? ""}>
            {row.original.user_agent}
          </span>
        ),
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm="user_log:view">
      <PageHeader
        title={t("user_log_title")}
        description={t("user_log_description")}
        actions={
          <Button
            variant="outline"
            disabled={exporting}
            onClick={() => {
              setExporting(true);
              systemConfigApi
                .exportUserLogs({ ...filters, q: table.params.q })
                .catch(() => toast.error(t("export_failed")))
                .finally(() => setExporting(false));
            }}
          >
            {exporting ? (
              <Loader2 className="animate-spin" aria-hidden />
            ) : (
              <Download aria-hidden />
            )}
            {t("export_csv")}
          </Button>
        }
      />
      <div className="space-y-4">
        <DataTable
          label={t("user_log_title")}
          columns={columns}
          data={query.data}
          state={table}
          isLoading={query.isPending}
          isFetching={query.isFetching}
          error={query.error}
          onRetry={() => void query.refetch()}
          searchPlaceholder={t("user_log_search")}
          toolbar={
            <div className="flex flex-wrap items-center gap-2">
              <Select
                value={filters.result ?? ALL}
                onValueChange={(value) =>
                  update({ result: value === ALL ? undefined : (value as LoginResult) })
                }
              >
                <SelectTrigger className="w-44" aria-label={t("result")}>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={ALL}>{t("all_results")}</SelectItem>
                  {LOGIN_RESULTS.map((result) => (
                    <SelectItem key={result} value={result}>
                      {t(`result_${result}`)}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Select
                value={filters.user_type ?? ALL}
                onValueChange={(value) =>
                  update({
                    user_type: value === ALL ? undefined : (value as UserLogFilters["user_type"]),
                  })
                }
              >
                <SelectTrigger className="w-40" aria-label={t("user_type")}>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value={ALL}>{t("all_users")}</SelectItem>
                  {(["staff", "student", "parent"] as const).map((type) => (
                    <SelectItem key={type} value={type}>
                      {t(`user_type_${type}`)}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <DatePicker
                value={filters.date_from ?? null}
                onChange={(value) => update({ date_from: value ?? undefined })}
                placeholder={t("date_from")}
              />
              <DatePicker
                value={filters.date_to ?? null}
                onChange={(value) => update({ date_to: value ?? undefined })}
                placeholder={t("date_to")}
              />
            </div>
          }
        />
        {isSuperadmin ? <RetentionCard /> : null}
      </div>
    </RequirePermission>
  );
}
