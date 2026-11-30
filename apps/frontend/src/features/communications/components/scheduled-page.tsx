"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { Ban } from "lucide-react";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { usePermission } from "@/lib/permissions";

import { useCancelScheduled, useScheduledMessages } from "../api";
import { SCHEDULE_STATUSES, type ScheduleStatus, type ScheduledMessage } from "../schemas";

const TONES = {
  scheduled: "info",
  processing: "warning",
  sent: "success",
  cancelled: "neutral",
  failed: "danger",
} as const;

export function audienceSummary(
  t: ReturnType<typeof useTranslations<"communications">>,
  audience: ScheduledMessage["audience"],
): string {
  const parts: string[] = [];
  if (audience.all_students) parts.push(t("all_students"));
  if (audience.all_guardians) parts.push(t("all_guardians"));
  if (audience.role_ids?.length) parts.push(t("n_roles", { count: audience.role_ids.length }));
  if (audience.class_section_ids?.length)
    parts.push(t("n_sections", { count: audience.class_section_ids.length }));
  if (audience.individuals?.length)
    parts.push(t("n_people", { count: audience.individuals.length }));
  return parts.join(", ");
}

export function ScheduledPage() {
  const t = useTranslations("communications");
  const table = useDataTableState({ defaultSort: "-send_at" });
  const [status, setStatus] = useState<ScheduleStatus | "all">("scheduled");
  const query = useScheduledMessages({
    ...table.params,
    status: status === "all" ? undefined : status,
  });
  const cancel = useCancelScheduled();
  const canEdit = usePermission("schedule_email_sms_log", "edit");
  const [cancelling, setCancelling] = useState<ScheduledMessage | null>(null);

  const columns = useMemo<ColumnDef<ScheduledMessage>[]>(
    () => [
      {
        accessorKey: "send_at",
        header: t("send_at"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.send_at} withTime />,
      },
      {
        accessorKey: "subject",
        header: t("subject"),
        enableHiding: false,
        cell: ({ row }) =>
          row.original.subject ?? (
            <span className="text-muted-foreground">{row.original.sms_body?.slice(0, 60)}</span>
          ),
      },
      {
        accessorKey: "channels",
        header: t("channels"),
        meta: { csv: (row) => row.channels.join(" ") },
        cell: ({ row }) => row.original.channels.map((c) => t(`channel_${c}`)).join(", "),
      },
      {
        id: "audience",
        header: t("audience"),
        meta: { label: t("audience"), csv: (row) => audienceSummary(t, row.audience) },
        cell: ({ row }) => audienceSummary(t, row.original.audience),
      },
      {
        accessorKey: "status",
        header: t("status"),
        cell: ({ row }) => (
          <StatusBadge
            status={row.original.status}
            label={t(`schedule_status_${row.original.status}`)}
            tone={TONES[row.original.status]}
          />
        ),
      },
      { accessorKey: "recipient_count", header: t("recipients") },
    ],
    [t],
  );

  return (
    <RequirePermission perm="schedule_email_sms_log:view">
      <PageHeader title={t("scheduled_messages")} description={t("scheduled_description")} />
      <DataTable
        label={t("scheduled_messages")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="scheduled-messages"
        toolbar={
          <Select
            value={status}
            onValueChange={(v) => {
              setStatus(v as ScheduleStatus | "all");
              table.resetPage();
            }}
          >
            <SelectTrigger className="w-full sm:w-40" aria-label={t("filter_status")}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">{t("all_statuses")}</SelectItem>
              {SCHEDULE_STATUSES.map((s) => (
                <SelectItem key={s} value={s}>
                  {t(`schedule_status_${s}`)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: t("cancel_message"),
                icon: Ban,
                destructive: true,
                onSelect: () => setCancelling(row),
                hidden: !canEdit || row.status !== "scheduled",
              },
            ]}
          />
        )}
      />
      <ConfirmDialog
        open={cancelling !== null}
        onOpenChange={(open) => !open && setCancelling(null)}
        title={t("cancel_title")}
        description={t("cancel_description")}
        confirmLabel={t("cancel_message")}
        destructive
        pending={cancel.isPending}
        onConfirm={() =>
          cancelling &&
          cancel.mutate(cancelling.id, {
            onSuccess: () => {
              toast.success(t("cancelled_ok"));
              setCancelling(null);
            },
          })
        }
      />
    </RequirePermission>
  );
}
