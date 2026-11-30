"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { Check, EyeOff, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { StaffPicker } from "@/features/academics/components/pickers";
import { usePermission } from "@/lib/permissions";

import {
  teacherRatingsApi,
  useTeacherRatingMutation,
  useTeacherRatingSummary,
  useTeacherRatings,
} from "../api";
import {
  TEACHER_RATING_STATUSES,
  type TeacherRating,
  type TeacherRatingStatus,
  type TeacherRatingSummary,
} from "../schemas";
import { Stars } from "./stars";

const ALL = "all";

export function RatingStatusBadge({ status }: { status: TeacherRatingStatus }) {
  const t = useTranslations("teacherRatings");
  return (
    <StatusBadge
      status={status}
      label={t(`statuses.${status}`)}
      tone={status === "hidden" ? "neutral" : undefined}
    />
  );
}

export function TeacherRatingsPage() {
  const t = useTranslations("teacherRatings");
  const [tab, setTab] = useState("ratings");
  return (
    <RequirePermission perm="teacher_rating:view">
      <PageHeader title={t("title")} description={t("description")} />
      <Tabs value={tab} onValueChange={setTab}>
        <TabsList>
          <TabsTrigger value="ratings">{t("ratings_tab")}</TabsTrigger>
          <TabsTrigger value="averages">{t("averages_tab")}</TabsTrigger>
        </TabsList>
        <TabsContent value="ratings" className="pt-4">
          <RatingsTable />
        </TabsContent>
        <TabsContent value="averages" className="pt-4">
          <AveragesTable />
        </TabsContent>
      </Tabs>
    </RequirePermission>
  );
}

function RatingsTable() {
  const t = useTranslations("teacherRatings");
  const table = useDataTableState({ defaultSort: "-created_at" });
  const [status, setStatus] = useState<TeacherRatingStatus | typeof ALL>("pending");
  const [staffId, setStaffId] = useState<number | null>(null);
  const query = useTeacherRatings({
    ...table.params,
    status: status === ALL ? undefined : status,
    staff_id: staffId ?? undefined,
  });
  const canEdit = usePermission("teacher_rating", "edit");
  const canDelete = usePermission("teacher_rating", "delete");
  const [deleting, setDeleting] = useState<TeacherRating | null>(null);
  const moderate = useTeacherRatingMutation(
    ({ id, action }: { id: number; action: "approve" | "hide" }) =>
      action === "approve" ? teacherRatingsApi.approve(id) : teacherRatingsApi.hide(id),
  );
  const remove = useTeacherRatingMutation((id: number) => teacherRatingsApi.remove(id));

  const columns = useMemo<ColumnDef<TeacherRating>[]>(
    () => [
      { id: "staff_name", accessorKey: "staff_name", header: t("teacher"), enableHiding: false },
      {
        id: "rating",
        accessorKey: "rating",
        header: t("rating"),
        enableSorting: true,
        cell: ({ row }) => <Stars value={row.original.rating} />,
      },
      {
        id: "comment",
        accessorKey: "comment",
        header: t("comment"),
        cell: ({ row }) => (
          <p className="max-w-md text-sm whitespace-pre-line">{row.original.comment ?? "—"}</p>
        ),
      },
      {
        id: "rater",
        header: t("rated_by"),
        meta: {
          label: t("rated_by"),
          csv: (r) => `${r.rater_name} (${t(`raters.${r.rater_type}`)})`,
        },
        cell: ({ row }) => (
          <div>
            <p>{row.original.rater_name}</p>
            <p className="text-xs text-muted-foreground">
              {row.original.rater_type === "parent"
                ? t("parent_of", { student: row.original.student_name })
                : t("raters.student")}
            </p>
          </div>
        ),
      },
      {
        id: "created_at",
        accessorKey: "created_at",
        header: t("date"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.created_at} />,
      },
      {
        id: "status",
        accessorKey: "status",
        header: t("status"),
        enableSorting: true,
        meta: { csv: (r) => t(`statuses.${r.status}`) },
        cell: ({ row }) => <RatingStatusBadge status={row.original.status} />,
      },
    ],
    [t],
  );

  const act = (row: TeacherRating, action: "approve" | "hide") =>
    moderate.mutate(
      { id: row.id, action },
      { onSuccess: () => toast.success(action === "approve" ? t("approved") : t("hidden")) },
    );

  return (
    <>
      <DataTable
        label={t("ratings_tab")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        exportFileName="teacher-ratings"
        toolbar={
          <div className="flex flex-wrap gap-2">
            <Select
              value={status}
              onValueChange={(v) => {
                setStatus(v as TeacherRatingStatus | typeof ALL);
                table.resetPage();
              }}
            >
              <SelectTrigger className="w-40" aria-label={t("status")}>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={ALL}>{t("all")}</SelectItem>
                {TEACHER_RATING_STATUSES.map((s) => (
                  <SelectItem key={s} value={s}>
                    {t(`statuses.${s}`)}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <div className="w-56">
              <StaffPicker
                value={staffId}
                onChange={(v) => {
                  setStaffId(v);
                  table.resetPage();
                }}
              />
            </div>
          </div>
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: t("approve"),
                icon: Check,
                hidden: !canEdit || row.status === "approved",
                onSelect: () => act(row, "approve"),
              },
              {
                label: t("hide"),
                icon: EyeOff,
                hidden: !canEdit || row.status === "hidden",
                onSelect: () => act(row, "hide"),
              },
              {
                label: t("delete"),
                icon: Trash2,
                destructive: true,
                hidden: !canDelete,
                onSelect: () => setDeleting(row),
              },
            ]}
          />
        )}
      />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("delete_title")}
        description={t("delete_description")}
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
    </>
  );
}

function AveragesTable() {
  const t = useTranslations("teacherRatings");
  const table = useDataTableState();
  const query = useTeacherRatingSummary(table.params);
  const columns = useMemo<ColumnDef<TeacherRatingSummary>[]>(
    () => [
      {
        id: "staff_name",
        accessorKey: "staff_name",
        header: t("teacher"),
        enableHiding: false,
        cell: ({ row }) => (
          <div>
            <p className="font-medium">{row.original.staff_name}</p>
            <p className="text-xs text-muted-foreground">{row.original.employee_id}</p>
          </div>
        ),
      },
      {
        id: "average",
        accessorKey: "average",
        header: t("average"),
        cell: ({ row }) =>
          row.original.average ? (
            <span className="inline-flex items-center gap-2">
              <Stars value={Number(row.original.average)} />
              <span className="tabular-nums" dir="ltr">
                {row.original.average}
              </span>
            </span>
          ) : (
            <span className="text-muted-foreground">{t("no_approved")}</span>
          ),
      },
      { id: "approved_count", accessorKey: "approved_count", header: t("approved_count") },
      { id: "pending_count", accessorKey: "pending_count", header: t("pending_count") },
      { id: "hidden_count", accessorKey: "hidden_count", header: t("hidden_count") },
      {
        id: "distribution",
        header: t("distribution"),
        meta: {
          label: t("distribution"),
          csv: (r) =>
            ["5", "4", "3", "2", "1"].map((s) => `${s}:${r.distribution[s] ?? 0}`).join(" "),
        },
        cell: ({ row }) => (
          <span className="text-xs text-muted-foreground tabular-nums" dir="ltr">
            {["5", "4", "3", "2", "1"]
              .map((s) => `${s}★ ${row.original.distribution[s] ?? 0}`)
              .join(" · ")}
          </span>
        ),
      },
    ],
    [t],
  );
  return (
    <DataTable
      label={t("averages_tab")}
      columns={columns}
      data={query.data}
      state={table}
      isLoading={query.isPending}
      isFetching={query.isFetching}
      error={query.error}
      onRetry={() => void query.refetch()}
      searchable={false}
      exportFileName="teacher-rating-averages"
    />
  );
}
