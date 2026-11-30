"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { Paperclip, Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import {
  AsyncCombobox,
  DateField,
  EntityFormSheet,
  SelectField,
  TextField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { toIsoDate } from "@/lib/format";
import { Can, useCan } from "@/lib/permissions";

import { frontOfficeApi, useComplaints, useFrontOfficeMutation } from "../api";
import {
  COMPLAINT_STATUSES,
  blankToNull,
  complaintFormSchema,
  type Complaint,
  type ComplaintFormValues,
  type ComplaintStatus,
  type Lookup,
} from "../schemas";
import {
  AttachmentControl,
  ComplaintStatusBadge,
  DateRangeFilter,
  LookupSelectField,
  StaffSelectField,
  safeDownload,
  type DateRange,
} from "./shared";

interface Filters extends DateRange {
  status?: ComplaintStatus;
  complaint_type_id?: number;
}

const COMPLAINT_FIELDS = [
  "complaint_type_id",
  "source_id",
  "complainant_name",
  "phone",
  "email",
  "complaint_date",
  "description",
  "assigned_staff_id",
  "action_taken",
  "note",
  "status",
  "resolved_on",
] as const;

function emptyComplaint(): ComplaintFormValues {
  return {
    complaint_type_id: null,
    source_id: null,
    complainant_name: "",
    phone: "",
    email: "",
    complaint_date: toIsoDate(new Date()),
    description: "",
    assigned_staff_id: null,
    action_taken: "",
    note: "",
    status: "open",
    resolved_on: null,
  };
}

function toForm(c: Complaint): ComplaintFormValues {
  return {
    complaint_type_id: c.complaint_type?.id ?? null,
    source_id: c.source?.id ?? null,
    complainant_name: c.complainant_name,
    phone: c.phone ?? "",
    email: c.email ?? "",
    complaint_date: c.complaint_date,
    description: c.description ?? "",
    assigned_staff_id: c.assigned_staff?.id ?? null,
    action_taken: c.action_taken ?? "",
    note: c.note ?? "",
    status: c.status,
    resolved_on: c.resolved_on,
  };
}

/** Complaints register: type, source, assignee, action taken, status and resolution. */
export function ComplaintsPage() {
  const t = useTranslations("frontOffice");
  const tCommon = useTranslations("common");
  const can = useCan();
  const table = useDataTableState({ defaultSort: "-complaint_date" });
  const [filters, setFilters] = useState<Filters>({});
  const query = useComplaints({ ...table.params, ...filters });
  const [editing, setEditing] = useState<Complaint | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<Complaint | null>(null);
  const remove = useFrontOfficeMutation((id: number) => frontOfficeApi.deleteComplaint(id));
  const update = (next: Filters) => {
    setFilters(next);
    table.resetPage();
  };

  const columns = useMemo<ColumnDef<Complaint>[]>(
    () => [
      {
        accessorKey: "complainant_name",
        header: t("complaints.complainant"),
        enableSorting: true,
        enableHiding: false,
        cell: ({ row }) => (
          <div>
            {/* Plain text: React escapes it (legacy rendered complaint HTML unescaped). */}
            <span className="block font-medium">{row.original.complainant_name}</span>
            {row.original.phone ? (
              <span className="block text-xs text-muted-foreground" dir="ltr">
                {row.original.phone}
              </span>
            ) : null}
          </div>
        ),
      },
      {
        id: "type",
        header: t("complaints.type"),
        meta: { csv: (row) => row.complaint_type?.name ?? "" },
        cell: ({ row }) => row.original.complaint_type?.name ?? "—",
      },
      {
        accessorKey: "description",
        header: t("description"),
        cell: ({ row }) => (
          <span className="line-clamp-2 max-w-xs whitespace-pre-wrap">
            {row.original.description ?? "—"}
          </span>
        ),
      },
      {
        accessorKey: "complaint_date",
        header: t("complaints.date"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.complaint_date} />,
      },
      {
        id: "assigned",
        header: t("assigned_to"),
        meta: { csv: (row) => row.assigned_staff?.name ?? "" },
        cell: ({ row }) => row.original.assigned_staff?.name ?? "—",
      },
      {
        accessorKey: "status",
        header: t("status"),
        enableSorting: true,
        meta: { csv: (row) => t(`complaint_status.${row.status}`) },
        cell: ({ row }) => (
          <div className="space-y-1">
            <ComplaintStatusBadge status={row.original.status} />
            {row.original.resolved_on ? (
              <span className="block text-xs text-muted-foreground">
                <DateText value={row.original.resolved_on} />
              </span>
            ) : null}
          </div>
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
    [t],
  );

  return (
    <RequirePermission perm="complaint:view">
      <PageHeader
        title={t("complaints.title")}
        description={t("complaints.description")}
        actions={
          <Can perm="complaint:add">
            <Button onClick={() => setEditing(null)}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("complaints.add")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("complaints.title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="complaints"
        toolbar={
          <>
            <Select
              value={filters.status ?? "all"}
              onValueChange={(v) =>
                update({ ...filters, status: v === "all" ? undefined : (v as ComplaintStatus) })
              }
            >
              <SelectTrigger className="w-40" aria-label={t("status")}>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">{t("all_statuses")}</SelectItem>
                {COMPLAINT_STATUSES.map((s) => (
                  <SelectItem key={s} value={s}>
                    {t(`complaint_status.${s}`)}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <div className="w-48">
              <AsyncCombobox<Lookup>
                endpoint="/front-office/setup/complaint-types"
                toOption={(s) => ({ value: s.id, label: s.name })}
                value={filters.complaint_type_id ?? null}
                onChange={(v) =>
                  update({ ...filters, complaint_type_id: typeof v === "number" ? v : undefined })
                }
                placeholder={t("complaints.any_type")}
                aria-label={t("complaints.type")}
              />
            </div>
            <DateRangeFilter
              value={filters}
              onChange={(range) => update({ ...filters, ...range })}
            />
          </>
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: tCommon("edit"),
                icon: Pencil,
                onSelect: () => setEditing(row),
                hidden: !can("complaint:edit"),
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setDeleting(row),
                hidden: !can("complaint:delete"),
              },
            ]}
          />
        )}
      />
      <ComplaintFormSheet
        complaint={editing}
        onClose={() => setEditing(undefined)}
        onCreated={(c) => setEditing(c)}
      />
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_title", { name: deleting.complainant_name })}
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

export function ComplaintFormSheet({
  complaint,
  onClose,
  onCreated,
}: {
  complaint: Complaint | null | undefined;
  onClose: () => void;
  onCreated: (complaint: Complaint) => void;
}) {
  const t = useTranslations("frontOffice");
  const open = complaint !== undefined;
  const [current, setCurrent] = useState<Complaint | null>(null);
  const form = useForm<ComplaintFormValues>({
    resolver: zodResolver(complaintFormSchema),
    defaultValues: emptyComplaint(),
  });
  const status = useWatch({ control: form.control, name: "status" });
  const save = useFrontOfficeMutation((values: ComplaintFormValues) => {
    const body = blankToNull({
      ...values,
      resolved_on:
        values.status === "resolved" || values.status === "closed" ? values.resolved_on : null,
    });
    return complaint
      ? frontOfficeApi.updateComplaint(complaint.id, body)
      : frontOfficeApi.createComplaint(body);
  });
  const upload = useFrontOfficeMutation((file: File) =>
    frontOfficeApi.uploadComplaint(complaint?.id ?? 0, file),
  );
  const removeFile = useFrontOfficeMutation(() =>
    frontOfficeApi.removeComplaint(complaint?.id ?? 0),
  );
  useEffect(() => {
    if (open) {
      form.reset(complaint ? toForm(complaint) : emptyComplaint());
      setCurrent(complaint ?? null);
    }
  }, [open, complaint, form]);
  const closed = status === "resolved" || status === "closed";

  return (
    <EntityFormSheet
      open={open}
      onOpenChange={(next) => !next && onClose()}
      title={complaint ? t("complaints.edit") : t("complaints.add")}
      form={form}
      pending={save.isPending}
      onSubmit={(values) =>
        save.mutate(values, {
          onSuccess: (saved) => {
            toast.success(complaint ? t("saved") : t("created"));
            if (complaint) onClose();
            else onCreated(saved);
          },
          onError: (error) => applyServerErrors(error, form.setError, COMPLAINT_FIELDS),
        })
      }
    >
      <TextField
        control={form.control}
        name="complainant_name"
        label={t("complaints.complainant")}
        required
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField control={form.control} name="phone" label={t("phone")} type="tel" dir="ltr" />
        <TextField control={form.control} name="email" label={t("email")} type="email" dir="ltr" />
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <LookupSelectField
          control={form.control}
          name="complaint_type_id"
          kind="complaint-types"
          label={t("complaints.type")}
          initial={complaint?.complaint_type}
        />
        <LookupSelectField
          control={form.control}
          name="source_id"
          kind="sources"
          label={t("complaints.source")}
          initial={complaint?.source}
        />
      </div>
      <DateField
        control={form.control}
        name="complaint_date"
        label={t("complaints.date")}
        required
      />
      <TextareaField control={form.control} name="description" label={t("description")} rows={4} />
      <StaffSelectField
        control={form.control}
        name="assigned_staff_id"
        label={t("assigned_to")}
        initial={complaint?.assigned_staff}
      />
      <TextareaField
        control={form.control}
        name="action_taken"
        label={t("complaints.action_taken")}
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <SelectField
          control={form.control}
          name="status"
          label={t("status")}
          required
          options={COMPLAINT_STATUSES.map((s) => ({ value: s, label: t(`complaint_status.${s}`) }))}
        />
        {closed ? (
          <DateField
            control={form.control}
            name="resolved_on"
            label={t("complaints.resolved_on")}
            description={t("complaints.resolved_on_hint")}
          />
        ) : null}
      </div>
      <TextareaField control={form.control} name="note" label={t("note")} rows={2} />
      {current ? (
        <AttachmentControl
          label={t("attachment")}
          file={current.attachment}
          perm="complaint:edit"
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
                frontOfficeApi.downloadComplaint(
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
