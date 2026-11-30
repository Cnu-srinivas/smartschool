"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { FileDown, Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { isApiError } from "@/lib/api-client";
import { useCan } from "@/lib/permissions";

import { idCardsApi, useIdCardMutation, useIdCardTemplates } from "../api";
import type { IdCardKind, IdCardTemplate } from "../schemas";
import { IdCardTemplateSheet } from "./id-card-template-sheet";

const PERMS = {
  student: {
    view: "student_id_card:view",
    add: "student_id_card:add",
    edit: "student_id_card:edit",
    delete: "student_id_card:delete",
  },
  staff: {
    view: "staff_id_card:view",
    add: "staff_id_card:add",
    edit: "staff_id_card:edit",
    delete: "staff_id_card:delete",
  },
} as const;

export function IdCardTemplatesPage({ kind }: { kind: IdCardKind }) {
  const t = useTranslations("certificates");
  const can = useCan();
  const perms = PERMS[kind];
  const table = useDataTableState({ defaultSort: "name" });
  const query = useIdCardTemplates(kind, table.params);
  const [editing, setEditing] = useState<IdCardTemplate | null>(null);
  const [open, setOpen] = useState(false);
  const [deleting, setDeleting] = useState<IdCardTemplate | null>(null);
  const remove = useIdCardMutation((id: number) => idCardsApi.deleteTemplate(kind, id));

  const columns = useMemo<ColumnDef<IdCardTemplate>[]>(
    () => [
      { accessorKey: "name", header: t("name"), enableSorting: true, enableHiding: false },
      { accessorKey: "title", header: t("card_title") },
      {
        accessorKey: "layout",
        header: t("layout"),
        meta: { csv: (row) => t(row.layout) },
        cell: ({ row }) => t(row.original.layout),
      },
      {
        accessorKey: "valid_until",
        header: t("valid_until_label"),
        cell: ({ row }) =>
          row.original.valid_until ? <DateText value={row.original.valid_until} /> : "-",
      },
      {
        accessorKey: "is_active",
        header: t("status"),
        meta: { csv: (row) => (row.is_active ? t("active") : t("inactive")) },
        cell: ({ row }) => <StatusBadge status={row.original.is_active ? "active" : "inactive"} />,
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm={perms.view}>
      <PageHeader
        title={t(kind === "student" ? "student_cards_title" : "staff_cards_title")}
        description={t(kind === "student" ? "student_card_description" : "staff_card_description")}
        actions={
          can(perms.add) ? (
            <Button
              onClick={() => {
                setEditing(null);
                setOpen(true);
              }}
            >
              <Plus aria-hidden />
              {t("add_card_template")}
            </Button>
          ) : null
        }
      />
      <DataTable
        label={t(kind === "student" ? "student_cards_title" : "staff_cards_title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        exportFileName={`${kind}-id-card-templates`}
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: t("edit"),
                icon: Pencil,
                hidden: !can(perms.edit),
                onSelect: () => {
                  setEditing(row);
                  setOpen(true);
                },
              },
              {
                label: t("preview_pdf"),
                icon: FileDown,
                onSelect: () =>
                  void idCardsApi
                    .previewPdf(kind, row.id)
                    .catch((error: unknown) =>
                      toast.error(isApiError(error) ? error.message : t("preview_failed")),
                    ),
              },
              {
                label: t("delete"),
                icon: Trash2,
                destructive: true,
                hidden: !can(perms.delete),
                onSelect: () => setDeleting(row),
              },
            ]}
          />
        )}
      />
      <IdCardTemplateSheet kind={kind} template={editing} open={open} onOpenChange={setOpen} />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(value) => !value && setDeleting(null)}
        title={t("delete_template_title", { name: deleting?.name ?? "" })}
        description={t("delete_card_template_description")}
        confirmLabel={t("delete")}
        destructive
        pending={remove.isPending}
        onConfirm={() =>
          deleting &&
          remove.mutate(deleting.id, {
            onSuccess: () => {
              toast.success(t("template_deleted"));
              setDeleting(null);
            },
            onError: () => setDeleting(null),
          })
        }
      />
    </RequirePermission>
  );
}
