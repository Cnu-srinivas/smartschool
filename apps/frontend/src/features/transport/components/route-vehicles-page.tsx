"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { EntityFormDialog, SelectField, applyServerErrors } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { Can, usePermission } from "@/lib/permissions";

import {
  transportApi,
  useRouteOptions,
  useRouteVehicles,
  useTransportMutation,
  useVehicles,
} from "../api";
import {
  routeVehicleFormSchema,
  type RouteVehicleFormValues,
  type TransportRouteVehicle,
} from "../schemas";
import { RouteFilter } from "./shared";

export function RouteVehiclesPage() {
  const t = useTranslations("transport");
  const table = useDataTableState({ defaultSort: "route" });
  const [routeId, setRouteId] = useState<number | undefined>(undefined);
  const query = useRouteVehicles({ ...table.params, route_id: routeId });
  const canDelete = usePermission("assign_vehicle", "delete");
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState<TransportRouteVehicle | null>(null);
  const remove = useTransportMutation((id: number) => transportApi.removeRouteVehicle(id));

  const columns = useMemo<ColumnDef<TransportRouteVehicle>[]>(
    () => [
      { id: "route", accessorKey: "route_title", header: t("route"), enableSorting: true },
      {
        id: "vehicle_no",
        accessorKey: "vehicle_no",
        header: t("vehicles.vehicle_no"),
        enableSorting: true,
      },
      { accessorKey: "vehicle_model", header: t("vehicles.model") },
      { accessorKey: "driver_name", header: t("vehicles.driver_name") },
      {
        accessorKey: "driver_phone",
        header: t("vehicles.driver_phone"),
        cell: ({ row }) => <span dir="ltr">{row.original.driver_phone ?? ""}</span>,
      },
      {
        id: "seats",
        header: t("route_vehicles.seats"),
        meta: { csv: (row) => `${row.assigned_students}/${row.capacity}` },
        cell: ({ row }) => (
          <span className="tabular-nums">
            {row.original.assigned_students} / {row.original.capacity}
          </span>
        ),
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm="assign_vehicle:view">
      <PageHeader
        title={t("route_vehicles.title")}
        description={t("route_vehicles.description")}
        actions={
          <Can perm="assign_vehicle:add">
            <Button onClick={() => setAdding(true)}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("route_vehicles.create")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("route_vehicles.title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="transport-route-vehicles"
        toolbar={
          <RouteFilter
            value={routeId}
            onChange={(v) => {
              setRouteId(v);
              table.resetPage();
            }}
          />
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: t("route_vehicles.remove"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setRemoving(row),
                hidden: !canDelete,
              },
            ]}
          />
        )}
      />
      <AssignVehicleDialog open={adding} onOpenChange={setAdding} defaultRouteId={routeId} />
      {removing ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setRemoving(null)}
          title={t("route_vehicles.remove_title", {
            vehicle: removing.vehicle_no,
            route: removing.route_title,
          })}
          description={t("route_vehicles.remove_description")}
          confirmLabel={t("route_vehicles.remove")}
          destructive
          pending={remove.isPending}
          onConfirm={() =>
            remove.mutate(removing.id, {
              onSuccess: () => {
                toast.success(t("route_vehicles.removed"));
                setRemoving(null);
              },
            })
          }
        />
      ) : null}
    </RequirePermission>
  );
}

function AssignVehicleDialog({
  open,
  onOpenChange,
  defaultRouteId,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  defaultRouteId?: number;
}) {
  const t = useTranslations("transport");
  const routes = useRouteOptions(open);
  const vehicles = useVehicles({ size: 200, sort: "vehicle_no", is_active: true }, open);
  const form = useForm<RouteVehicleFormValues>({
    resolver: zodResolver(routeVehicleFormSchema),
    defaultValues: { route_id: 0, vehicle_id: 0 },
  });
  const save = useTransportMutation((values: RouteVehicleFormValues) =>
    transportApi.addRouteVehicle(values),
  );
  useEffect(() => {
    if (open) form.reset({ route_id: defaultRouteId ?? 0, vehicle_id: 0 });
  }, [open, defaultRouteId, form]);
  return (
    <EntityFormDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("route_vehicles.create_title")}
      description={t("route_vehicles.create_hint")}
      form={form}
      pending={save.isPending}
      onSubmit={(values) =>
        save.mutate(values, {
          onSuccess: () => {
            toast.success(t("route_vehicles.assigned"));
            onOpenChange(false);
          },
          onError: (error) => applyServerErrors(error, form.setError, ["route_id", "vehicle_id"]),
        })
      }
    >
      <SelectField
        control={form.control}
        name="route_id"
        label={t("route")}
        numeric
        required
        options={(routes.data?.items ?? [])
          .filter((r) => r.is_active)
          .map((r) => ({ value: String(r.id), label: r.title }))}
      />
      <SelectField
        control={form.control}
        name="vehicle_id"
        label={t("vehicle")}
        numeric
        required
        options={(vehicles.data?.items ?? []).map((v) => ({
          value: String(v.id),
          label: `${v.vehicle_no} (${t("seats_count", { count: v.capacity })})`,
        }))}
      />
    </EntityFormDialog>
  );
}
