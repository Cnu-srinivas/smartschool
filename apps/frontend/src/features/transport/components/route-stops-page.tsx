"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import {
  ArrowDown,
  ArrowUp,
  MapPinned,
  Pencil,
  Plus,
  Route as RouteIcon,
  Trash2,
} from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import {
  AsyncSelectField,
  EntityFormDialog,
  TextField,
  applyServerErrors,
} from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Can, usePermission } from "@/lib/permissions";

import { transportApi, useRouteOptions, useStops, useTransportMutation } from "../api";
import {
  stopFormSchema,
  timeFromInput,
  timeToInput,
  type StopFormValues,
  type TransportPickupPoint,
  type TransportRouteStop,
} from "../schemas";
import { TimeText } from "./shared";

const EMPTY: StopFormValues = {
  pickup_point_id: 0,
  pickup_time: "",
  drop_time: "",
  distance_km: "",
};

export function RouteStopsPage() {
  const t = useTranslations("transport");
  const tCommon = useTranslations("common");
  const routes = useRouteOptions();
  const [routeId, setRouteId] = useState<number | null>(null);
  const selected = routeId ?? routes.data?.items[0]?.id ?? null;
  const stops = useStops(
    { route_id: selected ?? undefined, size: 200, sort: "stop_order" },
    selected !== null,
  );
  const canEdit = usePermission("route_pickup_point", "edit");
  const canDelete = usePermission("route_pickup_point", "delete");
  const [editing, setEditing] = useState<TransportRouteStop | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<TransportRouteStop | null>(null);
  const reorder = useTransportMutation((ids: number[]) =>
    transportApi.reorderStops(selected as number, ids),
  );
  const remove = useTransportMutation((id: number) => transportApi.deleteStop(id));
  const items = stops.data?.items ?? [];

  const move = (index: number, delta: number) => {
    const ids = items.map((s) => s.id);
    const target = index + delta;
    if (target < 0 || target >= ids.length) return;
    [ids[index], ids[target]] = [ids[target] as number, ids[index] as number];
    reorder.mutate(ids, { onSuccess: () => toast.success(t("stops.reordered")) });
  };

  return (
    <RequirePermission perm="route_pickup_point:view">
      <PageHeader
        title={t("stops.title")}
        description={t("stops.description")}
        actions={
          <Can perm="route_pickup_point:add">
            <Button onClick={() => setEditing(null)} disabled={selected === null}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("stops.create")}
            </Button>
          </Can>
        }
      />
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Select
          value={selected ? String(selected) : ""}
          onValueChange={(v) => setRouteId(Number(v))}
          disabled={routes.isPending || (routes.data?.items.length ?? 0) === 0}
        >
          <SelectTrigger className="w-full sm:w-64" aria-label={t("route")}>
            <SelectValue placeholder={t("choose_route")} />
          </SelectTrigger>
          <SelectContent>
            {(routes.data?.items ?? []).map((r) => (
              <SelectItem key={r.id} value={String(r.id)}>
                {r.title}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      {routes.isPending || (selected !== null && stops.isPending) ? (
        <Skeleton className="h-48 w-full" />
      ) : routes.error ? (
        <ErrorState error={routes.error} onRetry={() => void routes.refetch()} />
      ) : selected === null ? (
        <EmptyState icon={RouteIcon} title={t("no_routes")} description={t("no_routes_hint")} />
      ) : stops.error ? (
        <ErrorState error={stops.error} onRetry={() => void stops.refetch()} />
      ) : items.length === 0 ? (
        <EmptyState icon={MapPinned} title={t("stops.empty")} description={t("stops.empty_hint")} />
      ) : (
        <div className="overflow-x-auto rounded-md border">
          <Table aria-label={t("stops.title")}>
            <TableHeader>
              <TableRow>
                <TableHead className="w-16">{t("stops.order")}</TableHead>
                <TableHead>{t("pickup_point")}</TableHead>
                <TableHead>{t("pickup_time")}</TableHead>
                <TableHead>{t("drop_time")}</TableHead>
                <TableHead className="text-end">{t("distance_km")}</TableHead>
                <TableHead className="text-end">{t("students_today")}</TableHead>
                <TableHead className="w-40">
                  <span className="sr-only">{t("actions")}</span>
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {items.map((stop, index) => (
                <TableRow key={stop.id}>
                  <TableCell className="tabular-nums">{stop.stop_order}</TableCell>
                  <TableCell>
                    <p className="font-medium">{stop.pickup_point_name}</p>
                    {stop.address ? (
                      <p className="text-xs text-muted-foreground">{stop.address}</p>
                    ) : null}
                  </TableCell>
                  <TableCell>
                    <TimeText value={stop.pickup_time} />
                  </TableCell>
                  <TableCell>
                    <TimeText value={stop.drop_time} />
                  </TableCell>
                  <TableCell className="text-end tabular-nums">{stop.distance_km ?? "—"}</TableCell>
                  <TableCell className="text-end tabular-nums">{stop.assigned_students}</TableCell>
                  <TableCell>
                    <div className="flex justify-end gap-1">
                      {canEdit ? (
                        <>
                          <Button
                            variant="ghost"
                            size="icon"
                            aria-label={t("stops.move_up")}
                            disabled={index === 0 || reorder.isPending}
                            onClick={() => move(index, -1)}
                          >
                            <ArrowUp className="size-4" aria-hidden />
                          </Button>
                          <Button
                            variant="ghost"
                            size="icon"
                            aria-label={t("stops.move_down")}
                            disabled={index === items.length - 1 || reorder.isPending}
                            onClick={() => move(index, 1)}
                          >
                            <ArrowDown className="size-4" aria-hidden />
                          </Button>
                          <Button
                            variant="ghost"
                            size="icon"
                            aria-label={tCommon("edit")}
                            onClick={() => setEditing(stop)}
                          >
                            <Pencil className="size-4" aria-hidden />
                          </Button>
                        </>
                      ) : null}
                      {canDelete ? (
                        <Button
                          variant="ghost"
                          size="icon"
                          aria-label={tCommon("delete")}
                          onClick={() => setDeleting(stop)}
                        >
                          <Trash2 className="size-4" aria-hidden />
                        </Button>
                      ) : null}
                    </div>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
      {selected !== null ? (
        <StopFormDialog
          open={editing !== undefined}
          routeId={selected}
          stop={editing ?? null}
          onOpenChange={(open) => !open && setEditing(undefined)}
        />
      ) : null}
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_title", { name: deleting.pickup_point_name })}
          description={t("stops.delete_description")}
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

function StopFormDialog({
  open,
  routeId,
  stop,
  onOpenChange,
}: {
  open: boolean;
  routeId: number;
  stop: TransportRouteStop | null;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("transport");
  const form = useForm<StopFormValues>({
    resolver: zodResolver(stopFormSchema),
    defaultValues: EMPTY,
  });
  const save = useTransportMutation((values: StopFormValues) => {
    const body = {
      pickup_time: timeFromInput(values.pickup_time),
      drop_time: timeFromInput(values.drop_time),
      distance_km: values.distance_km || null,
    };
    return stop
      ? transportApi.updateStop(stop.id, body)
      : transportApi.addStop(routeId, { ...body, pickup_point_id: values.pickup_point_id });
  });
  useEffect(() => {
    if (open)
      form.reset(
        stop
          ? {
              pickup_point_id: stop.pickup_point_id,
              pickup_time: timeToInput(stop.pickup_time),
              drop_time: timeToInput(stop.drop_time),
              distance_km: stop.distance_km ?? "",
            }
          : EMPTY,
      );
  }, [open, stop, form]);
  return (
    <EntityFormDialog
      open={open}
      onOpenChange={onOpenChange}
      title={stop ? t("stops.edit_title") : t("stops.create_title")}
      form={form}
      pending={save.isPending}
      onSubmit={(values) =>
        save.mutate(values, {
          onSuccess: () => {
            toast.success(stop ? t("saved") : t("created"));
            onOpenChange(false);
          },
          onError: (error) =>
            applyServerErrors(error, form.setError, [
              "pickup_point_id",
              "pickup_time",
              "drop_time",
              "distance_km",
            ]),
        })
      }
    >
      <AsyncSelectField<StopFormValues, "pickup_point_id", TransportPickupPoint>
        control={form.control}
        name="pickup_point_id"
        label={t("pickup_point")}
        endpoint="/transport/pickup-points"
        toOption={(p) => ({ value: p.id, label: p.name, description: p.address ?? undefined })}
        initialOption={stop ? { value: stop.pickup_point_id, label: stop.pickup_point_name } : null}
        disabled={Boolean(stop)}
        required
      />
      <div className="grid gap-4 sm:grid-cols-3">
        <TextField
          control={form.control}
          name="pickup_time"
          label={t("pickup_time")}
          type="time"
          dir="ltr"
        />
        <TextField
          control={form.control}
          name="drop_time"
          label={t("drop_time")}
          type="time"
          dir="ltr"
        />
        <TextField
          control={form.control}
          name="distance_km"
          label={t("distance_km")}
          inputMode="decimal"
          dir="ltr"
        />
      </div>
    </EntityFormDialog>
  );
}
