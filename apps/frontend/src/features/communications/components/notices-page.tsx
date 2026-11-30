"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { Eye, Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Can, usePermission } from "@/lib/permissions";

import { useDeleteNotice, useNotices } from "../api";
import type { Notice, NoticeState } from "../schemas";
import { NoticeFeed } from "./notice-feed";
import { NoticeFormSheet } from "./notice-form-sheet";
import { NoticeReaderDialog } from "./notice-reader";

const STATE_TONES = { active: "success", upcoming: "info", expired: "neutral" } as const;

function audienceLabel(t: ReturnType<typeof useTranslations<"communications">>, n: Notice) {
  const parts: string[] = [];
  if (n.audience_all_staff) parts.push(t("audience_all_staff"));
  else if (n.audience_role_ids.length)
    parts.push(t("n_roles", { count: n.audience_role_ids.length }));
  if (n.audience_students) parts.push(t("audience_students"));
  if (n.audience_parents) parts.push(t("audience_parents"));
  return parts.join(", ");
}

function ManageNotices() {
  const t = useTranslations("communications");
  const table = useDataTableState({ defaultSort: "-publish_date" });
  const [state, setState] = useState<NoticeState | "all">("all");
  const query = useNotices({ ...table.params, state: state === "all" ? undefined : state });
  const remove = useDeleteNotice();
  const canEdit = usePermission("notice_board", "edit");
  const canDelete = usePermission("notice_board", "delete");
  const [editing, setEditing] = useState<Notice | null>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [reading, setReading] = useState<Notice | null>(null);
  const [deleting, setDeleting] = useState<Notice | null>(null);

  const columns = useMemo<ColumnDef<Notice>[]>(
    () => [
      { accessorKey: "title", header: t("notice_title"), enableSorting: true, enableHiding: false },
      {
        accessorKey: "publish_date",
        header: t("publish_date"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.publish_date} />,
      },
      {
        accessorKey: "expiry_date",
        header: t("expiry_date"),
        cell: ({ row }) =>
          row.original.expiry_date ? <DateText value={row.original.expiry_date} /> : "—",
      },
      {
        id: "audience",
        header: t("audience"),
        meta: { label: t("audience"), csv: (row) => audienceLabel(t, row) },
        cell: ({ row }) => audienceLabel(t, row.original),
      },
      {
        accessorKey: "state",
        header: t("status"),
        cell: ({ row }) => (
          <StatusBadge
            status={row.original.state}
            label={t(`notice_state_${row.original.state}`)}
            tone={STATE_TONES[row.original.state]}
          />
        ),
      },
      { accessorKey: "read_count", header: t("reads") },
    ],
    [t],
  );

  return (
    <>
      <div className="mb-2 flex justify-end">
        <Can perm="notice_board:add">
          <Button
            onClick={() => {
              setEditing(null);
              setFormOpen(true);
            }}
          >
            <Plus aria-hidden />
            {t("new_notice")}
          </Button>
        </Can>
      </div>
      <DataTable
        label={t("notices")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="notices"
        emptyState={<EmptyState title={t("no_notices")} />}
        toolbar={
          <Select
            value={state}
            onValueChange={(v) => {
              setState(v as NoticeState | "all");
              table.resetPage();
            }}
          >
            <SelectTrigger className="w-full sm:w-40" aria-label={t("filter_status")}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">{t("all_statuses")}</SelectItem>
              {(["active", "upcoming", "expired"] as const).map((s) => (
                <SelectItem key={s} value={s}>
                  {t(`notice_state_${s}`)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              { label: t("view"), icon: Eye, onSelect: () => setReading(row) },
              {
                label: t("edit"),
                icon: Pencil,
                hidden: !canEdit,
                onSelect: () => {
                  setEditing(row);
                  setFormOpen(true);
                },
              },
              {
                label: t("delete"),
                icon: Trash2,
                destructive: true,
                hidden: !canDelete,
                onSelect: () => setDeleting(row),
              },
            ]}
          />
        )}
      />
      <NoticeFormSheet open={formOpen} onOpenChange={setFormOpen} notice={editing} />
      <NoticeReaderDialog notice={reading} onOpenChange={(open) => !open && setReading(null)} />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("delete_notice_title", { title: deleting?.title ?? "" })}
        description={t("delete_notice_description")}
        confirmLabel={t("delete")}
        destructive
        pending={remove.isPending}
        onConfirm={() =>
          deleting &&
          remove.mutate(deleting.id, {
            onSuccess: () => {
              toast.success(t("notice_deleted"));
              setDeleting(null);
            },
          })
        }
      />
    </>
  );
}

export function NoticesPage() {
  const t = useTranslations("communications");
  return (
    <RequirePermission perm="notice_board:view">
      <PageHeader title={t("notice_board")} description={t("notice_board_description")} />
      <Tabs defaultValue="manage">
        <TabsList>
          <TabsTrigger value="manage">{t("manage_notices")}</TabsTrigger>
          <TabsTrigger value="feed">{t("my_notices")}</TabsTrigger>
        </TabsList>
        <TabsContent value="manage" className="pt-2">
          <ManageNotices />
        </TabsContent>
        <TabsContent value="feed" className="pt-2">
          <NoticeFeed />
        </TabsContent>
      </Tabs>
    </RequirePermission>
  );
}
