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

import {
  transportApi,
  usePickupPoints,
  useTransportReport,
  useTransportSummary,
  useVehicles,
} from "../api";
import type { SummaryGroup, TransportReportRow } from "../schemas";
import { ClassSectionFilter, FilterSelect, RouteFilter, TimeText } from "./shared";

export function TransportReportsPage() {
  const t = useTranslations("transport");
  return (
    <RequirePermission perm="transport_report:view">
      <PageHeader title={t("reports.title")} description={t("reports.description")} />
      <Tabs defaultValue="students" className="space-y-4">
        <TabsList>
          <TabsTrigger value="students">{t("reports.students_tab")}</TabsTrigger>
          <TabsTrigger value="summary">{t("reports.summary_tab")}</TabsTrigger>
        </TabsList>
        <TabsContent value="students">
          <StudentsReport />
        </TabsContent>
        <TabsContent value="summary">
          <SummaryReport />
        </TabsContent>
      </Tabs>
    </RequirePermission>
  );
}

function StudentsReport() {
  const t = useTranslations("transport");
  const table = useDataTableState({ defaultSize: 50 });
  const [asOf, setAsOf] = useState<string | null>(null);
  const [classSectionId, setClassSectionId] = useState<number | undefined>(undefined);
  const [routeId, setRouteId] = useState<number | undefined>(undefined);
  const [pointId, setPointId] = useState<string | undefined>(undefined);
  const [vehicleId, setVehicleId] = useState<string | undefined>(undefined);
  const points = usePickupPoints({ size: 200, sort: "name", route_id: routeId });
  const vehicles = useVehicles({ size: 200, sort: "vehicle_no" });
  const filters = {
    as_of: asOf ?? undefined,
    class_section_id: classSectionId,
    route_id: routeId,
    pickup_point_id: pointId ? Number(pointId) : undefined,
    vehicle_id: vehicleId ? Number(vehicleId) : undefined,
  };
  const query = useTransportReport({ ...table.params, ...filters });
  const reset =
    <T,>(set: (v: T) => void) =>
    (v: T) => {
      set(v);
      table.resetPage();
    };

  const columns = useMemo<ColumnDef<TransportReportRow>[]>(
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
      { id: "route", accessorKey: "route_title", header: t("route"), enableSorting: true },
      {
        id: "pickup_point",
        accessorKey: "pickup_point_name",
        header: t("pickup_point"),
        enableSorting: true,
      },
      {
        id: "pickup_time",
        accessorKey: "pickup_time",
        header: t("pickup_time"),
        enableSorting: true,
        cell: ({ row }) => <TimeText value={row.original.pickup_time} />,
      },
      {
        accessorKey: "drop_time",
        header: t("drop_time"),
        cell: ({ row }) => <TimeText value={row.original.drop_time} />,
      },
      { id: "vehicle_no", accessorKey: "vehicle_no", header: t("vehicle"), enableSorting: true },
      { accessorKey: "driver_name", header: t("vehicles.driver_name") },
      {
        accessorKey: "guardian_phone",
        header: t("reports.guardian_phone"),
        cell: ({ row }) => <span dir="ltr">{row.original.guardian_phone ?? ""}</span>,
      },
      {
        accessorKey: "monthly_fee",
        header: t("monthly_fee"),
        cell: ({ row }) =>
          row.original.monthly_fee ? <Money value={row.original.monthly_fee} /> : null,
      },
      {
        accessorKey: "start_date",
        header: t("students.since"),
        cell: ({ row }) => <DateText value={row.original.start_date} />,
      },
    ],
    [t],
  );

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
      getRowId={(row) => String(row.assignment_id)}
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
          <ClassSectionFilter value={classSectionId} onChange={reset(setClassSectionId)} />
          <RouteFilter
            value={routeId}
            onChange={(v) => {
              setRouteId(v);
              setPointId(undefined);
              table.resetPage();
            }}
          />
          <FilterSelect
            label={t("pickup_point")}
            allLabel={t("all_points")}
            value={pointId}
            onChange={reset(setPointId)}
            options={(points.data?.items ?? []).map((p) => ({
              value: String(p.id),
              label: p.name,
            }))}
          />
          <FilterSelect
            label={t("vehicle")}
            allLabel={t("all_vehicles")}
            value={vehicleId}
            onChange={reset(setVehicleId)}
            options={(vehicles.data?.items ?? []).map((v) => ({
              value: String(v.id),
              label: v.vehicle_no,
            }))}
          />
          <Button
            variant="outline"
            className="ms-auto"
            onClick={() =>
              void transportApi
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

function SummaryReport() {
  const t = useTranslations("transport");
  const [groupBy, setGroupBy] = useState<SummaryGroup>("route");
  const [asOf, setAsOf] = useState<string | null>(null);
  const params = { group_by: groupBy, as_of: asOf ?? undefined };
  const query = useTransportSummary(params);
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <FilterSelect
          label={t("reports.group_by")}
          allLabel={t("reports.by_route")}
          value={groupBy === "route" ? undefined : groupBy}
          onChange={(v) => setGroupBy((v as SummaryGroup | undefined) ?? "route")}
          options={[
            { value: "pickup_point", label: t("reports.by_pickup_point") },
            { value: "vehicle", label: t("reports.by_vehicle") },
          ]}
        />
        <div className="w-full sm:w-44">
          <DatePicker value={asOf} onChange={setAsOf} placeholder={t("reports.as_of_today")} />
        </div>
        <Button
          variant="outline"
          className="ms-auto"
          onClick={() =>
            void transportApi.summaryCsv(params).catch(() => toast.error(t("download_failed")))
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
            <StatCard label={t("reports.total_students")} value={query.data.total_students} />
            <StatCard label={t("reports.as_of")} value={<DateText value={query.data.as_of} />} />
          </div>
          <div className="overflow-x-auto rounded-md border">
            <Table aria-label={t("reports.summary_tab")}>
              <TableHeader>
                <TableRow>
                  <TableHead>
                    {groupBy === "route"
                      ? t("route")
                      : groupBy === "vehicle"
                        ? t("vehicle")
                        : t("pickup_point")}
                  </TableHead>
                  <TableHead className="text-end">{t("reports.students")}</TableHead>
                  {groupBy !== "pickup_point" ? (
                    <>
                      <TableHead className="text-end">{t("routes.vehicles")}</TableHead>
                      <TableHead className="text-end">{t("route_vehicles.seats")}</TableHead>
                    </>
                  ) : (
                    <TableHead className="text-end">{t("monthly_fee")}</TableHead>
                  )}
                </TableRow>
              </TableHeader>
              <TableBody>
                {query.data.rows.map((row) => (
                  <TableRow key={row.id ?? "none"}>
                    <TableCell className="font-medium">
                      {row.id === null ? t("reports.no_vehicle") : row.label}
                    </TableCell>
                    <TableCell className="text-end tabular-nums">{row.students}</TableCell>
                    {groupBy !== "pickup_point" ? (
                      <>
                        <TableCell className="text-end tabular-nums">{row.vehicles}</TableCell>
                        <TableCell className="text-end tabular-nums">
                          {row.capacity ?? "—"}
                        </TableCell>
                      </>
                    ) : (
                      <TableCell className="text-end">
                        {row.monthly_fee ? <Money value={row.monthly_fee} /> : "—"}
                      </TableCell>
                    )}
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
