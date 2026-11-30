"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { Eye } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";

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
import { Can } from "@/lib/permissions";

import { useAdmissions } from "../api";
import type { AdmissionListItem, AdmissionStatus } from "../schemas";

export function AdmissionStatusBadge({ status }: { status: AdmissionStatus }) {
  const t = useTranslations("admissions");
  return (
    <StatusBadge
      status={status}
      label={t(`status_${status}`)}
      tone={status === "approved" ? "success" : status === "rejected" ? "danger" : "warning"}
    />
  );
}

export function AdmissionsPage() {
  const t = useTranslations("admissions");
  const router = useRouter();
  const table = useDataTableState({ defaultSort: "-submitted_at" });
  const [status, setStatus] = useState<AdmissionStatus | "all">("submitted");
  const [classSectionId, setClassSectionId] = useState<number | null>(null);
  const query = useAdmissions({
    ...table.params,
    status: status === "all" ? undefined : status,
    class_section_id: classSectionId ?? undefined,
  });

  const columns = useMemo<ColumnDef<AdmissionListItem>[]>(
    () => [
      { accessorKey: "reference_no", header: t("reference_no"), enableSorting: true },
      {
        accessorKey: "first_name",
        header: t("applicant"),
        enableSorting: true,
        enableHiding: false,
        meta: { label: t("applicant"), csv: (r) => r.full_name },
        cell: ({ row }) => (
          <Link
            href={`/admin/admissions/${row.original.id}`}
            className="font-medium hover:underline"
          >
            {row.original.full_name}
          </Link>
        ),
      },
      { accessorKey: "class_section_label", header: t("class_applied") },
      { accessorKey: "guardian_name", header: t("guardian") },
      { accessorKey: "guardian_phone", header: t("phone") },
      {
        accessorKey: "submitted_at",
        header: t("submitted_at"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.submitted_at} withTime />,
      },
      {
        accessorKey: "status",
        header: t("status"),
        meta: { csv: (r) => r.status },
        cell: ({ row }) => <AdmissionStatusBadge status={row.original.status} />,
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm="online_admission:view">
      <PageHeader
        title={t("title")}
        description={t("description")}
        actions={
          <>
            <Button variant="outline" asChild>
              <Link href="/apply" target="_blank">
                {t("open_public_form")}
              </Link>
            </Button>
            <Can perm="online_admission:edit">
              <Button variant="outline" asChild>
                <Link href="/admin/settings/online-admission">{t("settings")}</Link>
              </Button>
            </Can>
          </>
        }
      />
      <DataTable
        label={t("title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(r) => String(r.id)}
        exportFileName="online-admissions"
        searchPlaceholder={t("search_placeholder")}
        toolbar={
          <>
            <Select
              value={status}
              onValueChange={(v) => (setStatus(v as AdmissionStatus | "all"), table.resetPage())}
            >
              <SelectTrigger className="w-full sm:w-40" aria-label={t("status")}>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">{t("all_statuses")}</SelectItem>
                <SelectItem value="submitted">{t("status_submitted")}</SelectItem>
                <SelectItem value="approved">{t("status_approved")}</SelectItem>
                <SelectItem value="rejected">{t("status_rejected")}</SelectItem>
              </SelectContent>
            </Select>
            <div className="w-full sm:w-52">
              <ClassSectionPicker
                value={classSectionId}
                onChange={(v) => (setClassSectionId(v), table.resetPage())}
              />
            </div>
          </>
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: t("review"),
                icon: Eye,
                onSelect: () => router.push(`/admin/admissions/${row.id}`),
              },
            ]}
          />
        )}
      />
    </RequirePermission>
  );
}
