"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { Archive, Eye, Mail, MailOpen, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { usePermission } from "@/lib/permissions";

import { cmsApi, cmsKeys, useCmsMutation, useContactMessages } from "../api";
import type { CmsContactMessage, CmsContactStatus } from "../schemas";

const STATUS_TONES = { new: "info", read: "neutral", archived: "neutral" } as const;
const STATUSES: readonly CmsContactStatus[] = ["new", "read", "archived"];

function MessageStatus({ status }: { status: CmsContactStatus }) {
  const t = useTranslations("cms");
  return (
    <StatusBadge
      status={status}
      label={t(`message_status.${status}`)}
      tone={STATUS_TONES[status]}
    />
  );
}

/** Website contact-form inbox (front_cms_setting:view; changes need :edit). */
export function ContactMessages() {
  const t = useTranslations("cms");
  const table = useDataTableState({ defaultSort: "-created_at" });
  const [status, setStatus] = useState<CmsContactStatus | "all">("all");
  const query = useContactMessages({
    ...table.params,
    status: status === "all" ? undefined : status,
  });
  const canEdit = usePermission("front_cms_setting", "edit");
  const [reading, setReading] = useState<CmsContactMessage | null>(null);
  const [deleting, setDeleting] = useState<CmsContactMessage | null>(null);
  const update = useCmsMutation(
    ({ id, next }: { id: number; next: CmsContactStatus }) => cmsApi.updateMessage(id, next),
    [cmsKeys.messages()],
  );
  const remove = useCmsMutation((id: number) => cmsApi.deleteMessage(id), [cmsKeys.messages()]);

  const open = (message: CmsContactMessage) => {
    setReading(message);
    if (canEdit && message.status === "new") update.mutate({ id: message.id, next: "read" });
  };

  const columns = useMemo<ColumnDef<CmsContactMessage>[]>(
    () => [
      {
        accessorKey: "created_at",
        header: t("received"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.created_at} withTime />,
      },
      {
        accessorKey: "name",
        header: t("from"),
        enableSorting: true,
        enableHiding: false,
        cell: ({ row }) => (
          <div className="min-w-0">
            <p className="truncate font-medium">{row.original.name}</p>
            <p className="truncate text-xs text-muted-foreground" dir="ltr">
              {row.original.email}
            </p>
          </div>
        ),
      },
      {
        accessorKey: "subject",
        header: t("subject"),
        cell: ({ row }) => <span className="line-clamp-1">{row.original.subject}</span>,
      },
      {
        accessorKey: "status",
        header: t("state_label"),
        enableSorting: true,
        meta: { csv: (row) => t(`message_status.${row.status}`) },
        cell: ({ row }) => <MessageStatus status={row.original.status} />,
      },
    ],
    [t],
  );

  return (
    <>
      <DataTable
        label={t("contact_messages")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="website-messages"
        emptyState={<EmptyState icon={Mail} title={t("no_messages")} />}
        toolbar={
          <Select
            value={status}
            onValueChange={(v) => {
              setStatus(v as CmsContactStatus | "all");
              table.resetPage();
            }}
          >
            <SelectTrigger className="w-full sm:w-40" aria-label={t("filter_status")}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">{t("all_messages")}</SelectItem>
              {STATUSES.map((s) => (
                <SelectItem key={s} value={s}>
                  {t(`message_status.${s}`)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              { label: t("read_message"), icon: Eye, onSelect: () => open(row) },
              {
                label: t("mark_unread"),
                icon: Mail,
                hidden: !canEdit || row.status === "new",
                onSelect: () => update.mutate({ id: row.id, next: "new" }),
              },
              {
                label: t("archive"),
                icon: Archive,
                hidden: !canEdit || row.status === "archived",
                onSelect: () =>
                  update.mutate(
                    { id: row.id, next: "archived" },
                    { onSuccess: () => toast.success(t("archived")) },
                  ),
              },
              {
                label: t("delete"),
                icon: Trash2,
                destructive: true,
                hidden: !canEdit,
                onSelect: () => setDeleting(row),
              },
            ]}
          />
        )}
      />
      <Dialog open={reading !== null} onOpenChange={(o) => !o && setReading(null)}>
        <DialogContent className="sm:max-w-xl">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <MailOpen className="size-5" aria-hidden />
              {reading?.subject}
            </DialogTitle>
            <DialogDescription>
              {reading ? (
                <>
                  {reading.name} · <span dir="ltr">{reading.email}</span>
                  {reading.phone ? (
                    <>
                      {" · "}
                      <span dir="ltr">{reading.phone}</span>
                    </>
                  ) : null}
                </>
              ) : null}
            </DialogDescription>
          </DialogHeader>
          <p className="max-h-[50vh] overflow-y-auto text-sm whitespace-pre-wrap">
            {reading?.message}
          </p>
          <p className="text-xs text-muted-foreground">
            {reading ? <DateText value={reading.created_at} withTime /> : null}
            {reading?.notified_at ? ` · ${t("email_forwarded")}` : ""}
          </p>
          <DialogFooter>
            {reading ? (
              <Button asChild variant="outline">
                <a
                  href={`mailto:${reading.email}?subject=${encodeURIComponent(`Re: ${reading.subject}`)}`}
                >
                  <Mail aria-hidden />
                  {t("reply_by_email")}
                </a>
              </Button>
            ) : null}
            <Button type="button" onClick={() => setReading(null)}>
              {t("close")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(o) => !o && setDeleting(null)}
        title={t("delete_message_title")}
        description={t("delete_message_description")}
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
          })
        }
      />
    </>
  );
}
