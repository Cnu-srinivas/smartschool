"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { Check, Plus, Trash2, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import {
  DateField,
  EntityFormDialog,
  SelectField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { api } from "@/lib/api-client";
import { Can, usePermission } from "@/lib/permissions";

import { useAttendanceClassSections, useLeaveMutations, useLeaves } from "../api";
import type { ClassSectionOption, LeaveRequest, LeaveStatus } from "../schemas";
import { OptionSelect } from "./option-select";

const STATUSES: LeaveStatus[] = ["pending", "approved", "rejected", "cancelled"];

type Dialog =
  { kind: "create" } | { kind: "approve" | "reject" | "delete"; leave: LeaveRequest } | null;

export function LeaveRequestsPage() {
  const t = useTranslations("attendance");
  const tCommon = useTranslations("common");
  const tStatus = useTranslations("status");
  const table = useDataTableState({ defaultSort: "-created_at" });
  const [status, setStatus] = useState<LeaveStatus | null>("pending");
  const [classSectionId, setClassSectionId] = useState<number | null>(null);
  const sections = useAttendanceClassSections();
  const query = useLeaves({
    ...table.params,
    status: status ?? undefined,
    class_section_id: classSectionId ?? undefined,
  });
  const { approve, reject, remove } = useLeaveMutations();
  const canEdit = usePermission("student_leave", "edit");
  const canDelete = usePermission("student_leave", "delete");
  const [dialog, setDialog] = useState<Dialog>(null);
  const [note, setNote] = useState("");

  const columns = useMemo<ColumnDef<LeaveRequest>[]>(
    () => [
      {
        accessorKey: "student_name",
        header: t("student"),
        enableHiding: false,
        cell: ({ row }) => (
          <div>
            <div className="font-medium">{row.original.student_name}</div>
            <div className="text-xs text-muted-foreground">
              {row.original.admission_no} · {row.original.class_section_label}
            </div>
          </div>
        ),
      },
      {
        accessorKey: "from_date",
        header: t("from_date"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.from_date} />,
      },
      {
        accessorKey: "to_date",
        header: t("to_date"),
        cell: ({ row }) => <DateText value={row.original.to_date} />,
      },
      { accessorKey: "days", header: t("days") },
      {
        accessorKey: "reason",
        header: t("reason"),
        cell: ({ row }) => <span className="line-clamp-2 max-w-xs">{row.original.reason}</span>,
      },
      {
        accessorKey: "status",
        header: t("status"),
        enableSorting: true,
        meta: { csv: (row) => tStatus(row.status) },
        cell: ({ row }) => <StatusBadge status={row.original.status} />,
      },
      {
        accessorKey: "created_at",
        header: t("applied_on"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.created_at} withTime />,
      },
    ],
    [t, tStatus],
  );

  const close = () => {
    setDialog(null);
    setNote("");
  };

  const review = () => {
    if (!dialog || dialog.kind === "create") return;
    const payload = { id: dialog.leave.id, note: note.trim() || null };
    const done = (message: string) => () => {
      toast.success(message);
      close();
    };
    if (dialog.kind === "approve") {
      approve.mutate(payload, { onSuccess: done(t("leave_approved")) });
    } else if (dialog.kind === "reject") {
      reject.mutate(payload, { onSuccess: done(t("leave_rejected")) });
    } else {
      remove.mutate(dialog.leave.id, { onSuccess: done(t("leave_deleted")) });
    }
  };

  const toolbar = (
    <>
      <OptionSelect
        label={t("status")}
        options={STATUSES.map((s, i) => ({ id: i, label: tStatus(s) }))}
        value={status === null ? null : STATUSES.indexOf(status)}
        onChange={(v) => {
          setStatus(v === null ? null : (STATUSES[v] ?? null));
          table.resetPage();
        }}
        allowEmpty
        className="sm:w-40"
      />
      <OptionSelect
        label={t("class_section")}
        options={sections.data}
        value={classSectionId}
        onChange={(v) => {
          setClassSectionId(v);
          table.resetPage();
        }}
        allowEmpty
      />
    </>
  );

  return (
    <RequirePermission perm="student_leave:view">
      <PageHeader
        title={t("leave_title")}
        description={t("leave_description")}
        actions={
          <Can perm="student_leave:add">
            <Button onClick={() => setDialog({ kind: "create" })}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("add_leave")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("leave_title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="student-leave"
        toolbar={toolbar}
        rowActions={(leave) => (
          <RowActions
            actions={[
              {
                label: t("approve"),
                icon: Check,
                onSelect: () => setDialog({ kind: "approve", leave }),
                hidden: !canEdit || leave.status !== "pending",
              },
              {
                label: t("reject"),
                icon: X,
                onSelect: () => setDialog({ kind: "reject", leave }),
                hidden: !canEdit || !["pending", "approved"].includes(leave.status),
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setDialog({ kind: "delete", leave }),
                hidden: !canDelete,
              },
            ]}
          />
        )}
      />
      {dialog && dialog.kind !== "create" ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && close()}
          title={t(`${dialog.kind}_leave_title`, { name: dialog.leave.student_name })}
          description={
            dialog.kind === "delete" ? (
              t("delete_leave_description")
            ) : (
              <span className="flex flex-col gap-2">
                <span>{dialog.leave.reason}</span>
                <Textarea
                  aria-label={t("review_note")}
                  placeholder={t("review_note")}
                  value={note}
                  maxLength={1000}
                  onChange={(e) => setNote(e.target.value)}
                />
              </span>
            )
          }
          confirmLabel={dialog.kind === "delete" ? tCommon("delete") : t(dialog.kind)}
          destructive={dialog.kind !== "approve"}
          pending={approve.isPending || reject.isPending || remove.isPending}
          onConfirm={review}
        />
      ) : null}
      <LeaveFormDialog
        open={dialog?.kind === "create"}
        onOpenChange={(open) => !open && close()}
        sections={sections.data ?? []}
      />
    </RequirePermission>
  );
}

const leaveFormSchema = z
  .object({
    class_section_id: z.number({ message: "required" }).int().positive("required"),
    enrollment_id: z.number({ message: "required" }).int().positive("required"),
    from_date: z.string().min(1, "required"),
    to_date: z.string().min(1, "required"),
    reason: z.string().trim().min(1, "required").max(2000, "too_long"),
  })
  .refine((v) => !v.from_date || !v.to_date || v.to_date >= v.from_date, {
    path: ["to_date"],
    message: "end_before_start",
  });
type LeaveFormValues = z.infer<typeof leaveFormSchema>;

function LeaveFormDialog({
  open,
  onOpenChange,
  sections,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  sections: readonly ClassSectionOption[];
}) {
  const t = useTranslations("attendance");
  const { create } = useLeaveMutations();
  const form = useForm<LeaveFormValues>({
    resolver: zodResolver(leaveFormSchema),
    defaultValues: { reason: "", from_date: "", to_date: "" } as LeaveFormValues,
  });
  const classSectionId = useWatch({ control: form.control, name: "class_section_id" });
  const students = useQuery({
    queryKey: ["attendance", "roster", classSectionId],
    queryFn: () =>
      api.get<ClassSectionOption[]>(`/attendance/class-sections/${classSectionId}/students`),
    enabled: open && Boolean(classSectionId),
  });

  useEffect(() => {
    if (open) form.reset({ reason: "", from_date: "", to_date: "" } as LeaveFormValues);
  }, [open, form]);

  return (
    <EntityFormDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("add_leave")}
      form={form}
      pending={create.isPending}
      onSubmit={({ class_section_id: _cs, ...values }) =>
        create.mutate(values, {
          onSuccess: () => {
            toast.success(t("leave_created"));
            onOpenChange(false);
          },
          onError: (error) =>
            applyServerErrors(error, form.setError, [
              "enrollment_id",
              "from_date",
              "to_date",
              "reason",
            ]),
        })
      }
    >
      <SelectField
        control={form.control}
        name="class_section_id"
        label={t("class_section")}
        options={sections.map((s) => ({ value: String(s.id), label: s.label }))}
        numeric
        required
      />
      <SelectField
        control={form.control}
        name="enrollment_id"
        label={t("student")}
        options={(students.data ?? []).map((s) => ({ value: String(s.id), label: s.label }))}
        numeric
        required
        disabled={!classSectionId}
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <DateField control={form.control} name="from_date" label={t("from_date")} required />
        <DateField control={form.control} name="to_date" label={t("to_date")} required />
      </div>
      <TextareaField control={form.control} name="reason" label={t("reason")} required />
    </EntityFormDialog>
  );
}
