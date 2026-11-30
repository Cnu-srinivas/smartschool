"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { ArrowRight, Pencil, Plus, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Can, usePermission } from "@/lib/permissions";

import { OptionSelect } from "@/features/attendance/components/option-select";

import { useExamGroups, useGradingScales, useGroupMutations } from "../api";
import { EXAM_TYPES, type ExamGroup, type ExamGroupInput } from "../schemas";

const EMPTY: ExamGroupInput = {
  name: "",
  exam_type: "marks",
  grading_scale_id: null,
  rank_method: "competition",
  absent_policy: "fail",
  consolidated_pass_percent: null,
  description: null,
  is_active: true,
};

export function ExamGroupsPage() {
  const t = useTranslations("exams");
  const tCommon = useTranslations("common");
  const router = useRouter();
  const table = useDataTableState({ defaultSort: "name" });
  const query = useExamGroups(table.params);
  const { remove } = useGroupMutations();
  const canEdit = usePermission("exam_group", "edit");
  const canDelete = usePermission("exam_group", "delete");
  const [editing, setEditing] = useState<ExamGroup | "new" | null>(null);
  const [deleting, setDeleting] = useState<ExamGroup | null>(null);

  const columns = useMemo<ColumnDef<ExamGroup>[]>(
    () => [
      {
        accessorKey: "name",
        header: t("name"),
        enableSorting: true,
        enableHiding: false,
        cell: ({ row }) => (
          <Link
            className="font-medium hover:underline"
            href={`/admin/exams/groups/${row.original.id}`}
          >
            {row.original.name}
          </Link>
        ),
      },
      {
        accessorKey: "exam_type",
        header: t("exam_type"),
        meta: { csv: (row) => t(`type_${row.exam_type}`) },
        cell: ({ row }) => t(`type_${row.original.exam_type}`),
      },
      { accessorKey: "grading_scale_name", header: t("grading_scale") },
      {
        accessorKey: "rank_method",
        header: t("rank_method"),
        cell: ({ row }) => t(`rank_${row.original.rank_method}`),
      },
      { accessorKey: "exam_count", header: t("exams") },
      {
        accessorKey: "is_active",
        header: t("status"),
        cell: ({ row }) => <StatusBadge status={row.original.is_active ? "active" : "inactive"} />,
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm="exam_group:view">
      <PageHeader
        title={t("groups_title")}
        description={t("groups_description")}
        actions={
          <Can perm="exam_group:add">
            <Button onClick={() => setEditing("new")}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("add_group")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("groups_title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="exam-groups"
        rowActions={(group) => (
          <RowActions
            actions={[
              {
                label: t("open"),
                icon: ArrowRight,
                onSelect: () => router.push(`/admin/exams/groups/${group.id}`),
              },
              {
                label: tCommon("edit"),
                icon: Pencil,
                hidden: !canEdit,
                onSelect: () => setEditing(group),
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                hidden: !canDelete,
                disabled: group.exam_count > 0,
                onSelect: () => setDeleting(group),
              },
            ]}
          />
        )}
      />
      <GroupFormDialog group={editing} onClose={() => setEditing(null)} />
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_group_title", { name: deleting.name })}
          confirmLabel={tCommon("delete")}
          destructive
          pending={remove.isPending}
          onConfirm={() =>
            remove.mutate(deleting.id, {
              onSuccess: () => {
                toast.success(t("group_deleted"));
                setDeleting(null);
              },
            })
          }
        />
      ) : null}
    </RequirePermission>
  );
}

export function GroupFormDialog({
  group,
  onClose,
}: {
  group: ExamGroup | "new" | null;
  onClose: () => void;
}) {
  const t = useTranslations("exams");
  const tCommon = useTranslations("common");
  const scales = useGradingScales();
  const { save } = useGroupMutations();
  const [form, setForm] = useState<ExamGroupInput>(EMPTY);

  useEffect(() => {
    if (group === "new") setForm(EMPTY);
    else if (group) {
      const {
        name,
        exam_type,
        grading_scale_id,
        rank_method,
        absent_policy,
        consolidated_pass_percent,
        description,
        is_active,
      } = group;
      setForm({
        name,
        exam_type,
        grading_scale_id,
        rank_method,
        absent_policy,
        consolidated_pass_percent,
        description,
        is_active,
      });
    }
  }, [group]);

  const needsScale = form.exam_type === "gpa" || form.exam_type === "grade_only";
  const valid = form.name.trim() !== "" && (!needsScale || form.grading_scale_id !== null);

  return (
    <Dialog open={group !== null} onOpenChange={(open) => !open && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{group === "new" ? t("add_group") : t("edit_group")}</DialogTitle>
        </DialogHeader>
        <div className="grid gap-3">
          <div className="grid gap-1">
            <Label htmlFor="group-name">{t("name")}</Label>
            <Input
              id="group-name"
              value={form.name}
              maxLength={100}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
            />
          </div>
          <div className="grid gap-1">
            <Label>{t("exam_type")}</Label>
            <OptionSelect
              label={t("exam_type")}
              className="sm:w-full"
              options={EXAM_TYPES.map((type, i) => ({ id: i, label: t(`type_${type}`) }))}
              value={EXAM_TYPES.indexOf(form.exam_type)}
              onChange={(i) => setForm({ ...form, exam_type: EXAM_TYPES[i ?? 0] ?? "marks" })}
            />
            <p className="text-xs text-muted-foreground">{t(`type_${form.exam_type}_hint`)}</p>
          </div>
          <div className="grid gap-1">
            <Label>{t("grading_scale")}</Label>
            <OptionSelect
              label={t("grading_scale")}
              className="sm:w-full"
              allowEmpty
              emptyLabel={t("no_scale")}
              options={scales.data?.items.map((s) => ({ id: s.id, label: s.name }))}
              value={form.grading_scale_id}
              onChange={(v) => setForm({ ...form, grading_scale_id: v })}
            />
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="grid gap-1">
              <Label>{t("rank_method")}</Label>
              <OptionSelect
                label={t("rank_method")}
                className="sm:w-full"
                options={[
                  { id: 0, label: t("rank_competition") },
                  { id: 1, label: t("rank_dense") },
                ]}
                value={form.rank_method === "dense" ? 1 : 0}
                onChange={(v) =>
                  setForm({ ...form, rank_method: v === 1 ? "dense" : "competition" })
                }
              />
            </div>
            <div className="grid gap-1">
              <Label>{t("absent_policy")}</Label>
              <OptionSelect
                label={t("absent_policy")}
                className="sm:w-full"
                options={[
                  { id: 0, label: t("absent_fail") },
                  { id: 1, label: t("absent_exclude") },
                ]}
                value={form.absent_policy === "exclude" ? 1 : 0}
                onChange={(v) => setForm({ ...form, absent_policy: v === 1 ? "exclude" : "fail" })}
              />
            </div>
          </div>
          <div className="grid gap-1">
            <Label htmlFor="group-cpp">{t("consolidated_pass_percent")}</Label>
            <Input
              id="group-cpp"
              inputMode="decimal"
              className="w-32"
              value={form.consolidated_pass_percent ?? ""}
              onChange={(e) =>
                setForm({ ...form, consolidated_pass_percent: e.target.value || null })
              }
            />
          </div>
          <label className="flex items-center gap-2 text-sm">
            <Switch
              checked={form.is_active}
              onCheckedChange={(v) => setForm({ ...form, is_active: v })}
            />
            {t("active")}
          </label>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            {tCommon("cancel")}
          </Button>
          <Button
            disabled={!valid || save.isPending}
            onClick={() =>
              save.mutate(
                {
                  id: group === "new" || group === null ? null : group.id,
                  body: { ...form, name: form.name.trim() },
                },
                {
                  onSuccess: () => {
                    toast.success(t("group_saved"));
                    onClose();
                  },
                },
              )
            }
          >
            {tCommon("save")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
