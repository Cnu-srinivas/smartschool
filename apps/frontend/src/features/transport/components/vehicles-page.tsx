"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { Download, FileText, Paperclip, Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useRef, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import {
  EntityFormSheet,
  NumberField,
  SwitchField,
  TextField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { Can, useCan, usePermission } from "@/lib/permissions";

import { transportApi, useTransportMutation, useVehicleDocuments, useVehicles } from "../api";
import {
  blankToNull,
  vehicleFormSchema,
  type TransportVehicle,
  type TransportVehicleDocument,
  type VehicleFormValues,
} from "../schemas";
import { FilterSelect } from "./shared";

const EMPTY: VehicleFormValues = {
  vehicle_no: "",
  model: "",
  manufacture_year: null,
  registration_no: "",
  chassis_no: "",
  capacity: 40,
  driver_name: "",
  driver_licence: "",
  driver_phone: "",
  note: "",
  is_active: true,
};

function toForm(v: TransportVehicle): VehicleFormValues {
  return {
    vehicle_no: v.vehicle_no,
    model: v.model ?? "",
    manufacture_year: v.manufacture_year,
    registration_no: v.registration_no ?? "",
    chassis_no: v.chassis_no ?? "",
    capacity: v.capacity,
    driver_name: v.driver_name ?? "",
    driver_licence: v.driver_licence ?? "",
    driver_phone: v.driver_phone ?? "",
    note: v.note ?? "",
    is_active: v.is_active,
  };
}

function toBody(values: VehicleFormValues) {
  return {
    vehicle_no: values.vehicle_no.trim(),
    model: blankToNull(values.model),
    manufacture_year: values.manufacture_year,
    registration_no: blankToNull(values.registration_no),
    chassis_no: blankToNull(values.chassis_no),
    capacity: values.capacity,
    driver_name: blankToNull(values.driver_name),
    driver_licence: blankToNull(values.driver_licence),
    driver_phone: blankToNull(values.driver_phone),
    note: blankToNull(values.note),
    is_active: values.is_active,
  };
}

export function VehiclesPage() {
  const t = useTranslations("transport");
  const tCommon = useTranslations("common");
  const table = useDataTableState({ defaultSort: "vehicle_no" });
  const [active, setActive] = useState<string | undefined>(undefined);
  const query = useVehicles({
    ...table.params,
    is_active: active === undefined ? undefined : active === "true",
  });
  const can = useCan();
  const [editing, setEditing] = useState<TransportVehicle | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<TransportVehicle | null>(null);
  const [documentsFor, setDocumentsFor] = useState<TransportVehicle | null>(null);
  const remove = useTransportMutation((id: number) => transportApi.deleteVehicle(id));

  const columns = useMemo<ColumnDef<TransportVehicle>[]>(
    () => [
      {
        accessorKey: "vehicle_no",
        header: t("vehicles.vehicle_no"),
        enableSorting: true,
        enableHiding: false,
      },
      { accessorKey: "model", header: t("vehicles.model"), enableSorting: true },
      {
        accessorKey: "capacity",
        header: t("vehicles.capacity"),
        enableSorting: true,
        cell: ({ row }) => (
          <span className="tabular-nums">
            {row.original.assigned_students} / {row.original.capacity}
          </span>
        ),
        meta: { csv: (row) => row.capacity },
      },
      { accessorKey: "driver_name", header: t("vehicles.driver_name"), enableSorting: true },
      {
        accessorKey: "driver_phone",
        header: t("vehicles.driver_phone"),
        cell: ({ row }) => <span dir="ltr">{row.original.driver_phone ?? ""}</span>,
      },
      { accessorKey: "registration_no", header: t("vehicles.registration_no") },
      {
        accessorKey: "document_count",
        header: t("vehicles.documents"),
        cell: ({ row }) => <span className="tabular-nums">{row.original.document_count}</span>,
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
    <RequirePermission perm="vehicle:view">
      <PageHeader
        title={t("vehicles.title")}
        description={t("vehicles.description")}
        actions={
          <Can perm="vehicle:add">
            <Button onClick={() => setEditing(null)}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("vehicles.create")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("vehicles.title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="transport-vehicles"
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
                hidden: !can("vehicle:edit"),
              },
              {
                label: t("vehicles.documents"),
                icon: Paperclip,
                onSelect: () => setDocumentsFor(row),
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setDeleting(row),
                hidden: !can("vehicle:delete"),
              },
            ]}
          />
        )}
      />
      <VehicleFormSheet
        open={editing !== undefined}
        vehicle={editing ?? null}
        onOpenChange={(open) => !open && setEditing(undefined)}
      />
      <DocumentsSheet vehicle={documentsFor} onClose={() => setDocumentsFor(null)} />
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_title", { name: deleting.vehicle_no })}
          description={t("vehicles.delete_description")}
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

function VehicleFormSheet({
  open,
  vehicle,
  onOpenChange,
}: {
  open: boolean;
  vehicle: TransportVehicle | null;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("transport");
  const form = useForm<VehicleFormValues>({
    resolver: zodResolver(vehicleFormSchema),
    defaultValues: EMPTY,
  });
  const save = useTransportMutation((values: VehicleFormValues) =>
    vehicle
      ? transportApi.updateVehicle(vehicle.id, toBody(values))
      : transportApi.createVehicle(toBody(values)),
  );
  useEffect(() => {
    if (open) form.reset(vehicle ? toForm(vehicle) : EMPTY);
  }, [open, vehicle, form]);

  return (
    <EntityFormSheet
      open={open}
      onOpenChange={onOpenChange}
      title={vehicle ? t("vehicles.edit_title") : t("vehicles.create_title")}
      form={form}
      pending={save.isPending}
      onSubmit={(values) =>
        save.mutate(values, {
          onSuccess: () => {
            toast.success(vehicle ? t("saved") : t("created"));
            onOpenChange(false);
          },
          onError: (error) =>
            applyServerErrors(error, form.setError, [
              "vehicle_no",
              "capacity",
              "manufacture_year",
              "driver_phone",
            ]),
        })
      }
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField
          control={form.control}
          name="vehicle_no"
          label={t("vehicles.vehicle_no")}
          required
        />
        <NumberField
          control={form.control}
          name="capacity"
          label={t("vehicles.capacity")}
          description={t("vehicles.capacity_hint")}
          min={1}
          max={500}
          required
        />
        <TextField control={form.control} name="model" label={t("vehicles.model")} />
        <NumberField
          control={form.control}
          name="manufacture_year"
          label={t("vehicles.manufacture_year")}
          min={1950}
          max={2100}
        />
        <TextField
          control={form.control}
          name="registration_no"
          label={t("vehicles.registration_no")}
        />
        <TextField control={form.control} name="chassis_no" label={t("vehicles.chassis_no")} />
        <TextField control={form.control} name="driver_name" label={t("vehicles.driver_name")} />
        <TextField
          control={form.control}
          name="driver_licence"
          label={t("vehicles.driver_licence")}
        />
        <TextField
          control={form.control}
          name="driver_phone"
          label={t("vehicles.driver_phone")}
          type="tel"
          dir="ltr"
        />
      </div>
      <TextareaField control={form.control} name="note" label={t("note")} />
      <SwitchField control={form.control} name="is_active" label={t("active")} />
    </EntityFormSheet>
  );
}

async function openDocument(vehicleId: number, documentId: number) {
  const { url } = await transportApi.documentUrl(vehicleId, documentId);
  window.open(url, "_blank", "noopener,noreferrer");
}

function DocumentsSheet({
  vehicle,
  onClose,
}: {
  vehicle: TransportVehicle | null;
  onClose: () => void;
}) {
  const t = useTranslations("transport");
  const tCommon = useTranslations("common");
  const vehicleId = vehicle?.id ?? null;
  const query = useVehicleDocuments(vehicleId);
  const canEdit = usePermission("vehicle", "edit");
  const [title, setTitle] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const [deleting, setDeleting] = useState<TransportVehicleDocument | null>(null);
  const upload = useTransportMutation((args: { title: string; file: File }) =>
    transportApi.uploadDocument(vehicleId as number, args.title, args.file),
  );
  const remove = useTransportMutation((docId: number) =>
    transportApi.deleteDocument(vehicleId as number, docId),
  );

  return (
    <Sheet open={vehicle !== null} onOpenChange={(open) => !open && onClose()}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-lg">
        <SheetHeader>
          <SheetTitle>
            {t("vehicles.documents_title", { vehicle: vehicle?.vehicle_no ?? "" })}
          </SheetTitle>
          <SheetDescription>{t("vehicles.documents_hint")}</SheetDescription>
        </SheetHeader>
        <div className="space-y-4 px-4 pb-6">
          {canEdit ? (
            <div className="space-y-3 rounded-md border p-3">
              <div className="space-y-1">
                <Label htmlFor="vehicle-doc-title">{t("vehicles.document_title")}</Label>
                <Input
                  id="vehicle-doc-title"
                  value={title}
                  maxLength={150}
                  onChange={(e) => setTitle(e.target.value)}
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="vehicle-doc-file">{t("vehicles.file")}</Label>
                <Input
                  id="vehicle-doc-file"
                  ref={inputRef}
                  type="file"
                  onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                />
              </div>
              <Button
                disabled={!title.trim() || !file || upload.isPending}
                onClick={() =>
                  file &&
                  upload.mutate(
                    { title: title.trim(), file },
                    {
                      onSuccess: () => {
                        toast.success(t("vehicles.document_uploaded"));
                        setTitle("");
                        setFile(null);
                        if (inputRef.current) inputRef.current.value = "";
                      },
                    },
                  )
                }
              >
                <Plus data-icon="inline-start" aria-hidden />
                {t("vehicles.upload")}
              </Button>
            </div>
          ) : null}
          {query.isPending ? (
            <Skeleton className="h-24 w-full" />
          ) : query.error ? (
            <ErrorState error={query.error} onRetry={() => void query.refetch()} />
          ) : query.data.length === 0 ? (
            <EmptyState icon={FileText} title={t("vehicles.no_documents")} />
          ) : (
            <ul className="divide-y rounded-md border">
              {query.data.map((doc) => (
                <li key={doc.id} className="flex items-center justify-between gap-2 p-3">
                  <div className="min-w-0">
                    <p className="truncate font-medium">{doc.title}</p>
                    <p className="truncate text-xs text-muted-foreground">
                      {doc.original_name} · <DateText value={doc.created_at} />
                    </p>
                  </div>
                  <div className="flex gap-1">
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label={t("vehicles.download")}
                      onClick={() =>
                        void openDocument(doc.vehicle_id, doc.id).catch(() =>
                          toast.error(t("vehicles.download_failed")),
                        )
                      }
                    >
                      <Download className="size-4" aria-hidden />
                    </Button>
                    {canEdit ? (
                      <Button
                        variant="ghost"
                        size="icon"
                        aria-label={tCommon("delete")}
                        onClick={() => setDeleting(doc)}
                      >
                        <Trash2 className="size-4" aria-hidden />
                      </Button>
                    ) : null}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
        {deleting ? (
          <ConfirmDialog
            open
            onOpenChange={(open) => !open && setDeleting(null)}
            title={t("delete_title", { name: deleting.title })}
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
      </SheetContent>
    </Sheet>
  );
}
