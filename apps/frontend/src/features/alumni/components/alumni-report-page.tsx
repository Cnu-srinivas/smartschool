"use client";

import { useMutation } from "@tanstack/react-query";
import { Download, Loader2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { DataTable, useDataTableState } from "@/components/data-table";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";

import { alumniApi, useAlumniReport } from "../api";
import { AlumniFilterBar, type AlumniFilterValues } from "./alumni-filters";
import { useAlumniColumns } from "./alumni-page";

/** Reports → Alumni: the alumni list with contact details, exported server-side as CSV. */
export function AlumniReportPage() {
  const t = useTranslations("alumni");
  const table = useDataTableState({ defaultSort: "-pass_out_year" });
  const [filters, setFilters] = useState<AlumniFilterValues>({});
  const query = useAlumniReport({ ...table.params, ...filters });
  const columns = useAlumniColumns();
  const exportCsv = useMutation({
    mutationFn: () => alumniApi.exportReport({ ...filters, q: table.params.q }),
  });

  return (
    <RequirePermission perm="alumni_report:view">
      <PageHeader
        title={t("report_title")}
        description={t("report_description")}
        actions={
          <Button
            variant="outline"
            disabled={exportCsv.isPending}
            onClick={() => exportCsv.mutate()}
          >
            {exportCsv.isPending ? (
              <Loader2 className="animate-spin" aria-hidden />
            ) : (
              <Download aria-hidden />
            )}
            {t("export_all_csv")}
          </Button>
        }
      />
      <DataTable
        label={t("report_title")}
        columns={columns}
        data={query.data}
        state={table}
        getRowId={(row) => String(row.student_id)}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        searchPlaceholder={t("search_alumni")}
        toolbar={
          <AlumniFilterBar
            value={filters}
            onChange={(next) => {
              setFilters(next);
              table.resetPage();
            }}
          />
        }
      />
    </RequirePermission>
  );
}
