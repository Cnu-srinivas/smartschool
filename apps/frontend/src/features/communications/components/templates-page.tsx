"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Can, usePermission } from "@/lib/permissions";

import { useCustomTemplates, useDeleteTemplate, useEventTemplates } from "../api";
import type { Template, TemplateChannel } from "../schemas";
import { TemplateEditor } from "./template-editor";

function excerpt(text: string, length = 90): string {
  const plain = text
    .replace(/<[^>]*>/g, " ")
    .replace(/\s+/g, " ")
    .trim();
  return plain.length > length ? `${plain.slice(0, length)}…` : plain;
}

function EventTemplates({
  channel,
  onEdit,
}: {
  channel: TemplateChannel;
  onEdit: (t: Template) => void;
}) {
  const t = useTranslations("communications");
  const query = useEventTemplates(channel);
  const canEdit = usePermission(channel === "email" ? "email_template" : "sms_template", "edit");
  if (query.isPending) return <Skeleton className="h-64 w-full" />;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  return (
    <div className="rounded-md border">
      <Table aria-label={t("event_templates")}>
        <TableHeader>
          <TableRow>
            <TableHead>{t("event")}</TableHead>
            <TableHead>{channel === "email" ? t("subject") : t("sms_text")}</TableHead>
            <TableHead>{t("status")}</TableHead>
            <TableHead className="w-12">
              <span className="sr-only">{t("actions")}</span>
            </TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {query.data.map((tpl) => (
            <TableRow key={tpl.event_key}>
              <TableCell className="font-medium">{tpl.event_label}</TableCell>
              <TableCell className="max-w-md truncate text-muted-foreground">
                {channel === "email" ? tpl.subject : excerpt(tpl.body)}
              </TableCell>
              <TableCell>
                <StatusBadge
                  status={tpl.is_default ? "default" : "custom"}
                  label={tpl.is_default ? t("default") : t("customised")}
                  tone={tpl.is_default ? "neutral" : "info"}
                />
              </TableCell>
              <TableCell>
                <Button
                  variant="ghost"
                  size="icon"
                  onClick={() => onEdit(tpl)}
                  aria-label={t(canEdit ? "edit_template" : "view_template", {
                    name: tpl.event_label ?? tpl.name,
                  })}
                >
                  <Pencil aria-hidden />
                </Button>
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

function CustomTemplates({
  channel,
  onEdit,
}: {
  channel: TemplateChannel;
  onEdit: (t: Template) => void;
}) {
  const t = useTranslations("communications");
  const table = useDataTableState({ defaultSort: "name" });
  const query = useCustomTemplates(channel, table.params);
  const remove = useDeleteTemplate();
  const resource = channel === "email" ? "email_template" : "sms_template";
  const canEdit = usePermission(resource, "edit");
  const canDelete = usePermission(resource, "delete");
  const [deleting, setDeleting] = useState<Template | null>(null);

  const columns = useMemo<ColumnDef<Template>[]>(
    () => [
      { accessorKey: "name", header: t("template_name"), enableSorting: true, enableHiding: false },
      {
        id: "content",
        header: channel === "email" ? t("subject") : t("sms_text"),
        meta: { label: t("content"), csv: (row) => row.subject ?? row.body },
        cell: ({ row }) => (
          <span className="text-muted-foreground">
            {channel === "email" ? row.original.subject : excerpt(row.original.body)}
          </span>
        ),
      },
      {
        accessorKey: "updated_at",
        header: t("updated"),
        enableSorting: true,
        cell: ({ row }) =>
          row.original.updated_at ? <DateText value={row.original.updated_at} withTime /> : null,
      },
    ],
    [t, channel],
  );

  return (
    <>
      <DataTable
        label={t("custom_templates")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        emptyState={<EmptyState title={t("no_custom_templates")} />}
        rowActions={(row) => (
          <RowActions
            actions={[
              { label: t("edit"), icon: Pencil, onSelect: () => onEdit(row), hidden: !canEdit },
              {
                label: t("delete"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setDeleting(row),
                hidden: !canDelete,
              },
            ]}
          />
        )}
      />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("delete_template_title", { name: deleting?.name ?? "" })}
        description={t("delete_template_description")}
        confirmLabel={t("delete")}
        destructive
        pending={remove.isPending}
        onConfirm={() =>
          deleting?.id &&
          remove.mutate(deleting.id, {
            onSuccess: () => {
              toast.success(t("template_deleted"));
              setDeleting(null);
            },
          })
        }
      />
    </>
  );
}

export function TemplatesPage({ channel }: { channel: TemplateChannel }) {
  const t = useTranslations("communications");
  const viewPerm = channel === "email" ? "email_template:view" : "sms_template:view";
  const addPerm = channel === "email" ? "email_template:add" : "sms_template:add";
  const [editing, setEditing] = useState<Template | null>(null);
  const [open, setOpen] = useState(false);
  const edit = (tpl: Template | null) => {
    setEditing(tpl);
    setOpen(true);
  };

  return (
    <RequirePermission perm={viewPerm}>
      <PageHeader
        title={channel === "email" ? t("email_templates") : t("sms_templates")}
        description={t("templates_description")}
        actions={
          <Can perm={addPerm}>
            <Button onClick={() => edit(null)}>
              <Plus aria-hidden />
              {t("new_template")}
            </Button>
          </Can>
        }
      />
      <Tabs defaultValue="events">
        <TabsList>
          <TabsTrigger value="events">{t("event_templates")}</TabsTrigger>
          <TabsTrigger value="custom">{t("custom_templates")}</TabsTrigger>
        </TabsList>
        <TabsContent value="events" className="pt-2">
          <EventTemplates channel={channel} onEdit={edit} />
        </TabsContent>
        <TabsContent value="custom" className="pt-2">
          <CustomTemplates channel={channel} onEdit={edit} />
        </TabsContent>
      </Tabs>
      <TemplateEditor channel={channel} template={editing} open={open} onOpenChange={setOpen} />
    </RequirePermission>
  );
}
