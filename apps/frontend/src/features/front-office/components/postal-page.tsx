"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { Paperclip, Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import {
  DateField,
  EntityFormSheet,
  TextField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import type { PermissionKey } from "@/config/resources";
import { toIsoDate } from "@/lib/format";
import { Can, useCan } from "@/lib/permissions";

import { frontOfficeApi, useFrontOfficeMutation, usePostal } from "../api";
import {
  blankToNull,
  postalFormSchema,
  type PostalFormValues,
  type PostalKind,
  type PostalRecord,
} from "../schemas";
import { AttachmentControl, DateRangeFilter, safeDownload, type DateRange } from "./shared";

const PERMS: Record<PostalKind, Record<"view" | "add" | "edit" | "delete", PermissionKey>> = {
  dispatch: {
    view: "postal_dispatch:view",
    add: "postal_dispatch:add",
    edit: "postal_dispatch:edit",
    delete: "postal_dispatch:delete",
  },
  receive: {
    view: "postal_receive:view",
    add: "postal_receive:add",
    edit: "postal_receive:edit",
    delete: "postal_receive:delete",
  },
};
const POSTAL_FIELDS = [
  "reference_no",
  "to_title",
  "from_title",
  "address",
  "note",
  "postal_date",
] as const;

function emptyPostal(): PostalFormValues {
  return {
    reference_no: "",
    to_title: "",
    from_title: "",
    address: "",
    note: "",
    postal_date: toIsoDate(new Date()),
  };
}

function toForm(p: PostalRecord): PostalFormValues {
  return {
    reference_no: p.reference_no ?? "",
    to_title: p.to_title ?? "",
    from_title: p.from_title ?? "",
    address: p.address ?? "",
    note: p.note ?? "",
    postal_date: p.postal_date,
  };
}

/** Postal dispatch or receive register (each kind has its own endpoints and permission). */
export function PostalPage({ kind }: { kind: PostalKind }) {
  const t = useTranslations("frontOffice");
  const tCommon = useTranslations("common");
  const can = useCan();
  const perms = PERMS[kind];
  const table = useDataTableState({ defaultSort: "-postal_date" });
  const [range, setRange] = useState<DateRange>({});
  const query = usePostal(kind, { ...table.params, ...range });
  const [editing, setEditing] = useState<PostalRecord | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<PostalRecord | null>(null);
  const remove = useFrontOfficeMutation((id: number) => frontOfficeApi.deletePostal(kind, id));
  const party = kind === "dispatch" ? "to_title" : "from_title";
  const other = kind === "dispatch" ? "from_title" : "to_title";

  const columns = useMemo<ColumnDef<PostalRecord>[]>(
    () => [
      {
        accessorKey: party,
        header: t(`postal.${party}`),
        enableSorting: true,
        enableHiding: false,
        cell: ({ row }) => <span className="font-medium">{row.original[party]}</span>,
      },
      {
        accessorKey: other,
        header: t(`postal.${other}`),
        cell: ({ row }) => row.original[other] ?? "—",
      },
      {
        accessorKey: "reference_no",
        header: t("postal.reference_no"),
        enableSorting: true,
        cell: ({ row }) => row.original.reference_no ?? "—",
      },
      {
        accessorKey: "postal_date",
        header: t("postal.date"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.postal_date} />,
      },
      {
        accessorKey: "address",
        header: t("address"),
        cell: ({ row }) => (
          <span className="line-clamp-2 max-w-xs">{row.original.address ?? "—"}</span>
        ),
      },
      {
        id: "attachment",
        header: t("attachment"),
        meta: { csv: (row) => row.attachment?.original_name ?? "" },
        cell: ({ row }) =>
          row.original.attachment ? (
            <Paperclip className="size-4 text-muted-foreground" aria-label={t("attachment")} />
          ) : null,
      },
    ],
    [t, party, other],
  );

  return (
    <RequirePermission perm={perms.view}>
      <PageHeader
        title={t(`postal.${kind}_title`)}
        description={t(`postal.${kind}_description`)}
        actions={
          <Can perm={perms.add}>
            <Button onClick={() => setEditing(null)}>
              <Plus data-icon="inline-start" aria-hidden />
              {t(`postal.${kind}_add`)}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t(`postal.${kind}_title`)}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName={`postal-${kind}`}
        toolbar={
          <DateRangeFilter
            value={range}
            onChange={(next) => {
              setRange(next);
              table.resetPage();
            }}
          />
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: tCommon("edit"),
                icon: Pencil,
                onSelect: () => setEditing(row),
                hidden: !can(perms.edit),
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setDeleting(row),
                hidden: !can(perms.delete),
              },
            ]}
          />
        )}
      />
      <PostalFormSheet
        kind={kind}
        record={editing}
        onClose={() => setEditing(undefined)}
        onCreated={(record) => setEditing(record)}
      />
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_title", { name: deleting[party] ?? deleting.reference_no ?? "" })}
          description={t("delete_description")}
          confirmLabel={tCommon("delete")}
          destructive
          pending={remove.isPending}
          onConfirm={() =>
            remove.mutate(deleting.id, {
              onSuccess: () => {
                toast.success(t("deleted"));
                setDeleting(null);
              },
            })
          }
        />
      ) : null}
    </RequirePermission>
  );
}

export function PostalFormSheet({
  kind,
  record,
  onClose,
  onCreated,
}: {
  kind: PostalKind;
  record: PostalRecord | null | undefined;
  onClose: () => void;
  onCreated: (record: PostalRecord) => void;
}) {
  const t = useTranslations("frontOffice");
  const open = record !== undefined;
  const [current, setCurrent] = useState<PostalRecord | null>(null);
  const schema = useMemo(() => postalFormSchema(kind), [kind]);
  const form = useForm<PostalFormValues>({
    resolver: zodResolver(schema),
    defaultValues: emptyPostal(),
  });
  const save = useFrontOfficeMutation((values: PostalFormValues) =>
    record
      ? frontOfficeApi.updatePostal(kind, record.id, blankToNull(values))
      : frontOfficeApi.createPostal(kind, blankToNull(values)),
  );
  const upload = useFrontOfficeMutation((file: File) =>
    frontOfficeApi.uploadPostal(kind, record?.id ?? 0, file),
  );
  const removeFile = useFrontOfficeMutation(() =>
    frontOfficeApi.removePostal(kind, record?.id ?? 0),
  );
  useEffect(() => {
    if (open) {
      form.reset(record ? toForm(record) : emptyPostal());
      setCurrent(record ?? null);
    }
  }, [open, record, form]);

  return (
    <EntityFormSheet
      open={open}
      onOpenChange={(next) => !next && onClose()}
      title={record ? t(`postal.${kind}_edit`) : t(`postal.${kind}_add`)}
      form={form}
      pending={save.isPending}
      onSubmit={(values) =>
        save.mutate(values, {
          onSuccess: (saved) => {
            toast.success(record ? t("saved") : t("created"));
            if (record) onClose();
            else onCreated(saved);
          },
          onError: (error) => applyServerErrors(error, form.setError, POSTAL_FIELDS),
        })
      }
    >
      <TextField
        control={form.control}
        name={kind === "dispatch" ? "to_title" : "from_title"}
        label={t(kind === "dispatch" ? "postal.to_title" : "postal.from_title")}
        required
      />
      <TextField
        control={form.control}
        name={kind === "dispatch" ? "from_title" : "to_title"}
        label={t(kind === "dispatch" ? "postal.from_title" : "postal.to_title")}
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField control={form.control} name="reference_no" label={t("postal.reference_no")} />
        <DateField control={form.control} name="postal_date" label={t("postal.date")} required />
      </div>
      <TextareaField control={form.control} name="address" label={t("address")} rows={2} />
      <TextareaField control={form.control} name="note" label={t("note")} rows={2} />
      {current ? (
        <AttachmentControl
          label={t("attachment")}
          file={current.attachment}
          perm={PERMS[kind].edit}
          pending={upload.isPending || removeFile.isPending}
          onUpload={(file) =>
            upload.mutate(file, {
              onSuccess: (updated) => {
                setCurrent(updated);
                toast.success(t("file_uploaded"));
              },
            })
          }
          onDownload={() =>
            void safeDownload(
              () =>
                frontOfficeApi.downloadPostal(
                  kind,
                  current.id,
                  current.attachment?.original_name ?? "attachment",
                ),
              t("download_failed"),
            )
          }
          onRemove={() =>
            removeFile.mutate(undefined, {
              onSuccess: (updated) => {
                setCurrent(updated);
                toast.success(t("file_removed"));
              },
            })
          }
        />
      ) : (
        <p className="text-xs text-muted-foreground">{t("save_first_attachment")}</p>
      )}
    </EntityFormSheet>
  );
}
