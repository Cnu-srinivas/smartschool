"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { Eye, RotateCw } from "lucide-react";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { DatePicker } from "@/components/form";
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
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { usePermission } from "@/lib/permissions";

import { useMessageLogs, useResend } from "../api";
import {
  CHANNELS,
  MESSAGE_STATUSES,
  type Channel,
  type MessageLog,
  type MessageStatus,
} from "../schemas";

const TONES = { queued: "info", sent: "success", failed: "danger", skipped: "neutral" } as const;

/** Local calendar day → [start, next day start) as ISO instants (date_to is exclusive). */
export function dayRange(from: string | null, to: string | null) {
  const start = (d: string) => new Date(`${d}T00:00:00`);
  const next = (d: string) => {
    const date = start(d);
    date.setDate(date.getDate() + 1);
    return date;
  };
  return {
    date_from: from ? start(from).toISOString() : undefined,
    date_to: to ? next(to).toISOString() : undefined,
  };
}

export function MessageLogsPage() {
  const t = useTranslations("communications");
  const table = useDataTableState({ defaultSort: "-created_at" });
  const [channel, setChannel] = useState<Channel | "all">("all");
  const [status, setStatus] = useState<MessageStatus | "all">("all");
  const [from, setFrom] = useState<string | null>(null);
  const [to, setTo] = useState<string | null>(null);
  const query = useMessageLogs({
    ...table.params,
    channel: channel === "all" ? undefined : channel,
    status: status === "all" ? undefined : status,
    ...dayRange(from, to),
  });
  const resend = useResend();
  const canEmail = usePermission("email", "add");
  const canSms = usePermission("sms", "add");
  const [viewing, setViewing] = useState<MessageLog | null>(null);

  const doResend = (log: MessageLog) =>
    resend.mutate([log.id], {
      onSuccess: (r) =>
        r.requeued > 0 ? toast.success(t("resent_ok")) : toast.info(t("resend_ignored")),
    });

  const columns = useMemo<ColumnDef<MessageLog>[]>(
    () => [
      {
        accessorKey: "created_at",
        header: t("date"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.created_at} withTime />,
      },
      {
        accessorKey: "channel",
        header: t("channel"),
        cell: ({ row }) => t(`channel_${row.original.channel}`),
      },
      {
        accessorKey: "recipient_name",
        header: t("recipient"),
        enableHiding: false,
        cell: ({ row }) => (
          <div className="min-w-0">
            <p className="truncate font-medium">{row.original.recipient_name ?? "—"}</p>
            <p className="truncate text-xs text-muted-foreground">{row.original.to_address}</p>
          </div>
        ),
      },
      {
        accessorKey: "subject",
        header: t("subject"),
        cell: ({ row }) => (
          <span className="line-clamp-1 max-w-xs">
            {row.original.subject ?? row.original.body.slice(0, 80)}
          </span>
        ),
      },
      {
        accessorKey: "event_key",
        header: t("event"),
        cell: ({ row }) => row.original.event_key ?? t("composed"),
      },
      {
        accessorKey: "status",
        header: t("status"),
        cell: ({ row }) => (
          <StatusBadge
            status={row.original.status}
            label={t(`message_status_${row.original.status}`)}
            tone={TONES[row.original.status]}
          />
        ),
      },
    ],
    [t],
  );

  const select = <V extends string>(
    value: V | "all",
    onChange: (v: V | "all") => void,
    options: readonly V[],
    label: string,
    optionLabel: (v: V) => string,
  ) => (
    <Select
      value={value}
      onValueChange={(v) => {
        onChange(v as V | "all");
        table.resetPage();
      }}
    >
      <SelectTrigger className="w-full sm:w-36" aria-label={label}>
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        <SelectItem value="all">{label}</SelectItem>
        {options.map((o) => (
          <SelectItem key={o} value={o}>
            {optionLabel(o)}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );

  return (
    <RequirePermission perm="email_sms_log:view">
      <PageHeader title={t("message_log")} description={t("message_log_description")} />
      <DataTable
        label={t("message_log")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="message-log"
        searchPlaceholder={t("search_logs")}
        toolbar={
          <>
            {select(channel, setChannel, CHANNELS, t("all_channels"), (c) => t(`channel_${c}`))}
            {select(status, setStatus, MESSAGE_STATUSES, t("all_statuses"), (s) =>
              t(`message_status_${s}`),
            )}
            <DatePicker
              value={from}
              onChange={(v) => {
                setFrom(v);
                table.resetPage();
              }}
              placeholder={t("date_from")}
              clearable
            />
            <DatePicker
              value={to}
              onChange={(v) => {
                setTo(v);
                table.resetPage();
              }}
              placeholder={t("date_to")}
              clearable
            />
          </>
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              { label: t("view"), icon: Eye, onSelect: () => setViewing(row) },
              {
                label: t("resend"),
                icon: RotateCw,
                onSelect: () => doResend(row),
                hidden:
                  row.status !== "failed" ||
                  row.channel === "in_app" ||
                  !(row.channel === "email" ? canEmail : canSms),
              },
            ]}
          />
        )}
      />
      <Sheet open={viewing !== null} onOpenChange={(open) => !open && setViewing(null)}>
        <SheetContent className="w-full overflow-y-auto sm:max-w-xl">
          <SheetHeader>
            <SheetTitle>{viewing?.subject ?? t("message")}</SheetTitle>
            <SheetDescription>
              {viewing ? `${viewing.recipient_name ?? ""} · ${viewing.to_address ?? ""}` : null}
            </SheetDescription>
          </SheetHeader>
          {viewing ? (
            <dl className="grid gap-3 px-4 pb-6 text-sm">
              <div>
                <dt className="text-muted-foreground">{t("status")}</dt>
                <dd>
                  <StatusBadge
                    status={viewing.status}
                    label={t(`message_status_${viewing.status}`)}
                    tone={TONES[viewing.status]}
                  />
                  {viewing.error ? <p className="mt-1 text-destructive">{viewing.error}</p> : null}
                </dd>
              </div>
              <div>
                <dt className="text-muted-foreground">{t("attempts")}</dt>
                <dd>{viewing.attempts}</dd>
              </div>
              {viewing.provider_message_id ? (
                <div>
                  <dt className="text-muted-foreground">{t("provider_id")}</dt>
                  <dd className="font-mono text-xs">{viewing.provider_message_id}</dd>
                </div>
              ) : null}
              <div>
                <dt className="text-muted-foreground">{t("content")}</dt>
                <dd>
                  {viewing.html_body ? (
                    <iframe
                      title={t("content")}
                      sandbox=""
                      srcDoc={`<!doctype html><meta charset="utf-8"><body style="font-family:system-ui,sans-serif;font-size:14px">${viewing.html_body}</body>`}
                      className="h-72 w-full rounded-md border bg-white"
                    />
                  ) : (
                    <p className="rounded-md border bg-muted/40 p-3 whitespace-pre-wrap">
                      {viewing.body}
                    </p>
                  )}
                </dd>
              </div>
            </dl>
          ) : null}
        </SheetContent>
      </Sheet>
    </RequirePermission>
  );
}
