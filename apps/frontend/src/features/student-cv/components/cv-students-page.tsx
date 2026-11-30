"use client";

import { useMutation } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { Download, FilePen, Loader2 } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { ClassSectionPicker } from "@/features/academics/components/pickers";
import { usePermission } from "@/lib/permissions";

import { cvApi, useCvStudents } from "../api";
import type { CvStudentListItem } from "../schemas";
import { CvSettingsButton } from "./cv-settings-dialog";

type Mode = "build" | "download";

function useColumns(): ColumnDef<CvStudentListItem>[] {
  const t = useTranslations("studentCv");
  return useMemo<ColumnDef<CvStudentListItem>[]>(
    () => [
      { accessorKey: "admission_no", header: t("admission_no"), enableSorting: true },
      {
        id: "name",
        accessorKey: "full_name",
        header: t("student"),
        enableSorting: true,
        enableHiding: false,
      },
      { id: "roll_no", accessorKey: "roll_no", header: t("roll_no"), enableSorting: true },
      { accessorKey: "class_section_label", header: t("class_section") },
      {
        accessorKey: "has_cv",
        header: t("cv_status"),
        meta: { csv: (row) => (row.has_cv ? t("has_cv") : t("no_cv")) },
        cell: ({ row }) => (
          <StatusBadge
            status={row.original.has_cv ? "ready" : "pending"}
            label={row.original.has_cv ? t("has_cv") : t("no_cv")}
            tone={row.original.has_cv ? "success" : "neutral"}
          />
        ),
      },
      {
        id: "cv_updated_at",
        accessorKey: "cv_updated_at",
        header: t("updated"),
        enableSorting: true,
        cell: ({ row }) =>
          row.original.cv_updated_at ? <DateText value={row.original.cv_updated_at} /> : "-",
      },
    ],
    [t],
  );
}

/** Build CV (`/admin/students/cv`) and Download CV (`/admin/students/cv/download`). */
export function CvStudentsPage({ mode }: { mode: Mode }) {
  const t = useTranslations("studentCv");
  const table = useDataTableState({ defaultSort: "name" });
  const [classSectionId, setClassSectionId] = useState<number | null>(null);
  const [hasCv, setHasCv] = useState<"all" | "yes" | "no">(mode === "download" ? "yes" : "all");
  const query = useCvStudents({
    ...table.params,
    class_section_id: classSectionId ?? undefined,
    has_cv: hasCv === "all" ? undefined : hasCv === "yes",
  });
  const canDownload = usePermission("cv_download", "view");
  const canBuild = usePermission("cv_build", "view");
  const router = useRouter();
  const columns = useColumns();
  const download = useMutation({ mutationFn: (id: number) => cvApi.download(id) });
  const bulk = useMutation({ mutationFn: (ids: number[]) => cvApi.bulkDownload(ids) });
  const pageIds = (query.data?.items ?? []).filter((r) => r.has_cv).map((r) => r.student_id);

  return (
    <RequirePermission perm={mode === "build" ? "cv_build:view" : "cv_download:view"}>
      <PageHeader
        title={mode === "build" ? t("build_title") : t("download_title")}
        description={mode === "build" ? t("build_description") : t("download_description")}
        actions={
          <>
            {mode === "download" ? (
              <Button
                disabled={pageIds.length === 0 || bulk.isPending}
                onClick={() =>
                  bulk.mutate(pageIds, {
                    onSuccess: () => toast.success(t("downloaded", { count: pageIds.length })),
                  })
                }
              >
                {bulk.isPending ? (
                  <Loader2 className="animate-spin" aria-hidden />
                ) : (
                  <Download aria-hidden />
                )}
                {t("download_page", { count: pageIds.length })}
              </Button>
            ) : null}
            <CvSettingsButton />
          </>
        }
      />
      <DataTable
        label={mode === "build" ? t("build_title") : t("download_title")}
        columns={columns}
        data={query.data}
        state={table}
        getRowId={(row) => String(row.student_id)}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        exportFileName="student-cvs"
        toolbar={
          <div className="flex flex-wrap gap-2">
            <div className="w-56">
              <ClassSectionPicker
                value={classSectionId}
                onChange={(v) => {
                  setClassSectionId(v);
                  table.resetPage();
                }}
              />
            </div>
            <Select
              value={hasCv}
              onValueChange={(v) => {
                setHasCv(v as "all" | "yes" | "no");
                table.resetPage();
              }}
            >
              <SelectTrigger className="w-40" aria-label={t("cv_status")}>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">{t("all_students")}</SelectItem>
                <SelectItem value="yes">{t("has_cv")}</SelectItem>
                <SelectItem value="no">{t("no_cv")}</SelectItem>
              </SelectContent>
            </Select>
          </div>
        }
        rowActions={(row) =>
          mode === "build" ? (
            <Button asChild variant="ghost" size="sm">
              <Link href={`/admin/students/cv/${row.student_id}`}>
                <FilePen aria-hidden />
                {row.has_cv ? t("edit_cv") : t("build_cv")}
              </Link>
            </Button>
          ) : (
            <RowActions
              actions={[
                {
                  label: t("download_pdf"),
                  icon: Download,
                  hidden: !canDownload,
                  onSelect: () => download.mutate(row.student_id),
                },
                {
                  label: t("edit_cv"),
                  icon: FilePen,
                  hidden: !canBuild,
                  onSelect: () => router.push(`/admin/students/cv/${row.student_id}`),
                },
              ]}
            />
          )
        }
      />
    </RequirePermission>
  );
}
