"use client";

import { Pencil, Plus, Save, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { AsyncCombobox } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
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
import type { Role } from "@/features/roles/schemas";
import { Can, usePermission } from "@/lib/permissions";

import { hrApi, useAllocations, useHrMutation, useLeaveTypes } from "../api";
import type { LeaveType, StaffListItem } from "../schemas";

export function LeaveTypesPage() {
  const t = useTranslations("hr");
  return (
    <RequirePermission perm="leave_type:view">
      <PageHeader title={t("leave_types")} description={t("leave_types_description")} />
      <Tabs defaultValue="types" className="space-y-4">
        <TabsList>
          <TabsTrigger value="types">{t("leave_types")}</TabsTrigger>
          <TabsTrigger value="allocations">{t("allocations")}</TabsTrigger>
        </TabsList>
        <TabsContent value="types">
          <LeaveTypesTab />
        </TabsContent>
        <TabsContent value="allocations">
          <AllocationsTab />
        </TabsContent>
      </Tabs>
    </RequirePermission>
  );
}

function LeaveTypeDialog({
  type,
  open,
  onOpenChange,
}: {
  type: LeaveType | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("hr");
  const [values, setValues] = useState({ name: "", is_paid: true, is_active: true });
  const save = useHrMutation((body: typeof values) =>
    type ? hrApi.updateLeaveType(type.id, body) : hrApi.createLeaveType(body),
  );
  useEffect(() => {
    if (open)
      setValues(
        type
          ? { name: type.name, is_paid: type.is_paid, is_active: type.is_active }
          : { name: "", is_paid: true, is_active: true },
      );
  }, [open, type]);
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{type ? t("edit_leave_type") : t("add_leave_type")}</DialogTitle>
        </DialogHeader>
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate(values, {
              onSuccess: () => {
                toast.success(t("saved"));
                onOpenChange(false);
              },
            });
          }}
        >
          <div className="space-y-1">
            <Label htmlFor="lt-name">{t("name")}</Label>
            <Input
              id="lt-name"
              required
              maxLength={100}
              value={values.name}
              onChange={(e) => setValues({ ...values, name: e.target.value })}
            />
          </div>
          <div className="flex items-center gap-2">
            <Checkbox
              id="lt-paid"
              checked={values.is_paid}
              onCheckedChange={(v) => setValues({ ...values, is_paid: v === true })}
            />
            <Label htmlFor="lt-paid">{t("paid_leave")}</Label>
          </div>
          <p className="text-xs text-muted-foreground">{t("paid_leave_hint")}</p>
          <div className="flex items-center gap-2">
            <Checkbox
              id="lt-active"
              checked={values.is_active}
              onCheckedChange={(v) => setValues({ ...values, is_active: v === true })}
            />
            <Label htmlFor="lt-active">{t("active")}</Label>
          </div>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              {t("cancel")}
            </Button>
            <Button type="submit" disabled={!values.name.trim() || save.isPending}>
              {t("save")}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function LeaveTypesTab() {
  const t = useTranslations("hr");
  const query = useLeaveTypes();
  const canEdit = usePermission("leave_type", "edit");
  const canDelete = usePermission("leave_type", "delete");
  const [editing, setEditing] = useState<LeaveType | null>(null);
  const [open, setOpen] = useState(false);
  const [deleting, setDeleting] = useState<LeaveType | null>(null);
  const remove = useHrMutation((id: number) => hrApi.deleteLeaveType(id));

  return (
    <div className="space-y-4">
      <Can perm="leave_type:add">
        <Button
          onClick={() => {
            setEditing(null);
            setOpen(true);
          }}
        >
          <Plus className="size-4" aria-hidden />
          {t("add_leave_type")}
        </Button>
      </Can>
      {query.isPending ? (
        <Skeleton className="h-32 w-full" />
      ) : query.error ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : query.data.length === 0 ? (
        <EmptyState title={t("no_leave_types")} />
      ) : (
        <div className="rounded-md border">
          <Table aria-label={t("leave_types")}>
            <TableHeader>
              <TableRow>
                <TableHead>{t("name")}</TableHead>
                <TableHead>{t("pay")}</TableHead>
                <TableHead>{t("status")}</TableHead>
                <TableHead className="w-24" />
              </TableRow>
            </TableHeader>
            <TableBody>
              {query.data.map((lt) => (
                <TableRow key={lt.id}>
                  <TableCell className="font-medium">{lt.name}</TableCell>
                  <TableCell>{lt.is_paid ? t("paid") : t("unpaid")}</TableCell>
                  <TableCell>
                    <StatusBadge status={lt.is_active ? "active" : "inactive"} />
                  </TableCell>
                  <TableCell className="text-end">
                    {canEdit ? (
                      <Button
                        variant="ghost"
                        size="icon"
                        aria-label={t("edit")}
                        onClick={() => {
                          setEditing(lt);
                          setOpen(true);
                        }}
                      >
                        <Pencil className="size-4" aria-hidden />
                      </Button>
                    ) : null}
                    {canDelete ? (
                      <Button
                        variant="ghost"
                        size="icon"
                        aria-label={t("delete")}
                        onClick={() => setDeleting(lt)}
                      >
                        <Trash2 className="size-4" aria-hidden />
                      </Button>
                    ) : null}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
      <LeaveTypeDialog type={editing} open={open} onOpenChange={setOpen} />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(value) => !value && setDeleting(null)}
        title={t("delete_title", { name: deleting?.name ?? "" })}
        description={t("delete_leave_type_description")}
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
            onError: () => setDeleting(null),
          })
        }
      />
    </div>
  );
}

/** Per academic year (the top-bar year): days per leave type for a role default or one staff member. */
function AllocationsTab() {
  const t = useTranslations("hr");
  const [target, setTarget] = useState<"role" | "staff">("role");
  const [targetId, setTargetId] = useState<number | null>(null);
  const types = useLeaveTypes();
  const allocations = useAllocations(
    target === "role" ? { role_id: targetId ?? undefined } : { staff_id: targetId ?? undefined },
  );
  const canEdit = usePermission("leave_type", "edit");
  const [days, setDays] = useState<Record<number, string>>({});
  const save = useHrMutation(hrApi.setAllocations);

  useEffect(() => {
    const next: Record<number, string> = {};
    for (const a of allocations.data ?? []) next[a.leave_type_id] = a.days;
    setDays(next);
  }, [allocations.data]);

  const paidTypes = (types.data ?? []).filter((lt) => lt.is_paid);

  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">{t("allocations_description")}</p>
      <div className="flex flex-wrap items-center gap-4">
        <RadioGroup
          className="flex gap-4"
          value={target}
          onValueChange={(v) => {
            setTarget(v as "role" | "staff");
            setTargetId(null);
          }}
        >
          <div className="flex items-center gap-2">
            <RadioGroupItem id="alloc-role" value="role" />
            <Label htmlFor="alloc-role">{t("role_default")}</Label>
          </div>
          <div className="flex items-center gap-2">
            <RadioGroupItem id="alloc-staff" value="staff" />
            <Label htmlFor="alloc-staff">{t("staff_member")}</Label>
          </div>
        </RadioGroup>
        <div className="w-full sm:w-72">
          {target === "role" ? (
            <AsyncCombobox<Role>
              key="role"
              endpoint="/roles"
              toOption={(r) => ({ value: r.id, label: r.name })}
              value={targetId}
              onChange={(v) => setTargetId(typeof v === "number" ? v : null)}
              placeholder={t("choose_role")}
              aria-label={t("role")}
            />
          ) : (
            <AsyncCombobox<StaffListItem>
              key="staff"
              endpoint="/staff"
              toOption={(s) => ({ value: s.id, label: s.full_name, description: s.employee_id })}
              value={targetId}
              onChange={(v) => setTargetId(typeof v === "number" ? v : null)}
              placeholder={t("choose_staff")}
              aria-label={t("staff")}
            />
          )}
        </div>
      </div>
      {targetId === null ? (
        <EmptyState title={t("choose_allocation_target")} />
      ) : allocations.isPending || types.isPending ? (
        <Skeleton className="h-32 w-full" />
      ) : allocations.error ? (
        <ErrorState error={allocations.error} onRetry={() => void allocations.refetch()} />
      ) : paidTypes.length === 0 ? (
        <EmptyState title={t("no_leave_types")} />
      ) : (
        <div className="space-y-3">
          <div className="rounded-md border">
            <Table aria-label={t("allocations")}>
              <TableHeader>
                <TableRow>
                  <TableHead>{t("leave_type")}</TableHead>
                  <TableHead className="w-40">{t("days")}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {paidTypes.map((lt) => (
                  <TableRow key={lt.id}>
                    <TableCell>{lt.name}</TableCell>
                    <TableCell>
                      <Input
                        inputMode="decimal"
                        aria-label={t("days_for", { name: lt.name })}
                        disabled={!canEdit}
                        value={days[lt.id] ?? ""}
                        onChange={(e) => {
                          if (/^\d{0,3}(\.\d?)?$/.test(e.target.value))
                            setDays({ ...days, [lt.id]: e.target.value });
                        }}
                      />
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
          {canEdit ? (
            <Button
              disabled={save.isPending}
              onClick={() =>
                save.mutate(
                  {
                    ...(target === "role" ? { role_id: targetId } : { staff_id: targetId }),
                    items: Object.entries(days)
                      .filter(([, v]) => v !== "")
                      .map(([id, v]) => ({ leave_type_id: Number(id), days: v })),
                  },
                  { onSuccess: () => toast.success(t("saved")) },
                )
              }
            >
              <Save className="size-4" aria-hidden />
              {t("save_allocations")}
            </Button>
          ) : null}
        </div>
      )}
    </div>
  );
}
