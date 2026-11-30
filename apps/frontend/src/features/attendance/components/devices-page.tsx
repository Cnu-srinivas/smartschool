"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { KeyRound, Pencil, Plus, Power, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { EntityFormDialog, TextField, applyServerErrors } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import {
  Dialog as UiDialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Can, usePermission } from "@/lib/permissions";

import { useDeviceMutations, useDevices } from "../api";
import type { Device, DeviceWithSecret } from "../schemas";

type Dialog =
  { kind: "form"; device: Device | null } | { kind: "delete" | "rotate"; device: Device } | null;

export function DevicesPage() {
  const t = useTranslations("attendance");
  const tCommon = useTranslations("common");
  const table = useDataTableState({ defaultSort: "name" });
  const query = useDevices(table.params);
  const mutations = useDeviceMutations();
  const canEdit = usePermission("student_attendance", "edit");
  const [dialog, setDialog] = useState<Dialog>(null);
  const [secret, setSecret] = useState<DeviceWithSecret | null>(null);

  const columns = useMemo<ColumnDef<Device>[]>(
    () => [
      { accessorKey: "name", header: t("device_name"), enableSorting: true, enableHiding: false },
      {
        accessorKey: "serial_number",
        header: t("serial_number"),
        enableSorting: true,
        cell: ({ row }) => <code className="text-xs">{row.original.serial_number}</code>,
      },
      { accessorKey: "location", header: t("location") },
      {
        accessorKey: "is_active",
        header: t("status"),
        meta: { csv: (row) => (row.is_active ? "active" : "inactive") },
        cell: ({ row }) => <StatusBadge status={row.original.is_active ? "active" : "inactive"} />,
      },
      {
        accessorKey: "last_seen_at",
        header: t("last_seen"),
        cell: ({ row }) =>
          row.original.last_seen_at ? <DateText value={row.original.last_seen_at} withTime /> : "-",
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm={["student_attendance:edit", "biometric_attendance_log:view"]}>
      <PageHeader
        title={t("devices_title")}
        description={t("devices_description")}
        actions={
          <Can perm="student_attendance:edit">
            <Button onClick={() => setDialog({ kind: "form", device: null })}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("add_device")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("devices_title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="attendance-devices"
        rowActions={(device) => (
          <RowActions
            actions={[
              {
                label: tCommon("edit"),
                icon: Pencil,
                hidden: !canEdit,
                onSelect: () => setDialog({ kind: "form", device }),
              },
              {
                label: device.is_active ? t("deactivate") : t("activate"),
                icon: Power,
                hidden: !canEdit,
                onSelect: () =>
                  mutations.update.mutate(
                    { id: device.id, body: { name: device.name, is_active: !device.is_active } },
                    { onSuccess: () => toast.success(t("device_saved")) },
                  ),
              },
              {
                label: t("rotate_secret"),
                icon: KeyRound,
                hidden: !canEdit,
                onSelect: () => setDialog({ kind: "rotate", device }),
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                hidden: !canEdit,
                onSelect: () => setDialog({ kind: "delete", device }),
              },
            ]}
          />
        )}
      />
      <DeviceFormDialog
        open={dialog?.kind === "form"}
        device={dialog?.kind === "form" ? dialog.device : null}
        onOpenChange={(open) => !open && setDialog(null)}
        onCreated={setSecret}
      />
      {dialog?.kind === "delete" || dialog?.kind === "rotate" ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDialog(null)}
          title={
            dialog.kind === "delete"
              ? t("delete_device_title", { name: dialog.device.name })
              : t("rotate_secret")
          }
          description={
            dialog.kind === "delete" ? t("delete_device_description") : t("rotate_description")
          }
          confirmLabel={dialog.kind === "delete" ? tCommon("delete") : t("rotate_secret")}
          destructive
          pending={mutations.remove.isPending || mutations.rotate.isPending}
          onConfirm={() => {
            if (dialog.kind === "delete") {
              mutations.remove.mutate(dialog.device.id, {
                onSuccess: () => {
                  toast.success(t("device_deleted"));
                  setDialog(null);
                },
              });
            } else {
              mutations.rotate.mutate(dialog.device.id, {
                onSuccess: (device) => {
                  setDialog(null);
                  setSecret(device);
                },
              });
            }
          }}
        />
      ) : null}
      <UiDialog open={secret !== null} onOpenChange={(open) => !open && setSecret(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{t("device_secret_title")}</DialogTitle>
            <DialogDescription>{t("device_secret_description")}</DialogDescription>
          </DialogHeader>
          <code className="block rounded-md bg-muted p-3 text-xs break-all select-all" dir="ltr">
            {secret?.secret}
          </code>
          <p className="text-xs text-muted-foreground">{t("device_signing_hint")}</p>
          <DialogFooter>
            <Button
              variant="outline"
              onClick={() => {
                if (secret) void navigator.clipboard?.writeText(secret.secret);
                toast.success(t("copied"));
              }}
            >
              {t("copy")}
            </Button>
            <Button onClick={() => setSecret(null)}>{tCommon("close")}</Button>
          </DialogFooter>
        </DialogContent>
      </UiDialog>
    </RequirePermission>
  );
}

const deviceSchema = z.object({
  name: z.string().trim().min(1, "required").max(100, "too_long"),
  serial_number: z.string().trim().min(1, "required").max(100, "too_long"),
  location: z.string().trim().max(150, "too_long"),
});
type DeviceFormValues = z.infer<typeof deviceSchema>;
const EMPTY: DeviceFormValues = { name: "", serial_number: "", location: "" };

function DeviceFormDialog({
  open,
  device,
  onOpenChange,
  onCreated,
}: {
  open: boolean;
  device: Device | null;
  onOpenChange: (open: boolean) => void;
  onCreated: (device: DeviceWithSecret) => void;
}) {
  const t = useTranslations("attendance");
  const { create, update } = useDeviceMutations();
  const form = useForm<DeviceFormValues>({
    resolver: zodResolver(deviceSchema),
    defaultValues: EMPTY,
  });
  useEffect(() => {
    if (open) {
      form.reset(
        device
          ? {
              name: device.name,
              serial_number: device.serial_number,
              location: device.location ?? "",
            }
          : EMPTY,
      );
    }
  }, [open, device, form]);
  const onError = (error: unknown) =>
    applyServerErrors(error, form.setError, ["name", "serial_number", "location"]);

  return (
    <EntityFormDialog
      open={open}
      onOpenChange={onOpenChange}
      title={device ? t("edit_device") : t("add_device")}
      form={form}
      pending={create.isPending || update.isPending}
      onSubmit={(values) => {
        const location = values.location || null;
        if (device) {
          update.mutate(
            { id: device.id, body: { name: values.name, location } },
            {
              onSuccess: () => {
                toast.success(t("device_saved"));
                onOpenChange(false);
              },
              onError,
            },
          );
        } else {
          create.mutate(
            { ...values, location },
            {
              onSuccess: (created) => {
                onOpenChange(false);
                onCreated(created);
              },
              onError,
            },
          );
        }
      }}
    >
      <TextField control={form.control} name="name" label={t("device_name")} required />
      <TextField
        control={form.control}
        name="serial_number"
        label={t("serial_number")}
        required
        disabled={device !== null}
        dir="ltr"
      />
      <TextField control={form.control} name="location" label={t("location")} />
    </EntityFormDialog>
  );
}
