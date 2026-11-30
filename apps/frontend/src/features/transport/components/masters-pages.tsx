"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { MapPin, Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import {
  EntityFormDialog,
  SwitchField,
  TextField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Can, useCan } from "@/lib/permissions";

import { transportApi, usePickupPoints, useRoutes, useTransportMutation } from "../api";
import {
  blankToNull,
  pickupPointFormSchema,
  routeFormSchema,
  type PickupPointFormValues,
  type RouteFormValues,
  type TransportPickupPoint,
  type TransportRoute,
} from "../schemas";
import { FilterSelect } from "./shared";

/* ---------------------------------- Routes ---------------------------------- */

const EMPTY_ROUTE: RouteFormValues = { title: "", description: "", is_active: true };

export function RoutesPage() {
  const t = useTranslations("transport");
  const tCommon = useTranslations("common");
  const table = useDataTableState({ defaultSort: "title" });
  const [active, setActive] = useState<string | undefined>(undefined);
  const query = useRoutes({
    ...table.params,
    is_active: active === undefined ? undefined : active === "true",
  });
  const can = useCan();
  const [editing, setEditing] = useState<TransportRoute | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<TransportRoute | null>(null);
  const remove = useTransportMutation((id: number) => transportApi.deleteRoute(id));

  const columns = useMemo<ColumnDef<TransportRoute>[]>(
    () => [
      {
        accessorKey: "title",
        header: t("routes.route_title"),
        enableSorting: true,
        enableHiding: false,
      },
      { accessorKey: "description", header: t("description") },
      {
        accessorKey: "stop_count",
        header: t("routes.stops"),
        cell: ({ row }) => <span className="tabular-nums">{row.original.stop_count}</span>,
      },
      {
        accessorKey: "vehicle_count",
        header: t("routes.vehicles"),
        cell: ({ row }) => <span className="tabular-nums">{row.original.vehicle_count}</span>,
      },
      {
        accessorKey: "assigned_students",
        header: t("students_today"),
        cell: ({ row }) => <span className="tabular-nums">{row.original.assigned_students}</span>,
      },
      {
        accessorKey: "is_active",
        header: t("status"),
        meta: { csv: (row) => (row.is_active ? t("active") : t("inactive")) },
        cell: ({ row }) => <StatusBadge status={row.original.is_active ? "active" : "inactive"} />,
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm="route:view">
      <PageHeader
        title={t("routes.title")}
        description={t("routes.description")}
        actions={
          <Can perm="route:add">
            <Button onClick={() => setEditing(null)}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("routes.create")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("routes.title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="transport-routes"
        toolbar={
          <FilterSelect
            label={t("status")}
            allLabel={t("all_statuses")}
            value={active}
            onChange={(v) => {
              setActive(v);
              table.resetPage();
            }}
            options={[
              { value: "true", label: t("active") },
              { value: "false", label: t("inactive") },
            ]}
          />
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: tCommon("edit"),
                icon: Pencil,
                onSelect: () => setEditing(row),
                hidden: !can("route:edit"),
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setDeleting(row),
                hidden: !can("route:delete"),
              },
            ]}
          />
        )}
      />
      <RouteFormDialog
        open={editing !== undefined}
        route={editing ?? null}
        onOpenChange={(open) => !open && setEditing(undefined)}
      />
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_title", { name: deleting.title })}
          description={t("routes.delete_description")}
          confirmLabel={tCommon("delete")}
          destructive
          pending={remove.isPending}
          onConfirm={() =>
            remove.mutate(deleting.id, {
              onSuccess: () => {
                toast.success(t("deleted"));
                setDeleting(null);
              },
            })
          }
        />
      ) : null}
    </RequirePermission>
  );
}

function RouteFormDialog({
  open,
  route,
  onOpenChange,
}: {
  open: boolean;
  route: TransportRoute | null;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("transport");
  const form = useForm<RouteFormValues>({
    resolver: zodResolver(routeFormSchema),
    defaultValues: EMPTY_ROUTE,
  });
  const save = useTransportMutation((values: RouteFormValues) => {
    const body = {
      title: values.title.trim(),
      description: blankToNull(values.description),
      is_active: values.is_active,
    };
    return route ? transportApi.updateRoute(route.id, body) : transportApi.createRoute(body);
  });
  useEffect(() => {
    if (open)
      form.reset(
        route
          ? { title: route.title, description: route.description ?? "", is_active: route.is_active }
          : EMPTY_ROUTE,
      );
  }, [open, route, form]);
  return (
    <EntityFormDialog
      open={open}
      onOpenChange={onOpenChange}
      title={route ? t("routes.edit_title") : t("routes.create_title")}
      form={form}
      pending={save.isPending}
      onSubmit={(values) =>
        save.mutate(values, {
          onSuccess: () => {
            toast.success(route ? t("saved") : t("created"));
            onOpenChange(false);
          },
          onError: (error) => applyServerErrors(error, form.setError, ["title", "description"]),
        })
      }
    >
      <TextField control={form.control} name="title" label={t("routes.route_title")} required />
      <TextareaField control={form.control} name="description" label={t("description")} />
      <SwitchField control={form.control} name="is_active" label={t("active")} />
    </EntityFormDialog>
  );
}

/* ------------------------------- Pickup points ------------------------------ */

const EMPTY_POINT: PickupPointFormValues = { name: "", address: "", latitude: "", longitude: "" };

function mapUrl(point: TransportPickupPoint): string | null {
  if (!point.latitude || !point.longitude) return null;
  const lat = encodeURIComponent(point.latitude);
  const lng = encodeURIComponent(point.longitude);
  return `https://www.openstreetmap.org/?mlat=${lat}&mlon=${lng}#map=17/${lat}/${lng}`;
}

export function PickupPointsPage() {
  const t = useTranslations("transport");
  const tCommon = useTranslations("common");
  const table = useDataTableState({ defaultSort: "name" });
  const query = usePickupPoints(table.params);
  const can = useCan();
  const [editing, setEditing] = useState<TransportPickupPoint | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<TransportPickupPoint | null>(null);
  const remove = useTransportMutation((id: number) => transportApi.deletePoint(id));

  const columns = useMemo<ColumnDef<TransportPickupPoint>[]>(
    () => [
      { accessorKey: "name", header: t("points.name"), enableSorting: true, enableHiding: false },
      { accessorKey: "address", header: t("points.address") },
      {
        id: "coordinates",
        header: t("points.coordinates"),
        meta: {
          csv: (row) => (row.latitude ? `${row.latitude}, ${row.longitude ?? ""}` : ""),
        },
        cell: ({ row }) => {
          const url = mapUrl(row.original);
          return url ? (
            <a
              href={url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 text-primary underline-offset-4 hover:underline"
            >
              <MapPin className="size-3" aria-hidden />
              <span dir="ltr" className="tabular-nums">
                {row.original.latitude}, {row.original.longitude}
              </span>
            </a>
          ) : (
            <span className="text-muted-foreground">—</span>
          );
        },
      },
      {
        accessorKey: "route_count",
        header: t("points.routes"),
        cell: ({ row }) => <span className="tabular-nums">{row.original.route_count}</span>,
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm="pickup_point:view">
      <PageHeader
        title={t("points.title")}
        description={t("points.description")}
        actions={
          <Can perm="pickup_point:add">
            <Button onClick={() => setEditing(null)}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("points.create")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("points.title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="transport-pickup-points"
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: tCommon("edit"),
                icon: Pencil,
                onSelect: () => setEditing(row),
                hidden: !can("pickup_point:edit"),
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setDeleting(row),
                hidden: !can("pickup_point:delete"),
              },
            ]}
          />
        )}
      />
      <PointFormDialog
        open={editing !== undefined}
        point={editing ?? null}
        onOpenChange={(open) => !open && setEditing(undefined)}
      />
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_title", { name: deleting.name })}
          description={t("points.delete_description")}
          confirmLabel={tCommon("delete")}
          destructive
          pending={remove.isPending}
          onConfirm={() =>
            remove.mutate(deleting.id, {
              onSuccess: () => {
                toast.success(t("deleted"));
                setDeleting(null);
              },
            })
          }
        />
      ) : null}
    </RequirePermission>
  );
}

function PointFormDialog({
  open,
  point,
  onOpenChange,
}: {
  open: boolean;
  point: TransportPickupPoint | null;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("transport");
  const form = useForm<PickupPointFormValues>({
    resolver: zodResolver(pickupPointFormSchema),
    defaultValues: EMPTY_POINT,
  });
  const save = useTransportMutation((values: PickupPointFormValues) => {
    const body = {
      name: values.name.trim(),
      address: blankToNull(values.address),
      latitude: blankToNull(values.latitude),
      longitude: blankToNull(values.longitude),
    };
    return point ? transportApi.updatePoint(point.id, body) : transportApi.createPoint(body);
  });
  useEffect(() => {
    if (open)
      form.reset(
        point
          ? {
              name: point.name,
              address: point.address ?? "",
              latitude: point.latitude ?? "",
              longitude: point.longitude ?? "",
            }
          : EMPTY_POINT,
      );
  }, [open, point, form]);
  return (
    <EntityFormDialog
      open={open}
      onOpenChange={onOpenChange}
      title={point ? t("points.edit_title") : t("points.create_title")}
      form={form}
      pending={save.isPending}
      onSubmit={(values) =>
        save.mutate(values, {
          onSuccess: () => {
            toast.success(point ? t("saved") : t("created"));
            onOpenChange(false);
          },
          onError: (error) =>
            applyServerErrors(error, form.setError, ["name", "address", "latitude", "longitude"]),
        })
      }
    >
      <TextField control={form.control} name="name" label={t("points.name")} required />
      <TextareaField control={form.control} name="address" label={t("points.address")} />
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField
          control={form.control}
          name="latitude"
          label={t("points.latitude")}
          inputMode="decimal"
          dir="ltr"
          placeholder="12.971599"
        />
        <TextField
          control={form.control}
          name="longitude"
          label={t("points.longitude")}
          inputMode="decimal"
          dir="ltr"
          placeholder="77.594566"
        />
      </div>
      <p className="text-xs text-muted-foreground">{t("points.coordinates_hint")}</p>
    </EntityFormDialog>
  );
}
