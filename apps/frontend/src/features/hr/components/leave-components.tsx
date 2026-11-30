"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useTranslations } from "next-intl";
import { type ReactNode, useEffect } from "react";
import { useForm, useWatch } from "react-hook-form";
import { toast } from "sonner";

import {
  DateField,
  EntityFormDialog,
  SelectField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";

import { useLeaveTypes, useWorkingDays } from "../api";
import {
  leaveRequestFormSchema,
  type LeaveBalances,
  type LeaveRequestFormValues,
} from "../schemas";

export function LeaveBalancesTable({
  data,
  isPending,
  error,
  onRetry,
}: {
  data: LeaveBalances | undefined;
  isPending: boolean;
  error: unknown;
  onRetry: () => void;
}) {
  const t = useTranslations("hr");
  if (isPending) return <Skeleton className="h-24 w-full" />;
  if (error) return <ErrorState error={error} onRetry={onRetry} />;
  if (!data || data.balances.length === 0) return <EmptyState title={t("no_leave_types")} />;
  return (
    <div className="overflow-x-auto rounded-md border">
      <Table aria-label={t("leave_balances")}>
        <TableHeader>
          <TableRow>
            <TableHead>{t("leave_type")}</TableHead>
            <TableHead className="text-end">{t("allocated")}</TableHead>
            <TableHead className="text-end">{t("used")}</TableHead>
            <TableHead className="text-end">{t("pending")}</TableHead>
            <TableHead className="text-end">{t("available")}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {data.balances.map((b) => (
            <TableRow key={b.leave_type_id}>
              <TableCell>
                {b.leave_type_name}
                {!b.is_paid ? (
                  <span className="ms-2 text-xs text-muted-foreground">{t("unpaid")}</span>
                ) : null}
              </TableCell>
              <TableCell className="text-end tabular-nums">
                {b.is_paid ? b.allocated : "—"}
              </TableCell>
              <TableCell className="text-end tabular-nums">{b.used}</TableCell>
              <TableCell className="text-end tabular-nums">{b.pending}</TableCell>
              <TableCell className="text-end font-medium tabular-nums">
                {b.is_paid ? b.available : "—"}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

const EMPTY: LeaveRequestFormValues = {
  leave_type_id: null,
  start_date: "",
  end_date: "",
  reason: "",
};

export interface LeaveRequestSubmit {
  leave_type_id: number;
  start_date: string;
  end_date: string;
  reason?: string;
}

/** Apply-for-leave form. Working days are computed by the server (weekends excluded). */
export function LeaveRequestDialog({
  open,
  onOpenChange,
  onSubmit,
  pending,
  title,
  initialValues,
  children,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onSubmit: (
    values: LeaveRequestSubmit,
    callbacks: { onSuccess: () => void; onError: (error: unknown) => void },
  ) => void;
  pending: boolean;
  title?: string;
  /** Prefill (e.g. "apply again" or tests). */
  initialValues?: Partial<LeaveRequestFormValues>;
  /** Extra fields (e.g. a staff picker for admins). */
  children?: ReactNode;
}) {
  const t = useTranslations("hr");
  const types = useLeaveTypes(true, open);
  const form = useForm<LeaveRequestFormValues>({
    resolver: zodResolver(leaveRequestFormSchema),
    defaultValues: EMPTY,
  });
  useEffect(() => {
    if (open) form.reset({ ...EMPTY, ...initialValues });
  }, [open, form, initialValues]);
  const [start, end] = useWatch({ control: form.control, name: ["start_date", "end_date"] });
  const days = useWorkingDays(start, end);

  return (
    <EntityFormDialog
      open={open}
      onOpenChange={onOpenChange}
      title={title ?? t("apply_leave")}
      form={form}
      pending={pending}
      submitLabel={t("submit_request")}
      onSubmit={(values) =>
        onSubmit(
          {
            leave_type_id: values.leave_type_id ?? 0,
            start_date: values.start_date,
            end_date: values.end_date,
            reason: values.reason || undefined,
          },
          {
            onSuccess: () => {
              toast.success(t("leave_submitted"));
              onOpenChange(false);
            },
            onError: (error) =>
              applyServerErrors(error, form.setError, [
                "leave_type_id",
                "start_date",
                "end_date",
                "reason",
              ]),
          },
        )
      }
    >
      {children}
      <SelectField
        control={form.control}
        name="leave_type_id"
        label={t("leave_type")}
        required
        numeric
        placeholder={t("choose_leave_type")}
        options={(types.data ?? []).map((lt) => ({
          value: String(lt.id),
          label: lt.is_paid ? lt.name : `${lt.name} (${t("unpaid")})`,
        }))}
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <DateField control={form.control} name="start_date" label={t("start_date")} required />
        <DateField control={form.control} name="end_date" label={t("end_date")} required />
      </div>
      <p className="text-sm text-muted-foreground" aria-live="polite" data-testid="working-days">
        {days.data ? t("working_days_count", { count: days.data.days }) : t("working_days_hint")}
      </p>
      <TextareaField control={form.control} name="reason" label={t("reason")} />
    </EntityFormDialog>
  );
}
