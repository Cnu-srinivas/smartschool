"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { Download } from "lucide-react";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { DataTable, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { DatePicker } from "@/components/form";
import { Money } from "@/components/money";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatCard } from "@/components/stat-card";
import { Button } from "@/components/ui/button";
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
import { ClassSectionFilter, FilterSelect } from "@/features/transport/components/shared";

import { hostelApi, useHostelReport, useOccupancy } from "../api";
import type { HostelReportRow } from "../schemas";
import { HostelFilter } from "./shared";

export function HostelReportsPage() {
  const t = useTranslations("hostel");
  return (
    <RequirePermission perm="hostel_report:view">
      <PageHeader title={t("reports.title")} description={t("reports.description")} />
      <Tabs defaultValue="occupancy" className="space-y-4">
        <TabsList>
          <TabsTrigger value="occupancy">{t("reports.occupancy_tab")}</TabsTrigger>
          <TabsTrigger value="students">{t("reports.students_tab")}</TabsTrigger>
        </TabsList>
        <TabsContent value="occupancy">
          <OccupancyReport />
        </TabsContent>
        <TabsContent value="students">
          <StudentsReport />
        </TabsContent>
      </Tabs>
    </RequirePermission>
  );
}

function OccupancyReport() {
  const t = useTranslations("hostel");
  const [groupBy, setGroupBy] = useState<"hostel" | "room">("hostel");
  const [hostelId, setHostelId] = useState<number | undefined>(undefined);
  const [asOf, setAsOf] = useState<string | null>(null);
  const params = { group_by: groupBy, hostel_id: hostelId, as_of: asOf ?? undefined };
  const query = useOccupancy(params);
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <FilterSelect
          label={t("reports.group_by")}
          allLabel={t("reports.by_hostel")}
          value={groupBy === "room" ? "room" : undefined}
          onChange={(v) => setGroupBy(v === "room" ? "room" : "hostel")}
          options={[{ value: "room", label: t("reports.by_room") }]}
        />
        <HostelFilter value={hostelId} onChange={setHostelId} />
        <div className="w-full sm:w-44">
          <DatePicker value={asOf} onChange={setAsOf} placeholder={t("reports.as_of_today")} />
        </div>
        <Button
          variant="outline"
          className="ms-auto"
          onClick={() =>
            void hostelApi.occupancyCsv(params).catch(() => toast.error(t("download_failed")))
          }
        >
          <Download data-icon="inline-start" aria-hidden />
          {t("export_csv")}
        </Button>
      </div>
      {query.isPending ? (
        <Skeleton className="h-48 w-full" />
      ) : query.error ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : query.data.rows.length === 0 ? (
        <EmptyState title={t("reports.empty")} />
      ) : (
        <>
          <div className="grid gap-3 sm:grid-cols-3">
            <StatCard label={t("rooms.beds")} value={query.data.total_beds} />
            <StatCard label={t("reports.occupied")} value={query.data.total_occupied} />
            <StatCard
              label={t("reports.free")}
              value={Math.max(query.data.total_beds - query.data.total_occupied, 0)}
            />
          </div>
          <div className="overflow-x-auto rounded-md border">
            <Table aria-label={t("reports.occupancy_tab")}>
              <TableHeader>
                <TableRow>
                  <TableHead>{t("hostel")}</TableHead>
                  {groupBy === "room" ? (
                    <>
                      <TableHead>{t("rooms.room_no")}</TableHead>
                      <TableHead>{t("rooms.room_type")}</TableHead>
                    </>
                  ) : null}
                  <TableHead className="text-end">{t("rooms.beds")}</TableHead>
                  <TableHead className="text-end">{t("reports.occupied")}</TableHead>
                  <TableHead className="text-end">{t("reports.free")}</TableHead>
                  <TableHead className="text-end">{t("occupancy")}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {query.data.rows.map((row) => (
                  <TableRow key={row.id}>
                    <TableCell className="font-medium">{row.hostel_name}</TableCell>
                    {groupBy === "room" ? (
                      <>
                        <TableCell>{row.label}</TableCell>
                        <TableCell>{row.room_type_name}</TableCell>
                      </>
                    ) : null}
                    <TableCell className="text-end tabular-nums">{row.beds}</TableCell>
                    <TableCell className="text-end tabular-nums">{row.occupied}</TableCell>
                    <TableCell className="text-end tabular-nums">{row.available}</TableCell>
                    <TableCell className="text-end tabular-nums" dir="ltr">
                      {row.occupancy_percent}%
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        </>
      )}
    </div>
  );
}

function StudentsReport() {
  const t = useTranslations("hostel");
  const table = useDataTableState({ defaultSize: 50 });
  const [asOf, setAsOf] = useState<string | null>(null);
  const [hostelId, setHostelId] = useState<number | undefined>(undefined);
  const [classSectionId, setClassSectionId] = useState<number | undefined>(undefined);
  const filters = {
    as_of: asOf ?? undefined,
    hostel_id: hostelId,
    class_section_id: classSectionId,
  };
  const query = useHostelReport({ ...table.params, ...filters });
  const columns = useMemo<ColumnDef<HostelReportRow>[]>(
    () => [
      {
        id: "student_name",
        accessorKey: "student_name",
        header: t("student"),
        enableSorting: true,
        enableHiding: false,
      },
      {
        id: "admission_no",
        accessorKey: "admission_no",
        header: t("admission_no"),
        enableSorting: true,
      },
      { accessorKey: "class_section_label", header: t("class_section") },
      { id: "hostel", accessorKey: "hostel_name", header: t("hostel"), enableSorting: true },
      { id: "room_no", accessorKey: "room_no", header: t("rooms.room_no"), enableSorting: true },
      { accessorKey: "room_type_name", header: t("rooms.room_type") },
      { accessorKey: "bed_label", header: t("students.bed_label") },
      {
        accessorKey: "guardian_phone",
        header: t("reports.guardian_phone"),
        cell: ({ row }) => <span dir="ltr">{row.original.guardian_phone ?? ""}</span>,
      },
      {
        accessorKey: "cost_per_bed",
        header: t("rooms.cost_per_bed"),
        cell: ({ row }) => <Money value={row.original.cost_per_bed} />,
      },
      {
        id: "start_date",
        accessorKey: "start_date",
        header: t("students.since"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.start_date} />,
      },
    ],
    [t],
  );
  const reset =
    <T,>(set: (v: T) => void) =>
    (v: T) => {
      set(v);
      table.resetPage();
    };
  return (
    <DataTable
      label={t("reports.students_tab")}
      columns={columns}
      data={query.data}
      state={table}
      isLoading={query.isPending}
      isFetching={query.isFetching}
      error={query.error}
      onRetry={() => void query.refetch()}
      getRowId={(row) => String(row.allocation_id)}
      searchPlaceholder={t("students.search")}
      emptyState={<EmptyState title={t("reports.empty")} />}
      toolbar={
        <>
          <div className="w-full sm:w-44">
            <DatePicker
              value={asOf}
              onChange={reset(setAsOf)}
              placeholder={t("reports.as_of_today")}
            />
          </div>
          <HostelFilter value={hostelId} onChange={reset(setHostelId)} />
          <ClassSectionFilter value={classSectionId} onChange={reset(setClassSectionId)} />
          <Button
            variant="outline"
            className="ms-auto"
            onClick={() =>
              void hostelApi
                .reportCsv({ ...filters, q: table.params.q })
                .catch(() => toast.error(t("download_failed")))
            }
          >
            <Download data-icon="inline-start" aria-hidden />
            {t("export_csv")}
          </Button>
        </>
      }
    />
  );
}
