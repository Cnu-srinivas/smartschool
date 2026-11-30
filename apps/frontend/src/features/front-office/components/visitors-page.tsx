"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { IdCard, LogOut, Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import {
  DateField,
  EntityFormSheet,
  NumberField,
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

import { frontOfficeApi, useFrontOfficeMutation, useVisitors } from "../api";
import {
  blankToNull,
  visitorFormSchema,
  type MeetingWith,
  type Visitor,
  type VisitorFormValues,
} from "../schemas";
import {
  AttachmentControl,
  DateRangeFilter,
  LookupSelectField,
  StaffSelectField,
  StudentSelectField,
  safeDownload,
  shortTime,
  type DateRange,
} from "./shared";

interface Filters extends DateRange {
  meeting_with?: MeetingWith;
  checked_out?: boolean;
}

const VISITOR_FIELDS = [
  "purpose_id",
  "name",
  "phone",
  "email",
  "id_proof",
  "number_of_persons",
  "visit_date",
  "check_in_time",
  "check_out_time",
  "meeting_with",
  "staff_id",
  "student_id",
  "note",
] as const;

function nowTime() {
  const now = new Date();
  return `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
}

function emptyVisitor(): VisitorFormValues {
  return {
    purpose_id: null,
    name: "",
    phone: "",
    email: "",
    id_proof: "",
    number_of_persons: 1,
    visit_date: toIsoDate(new Date()),
    check_in_time: nowTime(),
    check_out_time: "",
    meeting_with: "staff",
    staff_id: null,
    student_id: null,
    note: "",
  };
}

function toForm(v: Visitor): VisitorFormValues {
  return {
    purpose_id: v.purpose?.id ?? null,
    name: v.name,
    phone: v.phone ?? "",
    email: v.email ?? "",
    id_proof: v.id_proof ?? "",
    number_of_persons: v.number_of_persons,
    visit_date: v.visit_date,
    check_in_time: shortTime(v.check_in_time),
    check_out_time: shortTime(v.check_out_time),
    meeting_with: v.meeting_with,
    staff_id: v.staff?.id ?? null,
    student_id: v.student?.id ?? null,
    note: v.note ?? "",
  };
}

export function visitorBody(values: VisitorFormValues) {
  return blankToNull({
    ...values,
    staff_id: values.meeting_with === "staff" ? values.staff_id : null,
    student_id: values.meeting_with === "student" ? values.student_id : null,
  });
}

/** Visitor book: who came, whom they met, ID proof, check-in / check-out. */
export function VisitorsPage() {
  const t = useTranslations("frontOffice");
  const tCommon = useTranslations("common");
  const can = useCan();
  const table = useDataTableState({ defaultSort: "-visit_date" });
  const [filters, setFilters] = useState<Filters>({});
  const query = useVisitors({ ...table.params, ...filters });
  const [editing, setEditing] = useState<Visitor | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<Visitor | null>(null);
  const remove = useFrontOfficeMutation((id: number) => frontOfficeApi.deleteVisitor(id));
  const checkOut = useFrontOfficeMutation((id: number) => frontOfficeApi.checkOut(id));

  const update = (next: Filters) => {
    setFilters(next);
    table.resetPage();
  };

  const columns = useMemo<ColumnDef<Visitor>[]>(
    () => [
      {
        accessorKey: "name",
        header: t("visitors.name"),
        enableSorting: true,
        enableHiding: false,
        cell: ({ row }) => (
          <div>
            <span className="block font-medium">{row.original.name}</span>
            {row.original.phone ? (
              <span className="block text-xs text-muted-foreground" dir="ltr">
                {row.original.phone}
              </span>
            ) : null}
          </div>
        ),
      },
      {
        id: "purpose",
        header: t("visitors.purpose"),
        meta: { csv: (row) => row.purpose?.name ?? "" },
        cell: ({ row }) => row.original.purpose?.name ?? "—",
      },
      {
        id: "meeting",
        header: t("visitors.meeting_with"),
        meta: { csv: (row) => row.staff?.name ?? row.student?.full_name ?? "" },
        cell: ({ row }) => {
          const v = row.original;
          if (v.staff) return v.staff.name;
          if (v.student)
            return (
              <span>
                {v.student.full_name}
                {v.student.class_section_label ? (
                  <span className="block text-xs text-muted-foreground">
                    {v.student.class_section_label}
                  </span>
                ) : null}
              </span>
            );
          return t("meeting.other");
        },
      },
      {
        accessorKey: "visit_date",
        header: t("visitors.visit_date"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.visit_date} />,
      },
      {
        accessorKey: "check_in_time",
        header: t("visitors.in_out"),
        enableSorting: true,
        meta: {
          csv: (row) => `${shortTime(row.check_in_time)}-${shortTime(row.check_out_time)}`,
        },
        cell: ({ row }) => (
          <span className="tabular-nums" dir="ltr">
            {shortTime(row.original.check_in_time) || "—"} –{" "}
            {shortTime(row.original.check_out_time) || "…"}
          </span>
        ),
      },
      {
        accessorKey: "number_of_persons",
        header: t("visitors.persons"),
        cell: ({ row }) => <span className="tabular-nums">{row.original.number_of_persons}</span>,
      },
      {
        id: "id_proof",
        header: t("visitors.id_proof"),
        meta: { csv: (row) => row.id_proof ?? "" },
        cell: ({ row }) => (
          <span className="inline-flex items-center gap-1">
            {row.original.id_proof ?? "—"}
            {row.original.id_proof_file ? (
              <IdCard
                className="size-4 text-muted-foreground"
                aria-label={t("visitors.has_scan")}
              />
            ) : null}
          </span>
        ),
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm="visitor_book:view">
      <PageHeader
        title={t("visitors.title")}
        description={t("visitors.description")}
        actions={
          <Can perm="visitor_book:add">
            <Button onClick={() => setEditing(null)}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("visitors.add")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("visitors.title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="visitor-book"
        toolbar={
          <>
            <Select
              value={filters.meeting_with ?? "all"}
              onValueChange={(v) =>
                update({ ...filters, meeting_with: v === "all" ? undefined : (v as MeetingWith) })
              }
            >
              <SelectTrigger className="w-40" aria-label={t("visitors.meeting_with")}>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">{t("visitors.anyone")}</SelectItem>
                {(["staff", "student", "other"] as const).map((m) => (
                  <SelectItem key={m} value={m}>
                    {t(`meeting.${m}`)}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Select
              value={filters.checked_out === undefined ? "all" : filters.checked_out ? "out" : "in"}
              onValueChange={(v) =>
                update({ ...filters, checked_out: v === "all" ? undefined : v === "out" })
              }
            >
              <SelectTrigger className="w-40" aria-label={t("visitors.presence")}>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">{t("visitors.all_visitors")}</SelectItem>
                <SelectItem value="in">{t("visitors.still_inside")}</SelectItem>
                <SelectItem value="out">{t("visitors.checked_out")}</SelectItem>
              </SelectContent>
            </Select>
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
                label: t("visitors.check_out"),
                icon: LogOut,
                onSelect: () =>
                  checkOut.mutate(row.id, {
                    onSuccess: () => toast.success(t("visitors.checked_out_toast")),
                  }),
                hidden: !can("visitor_book:edit") || row.check_out_time !== null,
              },
              {
                label: tCommon("edit"),
                icon: Pencil,
                onSelect: () => setEditing(row),
                hidden: !can("visitor_book:edit"),
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setDeleting(row),
                hidden: !can("visitor_book:delete"),
              },
            ]}
          />
        )}
      />
      <VisitorFormSheet
        visitor={editing}
        onClose={() => setEditing(undefined)}
        onSaved={(visitor, created) => {
          // After creating, stay open on the saved record so the ID proof can be attached.
          if (created) setEditing(visitor);
          else setEditing(undefined);
        }}
      />
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_title", { name: deleting.name })}
          description={t("visitors.delete_description")}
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

function VisitorFormSheet({
  visitor,
  onClose,
  onSaved,
}: {
  visitor: Visitor | null | undefined;
  onClose: () => void;
  onSaved: (visitor: Visitor, created: boolean) => void;
}) {
  const t = useTranslations("frontOffice");
  const open = visitor !== undefined;
  const [current, setCurrent] = useState<Visitor | null>(null);
  const form = useForm<VisitorFormValues>({
    resolver: zodResolver(visitorFormSchema),
    defaultValues: emptyVisitor(),
  });
  const meetingWith = useWatch({ control: form.control, name: "meeting_with" });
  const save = useFrontOfficeMutation((values: VisitorFormValues) =>
    visitor
      ? frontOfficeApi.updateVisitor(visitor.id, visitorBody(values))
      : frontOfficeApi.createVisitor(visitorBody(values)),
  );
  const upload = useFrontOfficeMutation((file: File) =>
    frontOfficeApi.uploadIdProof(visitor?.id ?? 0, file),
  );
  const removeFile = useFrontOfficeMutation(() => frontOfficeApi.removeIdProof(visitor?.id ?? 0));

  useEffect(() => {
    if (open) {
      form.reset(visitor ? toForm(visitor) : emptyVisitor());
      setCurrent(visitor ?? null);
    }
  }, [open, visitor, form]);

  return (
    <EntityFormSheet
      open={open}
      onOpenChange={(next) => !next && onClose()}
      title={visitor ? t("visitors.edit") : t("visitors.add")}
      form={form}
      pending={save.isPending}
      onSubmit={(values) =>
        save.mutate(values, {
          onSuccess: (saved) => {
            toast.success(visitor ? t("saved") : t("created"));
            onSaved(saved, !visitor);
          },
          onError: (error) => applyServerErrors(error, form.setError, VISITOR_FIELDS),
        })
      }
    >
      <LookupSelectField
        control={form.control}
        name="purpose_id"
        kind="visitor-purposes"
        label={t("visitors.purpose")}
        initial={visitor?.purpose}
      />
      <TextField control={form.control} name="name" label={t("visitors.name")} required />
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField control={form.control} name="phone" label={t("phone")} type="tel" dir="ltr" />
        <TextField control={form.control} name="email" label={t("email")} type="email" dir="ltr" />
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField
          control={form.control}
          name="id_proof"
          label={t("visitors.id_proof")}
          description={t("visitors.id_proof_hint")}
        />
        <NumberField
          control={form.control}
          name="number_of_persons"
          label={t("visitors.persons")}
          min={1}
          max={500}
          required
        />
      </div>
      <div className="grid gap-4 sm:grid-cols-3">
        <DateField
          control={form.control}
          name="visit_date"
          label={t("visitors.visit_date")}
          required
        />
        <TextField
          control={form.control}
          name="check_in_time"
          label={t("visitors.check_in")}
          type="time"
          dir="ltr"
        />
        <TextField
          control={form.control}
          name="check_out_time"
          label={t("visitors.check_out_time")}
          type="time"
          dir="ltr"
        />
      </div>
      <SelectField
        control={form.control}
        name="meeting_with"
        label={t("visitors.meeting_with")}
        required
        options={(["staff", "student", "other"] as const).map((m) => ({
          value: m,
          label: t(`meeting.${m}`),
        }))}
      />
      {meetingWith === "staff" ? (
        <StaffSelectField
          control={form.control}
          name="staff_id"
          label={t("meeting.staff")}
          initial={visitor?.staff}
          required
        />
      ) : null}
      {meetingWith === "student" ? (
        <StudentSelectField
          control={form.control}
          name="student_id"
          label={t("meeting.student")}
          initial={visitor?.student}
          required
        />
      ) : null}
      <TextareaField control={form.control} name="note" label={t("note")} rows={2} />
      {current ? (
        <AttachmentControl
          label={t("visitors.id_proof_scan")}
          file={current.id_proof_file}
          perm="visitor_book:edit"
          pending={upload.isPending || removeFile.isPending}
          accept=".pdf,.jpg,.jpeg,.png,.webp"
          hint={t("visitors.id_proof_scan_hint")}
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
                frontOfficeApi.downloadIdProof(
                  current.id,
                  current.id_proof_file?.original_name ?? "id-proof",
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
        <p className="text-xs text-muted-foreground">{t("visitors.save_first")}</p>
      )}
    </EntityFormSheet>
  );
}
