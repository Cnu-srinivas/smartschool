"use client";

import type { ColumnDef } from "@tanstack/react-table";
import {
  DatabaseBackup,
  Download,
  Loader2,
  Save,
  TerminalSquare,
  Trash2,
  TriangleAlert,
} from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { PermissionDenied } from "@/components/permission-denied";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Can, useIsSuperadmin, usePermission } from "@/lib/permissions";

import {
  systemConfigApi,
  useBackupMutation,
  useBackupSettings,
  useBackups,
  useRestoreCommand,
} from "../api";
import type { Backup, BackupSettings, BackupStatus, RestoreCommand } from "../schemas";

const STATUS_TONE: Record<BackupStatus, "warning" | "info" | "success" | "danger"> = {
  pending: "warning",
  running: "info",
  completed: "success",
  failed: "danger",
};

export function formatBytes(bytes: number | null): string {
  if (bytes === null) return "";
  if (bytes < 1024) return `${bytes} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let value = bytes / 1024;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value.toFixed(value >= 100 ? 0 : 1)} ${units[unit]}`;
}

function SettingsCard({ settings }: { settings: BackupSettings }) {
  const t = useTranslations("systemConfig");
  const save = useBackupMutation(systemConfigApi.updateBackupSettings);
  const [retention, setRetention] = useState(String(settings.retention_count));
  const [enabled, setEnabled] = useState(settings.schedule_enabled);
  const [hour, setHour] = useState(String(settings.schedule_hour));
  useEffect(() => {
    setRetention(String(settings.retention_count));
    setEnabled(settings.schedule_enabled);
    setHour(String(settings.schedule_hour));
  }, [settings]);
  const retentionValue = Number(retention);
  const invalid = !/^\d{1,3}$/.test(retention) || retentionValue < 1 || retentionValue > 100;

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t("backup_settings")}</CardTitle>
        <CardDescription>{t("backup_settings_description")}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {!settings.pg_dump_available ? (
          <Alert variant="destructive">
            <TriangleAlert aria-hidden />
            <AlertTitle>{t("pg_dump_missing_title")}</AlertTitle>
            <AlertDescription>{t("pg_dump_missing")}</AlertDescription>
          </Alert>
        ) : null}
        <div className="grid gap-4 sm:grid-cols-3">
          <div className="space-y-1">
            <Label htmlFor="backup-retention">{t("retention_count")}</Label>
            <Input
              id="backup-retention"
              inputMode="numeric"
              dir="ltr"
              value={retention}
              aria-invalid={invalid}
              onChange={(event) => setRetention(event.target.value)}
            />
            <p className="text-xs text-muted-foreground">{t("retention_count_hint")}</p>
          </div>
          <div className="flex items-center justify-between gap-3 rounded-lg border p-3">
            <Label htmlFor="backup-schedule">{t("daily_backup")}</Label>
            <Switch id="backup-schedule" checked={enabled} onCheckedChange={setEnabled} />
          </div>
          <div className="space-y-1">
            <Label htmlFor="backup-hour">{t("backup_hour")}</Label>
            <Select value={hour} onValueChange={setHour} disabled={!enabled}>
              <SelectTrigger id="backup-hour" className="w-full">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {Array.from({ length: 24 }, (_, h) => (
                  <SelectItem key={h} value={String(h)}>
                    {`${String(h).padStart(2, "0")}:05`}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <p className="text-xs text-muted-foreground">{t("backup_hour_hint")}</p>
          </div>
        </div>
        <Can perm="backup:add">
          <Button
            type="button"
            disabled={invalid || save.isPending}
            onClick={() =>
              save.mutate(
                {
                  retention_count: retentionValue,
                  schedule_enabled: enabled,
                  schedule_hour: Number(hour),
                },
                { onSuccess: () => toast.success(t("saved")) },
              )
            }
          >
            {save.isPending ? (
              <Loader2 className="animate-spin" aria-hidden />
            ) : (
              <Save aria-hidden />
            )}
            {t("save")}
          </Button>
        </Can>
      </CardContent>
    </Card>
  );
}

function RestoreDialog({ backup, onClose }: { backup: Backup | null; onClose: () => void }) {
  const t = useTranslations("systemConfig");
  const query = useRestoreCommand(backup?.id ?? null);
  const info: RestoreCommand | undefined = query.data;
  return (
    <Dialog open={backup !== null} onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>{t("restore_title")}</DialogTitle>
          <DialogDescription>{t("restore_description")}</DialogDescription>
        </DialogHeader>
        {query.isError ? (
          <ErrorState error={query.error} />
        ) : info ? (
          <div className="space-y-3">
            <pre className="overflow-x-auto rounded bg-muted p-3 text-xs" dir="ltr">
              {info.command}
            </pre>
            <ol className="list-decimal space-y-1 ps-5 text-sm">
              {info.steps.map((step) => (
                <li key={step}>{step}</li>
              ))}
            </ol>
          </div>
        ) : (
          <Skeleton className="h-24 w-full" />
        )}
      </DialogContent>
    </Dialog>
  );
}

function BackupsContent() {
  const t = useTranslations("systemConfig");
  const table = useDataTableState({ defaultSort: "-created_at" });
  const [refetch, setRefetch] = useState(false);
  const query = useBackups(table.params, refetch);
  const settings = useBackupSettings();
  const create = useBackupMutation(systemConfigApi.createBackup);
  const remove = useBackupMutation(systemConfigApi.deleteBackup);
  const canDelete = usePermission("backup", "delete");
  const canRestore = usePermission("restore", "view");
  const [deleting, setDeleting] = useState<Backup | null>(null);
  const [restoring, setRestoring] = useState<Backup | null>(null);
  const inProgress = (query.data?.items ?? []).some(
    (b) => b.status === "pending" || b.status === "running",
  );
  useEffect(() => setRefetch(inProgress), [inProgress]);

  const columns = useMemo<ColumnDef<Backup>[]>(
    () => [
      {
        accessorKey: "created_at",
        header: t("created"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.created_at} withTime />,
      },
      { accessorKey: "filename", header: t("file_name"), enableHiding: false },
      {
        accessorKey: "trigger",
        header: t("trigger"),
        cell: ({ row }) => t(`trigger_${row.original.trigger}`),
      },
      {
        accessorKey: "status",
        header: t("status"),
        enableSorting: true,
        cell: ({ row }) => (
          <div className="space-y-1">
            <StatusBadge
              status={row.original.status}
              tone={STATUS_TONE[row.original.status]}
              label={t(`backup_status_${row.original.status}`)}
            />
            {row.original.error ? (
              <p className="max-w-xs text-xs text-destructive">{row.original.error}</p>
            ) : null}
          </div>
        ),
      },
      {
        accessorKey: "size_bytes",
        header: t("size"),
        enableSorting: true,
        cell: ({ row }) => formatBytes(row.original.size_bytes),
      },
    ],
    [t],
  );

  return (
    <>
      <PageHeader
        title={t("backups_title")}
        description={t("backups_description")}
        actions={
          <Can perm="backup:add">
            <Button
              disabled={create.isPending || inProgress}
              onClick={() =>
                create.mutate(undefined, {
                  onSuccess: (backup) =>
                    toast.success(
                      backup.status === "failed" ? t("backup_failed_toast") : t("backup_started"),
                    ),
                })
              }
            >
              {create.isPending || inProgress ? (
                <Loader2 className="animate-spin" aria-hidden />
              ) : (
                <DatabaseBackup aria-hidden />
              )}
              {t("create_backup")}
            </Button>
          </Can>
        }
      />
      <div className="space-y-4">
        <Alert>
          <TerminalSquare aria-hidden />
          <AlertTitle>{t("restore_cli_title")}</AlertTitle>
          <AlertDescription>{t("restore_cli")}</AlertDescription>
        </Alert>
        {settings.isPending ? (
          <Skeleton className="h-40 w-full" />
        ) : settings.data ? (
          <SettingsCard settings={settings.data} />
        ) : null}
        <DataTable
          label={t("backups_title")}
          columns={columns}
          data={query.data}
          state={table}
          searchable={false}
          isLoading={query.isPending}
          isFetching={query.isFetching}
          error={query.error}
          onRetry={() => void query.refetch()}
          rowActions={(row) => (
            <RowActions
              actions={[
                {
                  label: t("download"),
                  icon: Download,
                  hidden: row.status !== "completed",
                  onSelect: () => void systemConfigApi.downloadBackup(row),
                },
                {
                  label: t("restore_instructions"),
                  icon: TerminalSquare,
                  hidden: row.status !== "completed" || !canRestore,
                  onSelect: () => setRestoring(row),
                },
                {
                  label: t("delete"),
                  icon: Trash2,
                  destructive: true,
                  hidden: !canDelete || row.status === "pending" || row.status === "running",
                  onSelect: () => setDeleting(row),
                },
              ]}
            />
          )}
        />
      </div>
      <RestoreDialog backup={restoring} onClose={() => setRestoring(null)} />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("delete_backup_title")}
        description={t("delete_backup_description", { name: deleting?.filename ?? "" })}
        confirmLabel={t("delete")}
        destructive
        pending={remove.isPending}
        onConfirm={() =>
          deleting &&
          remove.mutate(deleting.id, {
            onSuccess: () => {
              toast.success(t("deleted"));
              setDeleting(null);
            },
            onError: () => setDeleting(null),
          })
        }
      />
    </>
  );
}

export function BackupsPage() {
  const isSuperadmin = useIsSuperadmin();
  return (
    <RequirePermission perm="backup:view">
      {isSuperadmin ? <BackupsContent /> : <PermissionDenied />}
    </RequirePermission>
  );
}
