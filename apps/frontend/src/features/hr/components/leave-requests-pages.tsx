"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { Ban, Check, Plus, Trash2, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { AsyncCombobox } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { Can, usePermission } from "@/lib/permissions";

import { hrApi, useLeaveMutation, useLeaveRequests, useMyBalances, useMyRequests } from "../api";
import type { LeaveRequest, LeaveStatus, StaffListItem } from "../schemas";
import {
  LeaveBalancesTable,
  LeaveRequestDialog,
  type LeaveRequestSubmit,
} from "./leave-components";
import { LeaveStatusBadge } from "./leave-status-badge";

const STATUSES: readonly LeaveStatus[] = ["pending", "approved", "rejected", "cancelled"];

function useLeaveColumns(showStaff: boolean) {
  const t = useTranslations("hr");
  return useMemo<ColumnDef<LeaveRequest>[]>(() => {
    const cols: ColumnDef<LeaveRequest>[] = [];
    if (showStaff) {
      cols.push({
        id: "staff",
        header: t("staff"),
        enableHiding: false,
        meta: { label: t("staff"), csv: (r) => `${r.staff_name} (${r.employee_id})` },
        cell: ({ row }) => (
          <span>
            <span className="font-medium">{row.original.staff_name}</span>
            <span className="block text-xs text-muted-foreground">{row.original.employee_id}</span>
          </span>
        ),
      });
    }
    cols.push(
      { accessorKey: "leave_type_name", header: t("leave_type") },
      {
        accessorKey: "start_date",
        header: t("dates"),
        enableSorting: true,
        meta: { csv: (r) => `${r.start_date} – ${r.end_date}` },
        cell: ({ row }) => (
          <span className="whitespace-nowrap">
            <DateText value={row.original.start_date} /> –{" "}
            <DateText value={row.original.end_date} />
          </span>
        ),
      },
      { accessorKey: "days", header: t("days") },
      { accessorKey: "reason", header: t("reason") },
      {
        accessorKey: "status",
        header: t("status"),
        enableSorting: true,
        cell: ({ row }) => <LeaveStatusBadge status={row.original.status} />,
      },
      { accessorKey: "decision_note", header: t("decision_note") },
      {
        accessorKey: "created_at",
        header: t("applied_on"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.created_at} />,
      },
    );
    return cols;
  }, [t, showStaff]);
}

function DecisionDialog({
  request,
  decision,
  onClose,
}: {
  request: LeaveRequest | null;
  decision: "approve" | "reject";
  onClose: () => void;
}) {
  const t = useTranslations("hr");
  const [note, setNote] = useState("");
  const mutation = useLeaveMutation(({ id, note: n }: { id: number; note: string }) =>
    decision === "approve" ? hrApi.approve(id, n) : hrApi.reject(id, n),
  );
  return (
    <Dialog open={request !== null} onOpenChange={(open) => !open && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>
            {decision === "approve" ? t("approve_title") : t("reject_title")}
          </DialogTitle>
          {request ? (
            <DialogDescription>
              {request.staff_name} · {request.leave_type_name} ·{" "}
              {t("days_count", { days: request.days })}
            </DialogDescription>
          ) : null}
        </DialogHeader>
        <div className="space-y-1">
          <Label htmlFor="decision-note">{t("decision_note")}</Label>
          <Textarea
            id="decision-note"
            maxLength={2000}
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            {t("cancel")}
          </Button>
          <Button
            variant={decision === "reject" ? "destructive" : "default"}
            disabled={mutation.isPending}
            onClick={() =>
              request &&
              mutation.mutate(
                { id: request.id, note },
                {
                  onSuccess: () => {
                    toast.success(
                      decision === "approve"
                        ? t("leave_approved_toast")
                        : t("leave_rejected_toast"),
                    );
                    setNote("");
                    onClose();
                  },
                },
              )
            }
          >
            {decision === "approve" ? t("approve") : t("reject")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export function LeaveApprovalsPage() {
  const t = useTranslations("hr");
  const table = useDataTableState({ defaultSort: "-created_at" });
  const [status, setStatus] = useState<LeaveStatus | "all">("pending");
  const query = useLeaveRequests({
    ...table.params,
    status: status === "all" ? undefined : status,
  });
  const columns = useLeaveColumns(true);
  const canEdit = usePermission("staff_leave_approval", "edit");
  const canDelete = usePermission("staff_leave_approval", "delete");
  const [deciding, setDeciding] = useState<{
    request: LeaveRequest;
    decision: "approve" | "reject";
  } | null>(null);
  const [deleting, setDeleting] = useState<LeaveRequest | null>(null);
  const [addOpen, setAddOpen] = useState(false);
  const [staffId, setStaffId] = useState<number | null>(null);
  const remove = useLeaveMutation((id: number) => hrApi.deleteRequest(id));
  const create = useLeaveMutation((body: LeaveRequestSubmit & { staff_id: number }) =>
    hrApi.createRequestFor(body),
  );

  return (
    <RequirePermission perm="staff_leave_approval:view">
      <PageHeader
        title={t("leave_requests")}
        description={t("leave_requests_description")}
        actions={
          <Can perm="staff_leave_approval:edit">
            <Button
              onClick={() => {
                setStaffId(null);
                setAddOpen(true);
              }}
            >
              <Plus className="size-4" aria-hidden />
              {t("add_leave_for_staff")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("leave_requests")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        searchPlaceholder={t("search_staff")}
        exportFileName="leave-requests"
        toolbar={
          <Select
            value={status}
            onValueChange={(v) => {
              setStatus(v as LeaveStatus | "all");
              table.resetPage();
            }}
          >
            <SelectTrigger className="w-full sm:w-40" aria-label={t("status")}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">{t("all_statuses")}</SelectItem>
              {STATUSES.map((s) => (
                <SelectItem key={s} value={s}>
                  {t(`leave_${s}`)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: t("approve"),
                icon: Check,
                hidden: !canEdit || row.status !== "pending",
                onSelect: () => setDeciding({ request: row, decision: "approve" }),
              },
              {
                label: row.status === "approved" ? t("revoke") : t("reject"),
                icon: X,
                hidden: !canEdit || !["pending", "approved"].includes(row.status),
                onSelect: () => setDeciding({ request: row, decision: "reject" }),
              },
              {
                label: t("delete"),
                icon: Trash2,
                destructive: true,
                hidden: !canDelete || row.status === "approved",
                onSelect: () => setDeleting(row),
              },
            ]}
          />
        )}
      />
      <DecisionDialog
        request={deciding?.request ?? null}
        decision={deciding?.decision ?? "approve"}
        onClose={() => setDeciding(null)}
      />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("delete_request_title")}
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
      <LeaveRequestDialog
        open={addOpen}
        onOpenChange={setAddOpen}
        title={t("add_leave_for_staff")}
        pending={create.isPending}
        onSubmit={(values, callbacks) => {
          if (staffId === null) {
            toast.error(t("choose_staff"));
            return;
          }
          create.mutate({ ...values, staff_id: staffId }, callbacks);
        }}
      >
        <div className="space-y-1">
          <Label>{t("staff")}</Label>
          <AsyncCombobox<StaffListItem>
            endpoint="/staff"
            toOption={(s) => ({ value: s.id, label: s.full_name, description: s.employee_id })}
            value={staffId}
            onChange={(v) => setStaffId(typeof v === "number" ? v : null)}
            placeholder={t("choose_staff")}
            aria-label={t("staff")}
          />
        </div>
      </LeaveRequestDialog>
    </RequirePermission>
  );
}

export function MyLeavePage() {
  const t = useTranslations("hr");
  const table = useDataTableState({ defaultSort: "-created_at" });
  const query = useMyRequests(table.params);
  const balances = useMyBalances();
  const columns = useLeaveColumns(false);
  const canAdd = usePermission("staff_leave_request", "add");
  const [open, setOpen] = useState(false);
  const [cancelling, setCancelling] = useState<LeaveRequest | null>(null);
  const apply = useLeaveMutation(hrApi.applyLeave);
  const cancel = useLeaveMutation((id: number) => hrApi.cancelMine(id));

  return (
    <RequirePermission perm="staff_leave_request:view">
      <PageHeader
        title={t("my_leave")}
        description={t("my_leave_description")}
        actions={
          canAdd ? (
            <Button onClick={() => setOpen(true)}>
              <Plus className="size-4" aria-hidden />
              {t("apply_leave")}
            </Button>
          ) : null
        }
      />
      <Card className="mb-4">
        <CardHeader>
          <CardTitle className="text-base">{t("leave_balances")}</CardTitle>
        </CardHeader>
        <CardContent>
          <LeaveBalancesTable
            data={balances.data}
            isPending={balances.isPending}
            error={balances.error}
            onRetry={() => void balances.refetch()}
          />
        </CardContent>
      </Card>
      <DataTable
        label={t("my_requests")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        searchable={false}
        exportFileName="my-leave"
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: t("cancel_request"),
                icon: Ban,
                hidden: !canAdd || row.status !== "pending",
                onSelect: () => setCancelling(row),
              },
            ]}
          />
        )}
      />
      <LeaveRequestDialog
        open={open}
        onOpenChange={setOpen}
        pending={apply.isPending}
        onSubmit={(values, callbacks) => apply.mutate(values, callbacks)}
      />
      <ConfirmDialog
        open={cancelling !== null}
        onOpenChange={(value) => !value && setCancelling(null)}
        title={t("cancel_request_title")}
        confirmLabel={t("cancel_request")}
        destructive
        pending={cancel.isPending}
        onConfirm={() =>
          cancelling &&
          cancel.mutate(cancelling.id, {
            onSuccess: () => {
              toast.success(t("request_cancelled"));
              setCancelling(null);
            },
          })
        }
      />
    </RequirePermission>
  );
}
