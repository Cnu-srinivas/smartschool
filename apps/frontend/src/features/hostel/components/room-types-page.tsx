"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { EntityFormDialog, TextField, TextareaField, applyServerErrors } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { blankToNull } from "@/features/transport/schemas";
import { Can, useCan } from "@/lib/permissions";

import { hostelApi, useHostelMutation, useRoomTypes } from "../api";
import { roomTypeFormSchema, type HostelRoomType, type RoomTypeFormValues } from "../schemas";

export function RoomTypesPage() {
  const t = useTranslations("hostel");
  const tCommon = useTranslations("common");
  const table = useDataTableState({ defaultSort: "name" });
  const query = useRoomTypes(table.params);
  const can = useCan();
  const [editing, setEditing] = useState<HostelRoomType | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<HostelRoomType | null>(null);
  const remove = useHostelMutation((id: number) => hostelApi.deleteRoomType(id));

  const columns = useMemo<ColumnDef<HostelRoomType>[]>(
    () => [
      { accessorKey: "name", header: t("name"), enableSorting: true, enableHiding: false },
      { accessorKey: "description", header: t("description") },
      {
        accessorKey: "room_count",
        header: t("hostels.rooms"),
        cell: ({ row }) => <span className="tabular-nums">{row.original.room_count}</span>,
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm="room_type:view">
      <PageHeader
        title={t("room_types.title")}
        description={t("room_types.description")}
        actions={
          <Can perm="room_type:add">
            <Button onClick={() => setEditing(null)}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("room_types.create")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("room_types.title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="hostel-room-types"
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: tCommon("edit"),
                icon: Pencil,
                onSelect: () => setEditing(row),
                hidden: !can("room_type:edit"),
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setDeleting(row),
                hidden: !can("room_type:delete"),
                disabled: row.room_count > 0,
              },
            ]}
          />
        )}
      />
      <RoomTypeDialog
        open={editing !== undefined}
        roomType={editing ?? null}
        onOpenChange={(open) => !open && setEditing(undefined)}
      />
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_title", { name: deleting.name })}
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

function RoomTypeDialog({
  open,
  roomType,
  onOpenChange,
}: {
  open: boolean;
  roomType: HostelRoomType | null;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("hostel");
  const form = useForm<RoomTypeFormValues>({
    resolver: zodResolver(roomTypeFormSchema),
    defaultValues: { name: "", description: "" },
  });
  const save = useHostelMutation((values: RoomTypeFormValues) => {
    const body = { name: values.name.trim(), description: blankToNull(values.description) };
    return roomType ? hostelApi.updateRoomType(roomType.id, body) : hostelApi.createRoomType(body);
  });
  useEffect(() => {
    if (open)
      form.reset(
        roomType
          ? { name: roomType.name, description: roomType.description ?? "" }
          : { name: "", description: "" },
      );
  }, [open, roomType, form]);
  return (
    <EntityFormDialog
      open={open}
      onOpenChange={onOpenChange}
      title={roomType ? t("room_types.edit_title") : t("room_types.create_title")}
      form={form}
      pending={save.isPending}
      onSubmit={(values) =>
        save.mutate(values, {
          onSuccess: () => {
            toast.success(roomType ? t("saved") : t("created"));
            onOpenChange(false);
          },
          onError: (error) => applyServerErrors(error, form.setError, ["name", "description"]),
        })
      }
    >
      <TextField control={form.control} name="name" label={t("name")} required />
      <TextareaField control={form.control} name="description" label={t("description")} />
    </EntityFormDialog>
  );
}
