"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { CalendarPlus, Download, FileText, Plus } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { DateField, EntityFormDialog, TextareaField, applyServerErrors } from "@/components/form";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { isApiError } from "@/lib/api-client";

import { portalApi, useApplyLeave, useCancelLeave, usePortalLeaves } from "../api";
import {
  leaveFormSchema,
  type LeaveFormValues,
  type LeaveRequest,
  type PortalUpload,
} from "../schemas";
import { useDownloadToast } from "./profile-page";
import { PortalErrorState, PortalSection, SectionSkeleton } from "./portal-section";
import { AttachmentInput, SimplePager } from "./shared";

const PAGE_SIZE = 10;
const EMPTY: LeaveFormValues = { from_date: "", to_date: "", reason: "", document_file_id: null };

function ApplyLeaveDialog({
  studentId,
  open,
  onOpenChange,
}: {
  studentId: number;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("portal.leave");
  const tErrors = useTranslations("errors");
  const mutation = useApplyLeave(studentId);
  const [attachment, setAttachment] = useState<PortalUpload | null>(null);
  const form = useForm<LeaveFormValues>({
    resolver: zodResolver(leaveFormSchema),
    defaultValues: EMPTY,
  });

  useEffect(() => {
    if (open) {
      form.reset(EMPTY);
      setAttachment(null);
    }
  }, [open, form]);

  const onSubmit = (values: LeaveFormValues) =>
    mutation.mutate(
      { ...values, document_file_id: attachment?.id ?? null },
      {
        onSuccess: () => {
          toast.success(t("applied"));
          onOpenChange(false);
        },
        onError: (error) => {
          if (!isApiError(error)) return void toast.error(tErrors("generic"));
          const mapped = applyServerErrors(error, form.setError, [
            "from_date",
            "to_date",
            "reason",
          ]);
          if (!mapped) toast.error(error.message);
        },
      },
    );

  return (
    <EntityFormDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("apply")}
      description={t("apply_description")}
      form={form}
      onSubmit={onSubmit}
      pending={mutation.isPending}
      submitLabel={t("submit")}
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <DateField control={form.control} name="from_date" label={t("from")} required />
        <DateField control={form.control} name="to_date" label={t("to")} required />
      </div>
      <TextareaField control={form.control} name="reason" label={t("reason")} rows={4} required />
      <AttachmentInput
        label={t("document")}
        value={attachment}
        onChange={setAttachment}
        disabled={mutation.isPending}
      />
    </EntityFormDialog>
  );
}

function LeaveCard({
  leave,
  studentId,
  onCancel,
}: {
  leave: LeaveRequest;
  studentId: number;
  onCancel: (leave: LeaveRequest) => void;
}) {
  const t = useTranslations("portal.leave");
  const run = useDownloadToast();
  return (
    <Card className="gap-2 py-4">
      <CardContent className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-sm font-medium">
            <DateText value={leave.from_date} />
            {leave.to_date !== leave.from_date ? (
              <>
                {" – "}
                <DateText value={leave.to_date} />
              </>
            ) : null}
            <span className="ms-2 text-xs text-muted-foreground">
              {t("days", { count: leave.days })}
            </span>
          </p>
          <StatusBadge status={leave.status} />
        </div>
        <p className="text-sm whitespace-pre-line text-muted-foreground">{leave.reason}</p>
        {leave.review_note ? (
          <p className="text-xs">
            <span className="font-medium">{t("review_note")}:</span> {leave.review_note}
          </p>
        ) : null}
        <div className="flex flex-wrap items-center gap-2 pt-1">
          <span className="text-xs text-muted-foreground">
            {t("applied_on")} <DateText value={leave.created_at} />
          </span>
          <span className="ms-auto flex gap-2">
            {leave.document_file_id ? (
              <Button
                variant="outline"
                size="sm"
                onClick={() => void run(portalApi.downloadLeaveDocument(studentId, leave.id))}
              >
                <Download aria-hidden />
                {t("document")}
              </Button>
            ) : null}
            {leave.status === "pending" ? (
              <Button variant="outline" size="sm" onClick={() => onCancel(leave)}>
                {t("cancel")}
              </Button>
            ) : null}
          </span>
        </div>
      </CardContent>
    </Card>
  );
}

function LeaveContent({
  studentId,
  applyOpen,
  setApplyOpen,
}: {
  studentId: number;
  applyOpen: boolean;
  setApplyOpen: (open: boolean) => void;
}) {
  const t = useTranslations("portal.leave");
  const [page, setPage] = useState(1);
  const [cancelling, setCancelling] = useState<LeaveRequest | null>(null);
  const query = usePortalLeaves(studentId, { page, size: PAGE_SIZE, sort: "-from_date" });
  const cancel = useCancelLeave(studentId);

  return (
    <>
      {query.isPending ? (
        <SectionSkeleton />
      ) : query.isError ? (
        <PortalErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : query.data.items.length === 0 ? (
        <EmptyState
          icon={FileText}
          title={t("empty")}
          description={t("empty_hint")}
          action={
            <Button onClick={() => setApplyOpen(true)}>
              <CalendarPlus aria-hidden />
              {t("apply")}
            </Button>
          }
        />
      ) : (
        <div className="space-y-3">
          {query.data.items.map((leave) => (
            <LeaveCard
              key={leave.id}
              leave={leave}
              studentId={studentId}
              onCancel={setCancelling}
            />
          ))}
          <SimplePager
            page={page}
            size={PAGE_SIZE}
            total={query.data.total}
            onPageChange={setPage}
          />
        </div>
      )}
      <ApplyLeaveDialog studentId={studentId} open={applyOpen} onOpenChange={setApplyOpen} />
      <ConfirmDialog
        open={cancelling !== null}
        onOpenChange={(open) => !open && setCancelling(null)}
        title={t("cancel_title")}
        description={t("cancel_description")}
        confirmLabel={t("cancel")}
        destructive
        pending={cancel.isPending}
        onConfirm={() =>
          cancelling &&
          cancel.mutate(cancelling.id, {
            onSuccess: () => {
              toast.success(t("cancelled"));
              setCancelling(null);
            },
          })
        }
      />
    </>
  );
}

export function PortalLeavePage() {
  const t = useTranslations("portal");
  const [applyOpen, setApplyOpen] = useState(false);
  return (
    <PortalSection
      title={t("nav.leave")}
      description={t("leave.description")}
      feature="apply_leave"
      module="student_attendance"
      actions={
        <Button onClick={() => setApplyOpen(true)}>
          <Plus aria-hidden />
          {t("leave.apply")}
        </Button>
      }
    >
      {(studentId) => (
        <LeaveContent studentId={studentId} applyOpen={applyOpen} setApplyOpen={setApplyOpen} />
      )}
    </PortalSection>
  );
}
